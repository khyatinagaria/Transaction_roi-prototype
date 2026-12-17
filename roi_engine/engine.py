"""Industry-agnostic transaction ROI engine.

    value - infrastructure cost - labour cost = net return
    ROI = net return / total cost

`value` is positive for a good outcome and negative (a penalty) for a bad one.
"""
from __future__ import annotations
from collections import defaultdict, deque
from datetime import datetime, timedelta


def _num(v):
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def _norm(v):
    """CSV gives strings, YAML gives typed values. Compare them fairly."""
    n = _num(v) if not isinstance(v, bool) else None
    return n if n is not None else str(v).strip().lower()


def _check(cond, row):
    v, op = row.get(cond["field"]), cond["op"]
    empty = v is None or v == ""
    if op == "missing":
        return empty
    if op == "present":
        return not empty
    if empty:
        return False
    target = row.get(cond["other_field"]) if "other_field" in cond else cond["value"]
    if target is None or target == "":
        return False
    if op in ("in", "not_in"):
        return (_norm(v) in [_norm(t) for t in target]) == (op == "in")
    if op in ("eq", "ne"):
        return (_norm(v) == _norm(target)) == (op == "eq")
    a, b = _num(v), _num(target)
    if a is None or b is None:
        return False
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]


def _classify(row, body):
    for o in body["outcomes"]:                     # ordered: first match wins
        if all(_check(c, row) for c in o["when"]):
            why = " AND ".join(
                f"{c['field']} {c['op']} {c.get('other_field', c.get('value', ''))}".strip()
                for c in o["when"])
            return o["name"], why
    return body["default_outcome"], "no rule matched"


def _value(outcome, row, body):
    ov = body["outcome_values"]
    by_type = (ov.get("by_transaction_type") or {}).get(row["transaction_type"], {})
    spec = by_type.get(outcome, ov["default"][outcome])
    if isinstance(spec, dict):                     # value scales with a field, e.g. amount overpaid
        return float(spec.get("base", 0)) + float(spec.get("multiplier", 1)) * (_num(row.get(spec["field"])) or 0)
    return float(spec)


def evaluate(rows, registry):
    """Returns (results, rejected). Every input row ends up in exactly one of the two."""
    results, rejected, seen = [], [], set()
    windows = defaultdict(deque)
    staged = []
    for raw in rows:
        row = dict(raw)
        tid, ind = row.get("transaction_id"), row.get("industry")
        reason = None
        try:
            ts = datetime.fromisoformat(str(row.get("timestamp")))
        except ValueError:
            ts, reason = None, "invalid timestamp"
        cfg = registry.at(ind, ts) if ts else None
        if not tid:
            reason = "missing transaction_id"
        elif (ind, tid) in seen:
            reason = "duplicate transaction_id"
        elif ts and not cfg:
            reason = "no config in force for this industry and date"
        elif cfg and row.get("transaction_type") not in cfg.body["transaction_types"]:
            reason = "unknown transaction_type"
        if reason:
            rejected.append({"transaction_id": tid, "industry": ind, "reason": reason})
            continue
        seen.add((ind, tid))
        staged.append((ts, row, cfg))
    staged.sort(key=lambda s: s[0])

    # Loop signal: how many times the same thing was asked inside the window
    for ts, row, cfg in staged:
        loop = cfg.body.get("loop_detection")
        if loop:
            q = windows[(row["industry"],) + tuple(row.get(k) for k in loop["key"])]
            while q and ts - q[0] > timedelta(minutes=loop["window_minutes"]):
                q.popleft()
            q.append(ts)
            row["repeat_count"] = len(q)

    # Shared cost: total allocation weight per industry, day and pool
    weight, count = defaultdict(float), defaultdict(int)
    for ts, row, cfg in staged:
        for name, p in (cfg.body.get("shared_costs") or {}).items():
            k = (row["industry"], ts.date(), name)
            weight[k] += _num(row.get(p["allocate_by"])) or 0
            count[k] += 1

    for ts, row, cfg in staged:
        b = cfg.body
        outcome, why = _classify(row, b)
        lines, warnings = [], []
        for name, d in b["cost_drivers"].items():
            used = _num(row.get(d["usage_field"]))
            if used is None:
                warnings.append(f"{d['usage_field']} missing, costed at 0")
                used = 0.0
            lines.append({"driver": name, "category": d["category"],
                          "basis": f"{used:g} {d.get('unit', '')} x {d['rate']}",
                          "cost": used * float(d["rate"])})
        for name, p in (b.get("shared_costs") or {}).items():
            k = (row["industry"], ts.date(), name)
            w = _num(row.get(p["allocate_by"])) or 0
            share = w / weight[k] if weight[k] else 1 / count[k]
            lines.append({"driver": name, "category": p["category"],
                          "basis": f"{share:.1%} of {p['amount_per_day']} per day",
                          "cost": share * float(p["amount_per_day"])})
        infra = sum(l["cost"] for l in lines if l["category"] == "infrastructure")
        labour = sum(l["cost"] for l in lines if l["category"] == "labour")
        value = _value(outcome, row, b)
        cost = infra + labour
        results.append({
            "transaction_id": row["transaction_id"], "timestamp": ts, "industry": row["industry"],
            "transaction_type": row["transaction_type"],
            "journey": b["transaction_types"][row["transaction_type"]]["journey"],
            "channel": row.get("channel") or "unknown", "team": row.get("team") or "unknown",
            "outcome": outcome, "rule": why,
            "infra_cost": infra, "labour_cost": labour, "total_cost": cost,
            "value": value, "net_return": value - cost,
            "roi": (value - cost) / cost if cost else None,
            "config_version": cfg.version, "config_hash": cfg.fingerprint,
            "warnings": "; ".join(warnings), "cost_lines": lines,
        })
    return results, rejected


def aggregate(results, *dims, period=None):
    """Group by any dimensions, optionally by day, week or month.
    ROI is total net / total cost. It is never an average of per-transaction ROIs."""
    def bucket(ts):
        if period == "week":
            return (ts - timedelta(days=ts.weekday())).date().isoformat()
        return ts.strftime("%Y-%m" if period == "month" else "%Y-%m-%d")
    groups = defaultdict(lambda: defaultdict(float))
    for r in results:
        key = tuple(r[d] for d in dims) + ((bucket(r["timestamp"]),) if period else ())
        g = groups[key]
        g["transactions"] += 1
        g["successes"] += r["outcome"] == "success"
        for f in ("infra_cost", "labour_cost", "total_cost", "value", "net_return"):
            g[f] += r[f]
    out = []
    for key, g in sorted(groups.items()):
        row = dict(zip(dims + (("period",) if period else ()), key))
        row.update(g, transactions=int(g["transactions"]),
                   success_rate=g["successes"] / g["transactions"],
                   roi=g["net_return"] / g["total_cost"] if g["total_cost"] else None)
        del row["successes"]
        out.append(row)
    return out


def opportunities(results, *dims):
    """Rank what to fix first.

    Upside = what a failed transaction would have returned had it performed like the average
    success of the same industry and transaction type, minus what it actually returned.
    It is an upper bound: it assumes the failure is fully fixed and ignores the cost of the fix.
    """
    bench = defaultdict(lambda: [0.0, 0])
    for r in results:
        if r["outcome"] == "success":
            b = bench[r["industry"], r["transaction_type"]]
            b[0] += r["net_return"]
            b[1] += 1
    groups = defaultdict(lambda: {"transactions": 0, "net_return": 0.0, "upside": 0.0})
    for r in results:
        total, n = bench.get((r["industry"], r["transaction_type"]), (0, 0))
        if r["outcome"] == "success" or not n:
            continue
        g = groups[tuple(r[d] for d in dims)]
        g["transactions"] += 1
        g["net_return"] += r["net_return"]
        g["upside"] += total / n - r["net_return"]
    return sorted((dict(zip(dims, k), **g) for k, g in groups.items()), key=lambda g: -g["upside"])


def sensitivity(results, swing=0.2):
    """How far the answer moves if the assumptions are off by `swing`, and how wrong each
    one must be, alone, for the result to reach break-even."""
    parts = defaultdict(float)
    for r in results:
        parts["value", r["outcome"]] += r["value"]
        parts["cost", "infrastructure"] -= r["infra_cost"]
        parts["cost", "labour"] -= r["labour_cost"]
    net = sum(parts.values())
    cost = -sum(v for (kind, _), v in parts.items() if kind == "cost")
    value_move = swing * sum(abs(v) for (kind, _), v in parts.items() if kind == "value")
    drivers = [{"kind": kind, "name": name, "amount": v, "effect": abs(v) * swing,
                # change in the size of this one item that brings net return to zero
                "breakeven": -net / v if v and -net / v >= -1 else None}
               for (kind, name), v in parts.items() if v]
    return {"swing": swing, "net_return": net, "roi": net / cost if cost else None,
            "low": (net - value_move) / cost if cost else None,
            "high": (net + value_move) / cost if cost else None,
            "drivers": sorted(drivers, key=lambda d: -d["effect"])}
