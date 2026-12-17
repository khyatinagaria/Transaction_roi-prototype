"""Request handlers shared by the local server and the Streamlit app. All maths happens in roi_engine."""
import csv, io
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
import yaml
from roi_engine import ConfigError, Registry, aggregate, evaluate, load_registry, opportunities, parse_config, sensitivity
from roi_engine.transcript import to_transactions

ROOT = Path(__file__).parent
DIMS = ("industry", "journey", "channel", "team")
BAD_INPUT = (ConfigError, KeyError, TypeError, ValueError, AttributeError)


def read_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


class State:
    def __init__(self):
        self.reset()

    def reset(self):
        self.texts = {}
        for p in sorted((ROOT / "configs").glob("*.yaml")):
            text = p.read_text(encoding="utf-8")
            c = parse_config(text)
            self.texts[c.industry, c.version] = text
        self.registry = load_registry(ROOT / "configs")
        self.rows = [r for p in sorted((ROOT / "data").glob("*.csv")) for r in read_csv(p.read_text(encoding="utf-8"))]
        self.recompute()

    def recompute(self):
        self.results, self.rejected = evaluate(self.rows, self.registry)
        self.by_id = {(r["industry"], r["transaction_id"]): r for r in self.results}
        self.raw = {(r["industry"], r["transaction_id"]): r for r in self.rows}


_current = ContextVar("state")


class _Active:
    """Points at the state of whoever is making the request, so visitors never share uploads."""
    def __getattr__(self, name):
        return getattr(_current.get(), name)

    def __setattr__(self, name, value):
        setattr(_current.get(), name, value)


S = _Active()


def total(results):
    if not results:
        return None
    t = aggregate([dict(r, all=1) for r in results], "all")[0]
    t["earned"] = sum(r["value"] for r in results if r["value"] > 0)
    t["penalties"] = sum(r["value"] for r in results if r["value"] < 0)
    return t


def select(q):
    out = S.results
    for d in DIMS:
        if q.get(d):
            out = [r for r in out if r[d] in q[d]]
    for name, keep in (("from", lambda d, v: d >= v), ("to", lambda d, v: d <= v)):
        if q.get(name):
            out = [r for r in out if keep(r["timestamp"].date().isoformat(), q[name][0])]
    return out


def brief(r):
    return {k: r[k] for k in ("transaction_id", "industry", "transaction_type", "channel", "outcome",
                              "total_cost", "value", "net_return")} | {"timestamp": r["timestamp"].isoformat()}


def overview(q):
    res = select(q)
    by = q.get("by", ["industry"])[0]
    period = q.get("period", ["week"])[0]
    if by not in DIMS or period not in ("day", "week", "month"):
        raise ValueError("Unknown grouping")
    pool = [r for r in S.results if not q.get("industry") or r["industry"] in q["industry"]]
    opp = opportunities(res, "industry", "journey", "channel", "outcome")
    return {"total": total(res), "groups": aggregate(res, by), "cells": aggregate(res, by, "outcome"),
            "trend": aggregate(res, period=period), "fixes": opp[:6], "upside": sum(o["upside"] for o in opp),
            "sensitivity": sensitivity(res, min(.5, max(.05, float(q.get("swing", ["0.2"])[0])))) if res else None,
            "industries": S.registry.industries(), "rejected": len(S.rejected),
            "channels": sorted({r["channel"] for r in pool}), "teams": sorted({r["team"] for r in pool}),
            "dates": [min(r["timestamp"] for r in S.results).date().isoformat(),
                      max(r["timestamp"] for r in S.results).date().isoformat()]}


def transactions(q):
    res = select(q)
    if q.get("outcome"):
        res = [r for r in res if r["outcome"] in q["outcome"]]
    if q.get("search"):
        res = [r for r in res if q["search"][0].lower() in r["transaction_id"].lower()]
    return {"count": len(res), "rows": [brief(r) for r in res[:60]]}


def receipt(q):
    key = q["industry"][0], q["id"][0]
    r = S.by_id[key]
    peers = [p for p in S.results if p["outcome"] == "success" and p["industry"] == r["industry"]
             and p["transaction_type"] == r["transaction_type"]]
    return dict(r, timestamp=r["timestamp"].isoformat(), raw=S.raw[key],
                typical=sum(p["net_return"] for p in peers) / len(peers) if peers else None)


def transcript(body):
    """Evaluate a pasted chat as if it arrived on the last day of data, next to that day's real load,
    so it carries a fair share of the shared costs. It is not saved."""
    text = body["text"]
    if len(text) > 20000:
        raise ValueError("Keep the chat under 20,000 characters")
    adapter = yaml.safe_load((ROOT / "adapters" / "chat_transcript.yaml").read_text(encoding="utf-8"))
    last = max(r["timestamp"] for r in S.results if r["industry"] == adapter["industry"]).date()
    live = to_transactions(text, adapter, datetime(last.year, last.month, last.day, 12))
    day = [r for r in S.rows if r["industry"] == adapter["industry"] and r["timestamp"].startswith(last.isoformat())]
    raw = {r["transaction_id"]: r for r in live}
    res = [r for r in evaluate(day + live, S.registry)[0] if r["transaction_id"] in raw]
    return {"total": total(res), "adapter": adapter["version"],
            "rows": [brief(r) | {"rule": r["rule"], "config_version": r["config_version"]}
                     | {k: raw[r["transaction_id"]][k] for k in ("message", "reply", "signal")} for r in res]}


def replay(q):
    return {"rows": [brief(r) for r in select(q)]}


def configs(q):
    return {"configs": [{"industry": c.industry, "version": c.version, "from": c.effective_from.date().isoformat(),
                         "fingerprint": c.fingerprint, "text": S.texts[c.industry, c.version],
                         "defaults": c.body["outcome_values"]["default"]}
                        for i in S.registry.industries() for c in S.registry.versions(i)]}


def whatif(body):
    cfg = parse_config(body["text"])
    if cfg.industry != body["industry"]:
        raise ConfigError("Keep the industry name the same while comparing")
    trial = Registry(c for c in S.registry.versions(cfg.industry))
    trial.add(cfg, replace=True)
    rows = [r for r in S.rows if r["industry"] == cfg.industry]
    before, after = evaluate(rows, S.registry)[0], evaluate(rows, trial)[0]
    old = {r["transaction_id"]: r["outcome"] for r in before}
    return {"before": total(before), "after": total(after),
            "moved": sum(old.get(r["transaction_id"]) != r["outcome"] for r in after)}


def add(body):
    if body.get("sample"):
        folder = ROOT / "demo_upload"
        cfg_text = (folder / "professional_services_v1.yaml").read_text(encoding="utf-8")
        csv_text = (folder / "professional_services.csv").read_text(encoding="utf-8")
    else:
        cfg_text, csv_text = body["config"], body["csv"].lstrip("\ufeff")
    cfg = parse_config(cfg_text)
    if cfg.industry in S.registry.industries():
        raise ConfigError(f"{cfg.industry} is already loaded. Reset the demo to add it again.")
    rows = read_csv(csv_text)
    ok, _ = evaluate(rows, Registry([cfg]))
    if not ok:
        raise ConfigError("No row in the CSV matches this config. Check the industry and transaction_type columns.")
    S.registry.add(cfg)
    S.texts[cfg.industry, cfg.version] = cfg_text
    S.rows = S.rows + rows
    S.recompute()
    return {"industry": cfg.industry, "accepted": len(ok), "rejected": len(rows) - len(ok), "total": total(ok)}


def reset(body):
    S.reset()
    return {"ok": True}


GET = {"/api/overview": overview, "/api/transactions": transactions, "/api/receipt": receipt,
       "/api/replay": replay, "/api/configs": configs}
POST = {"/api/whatif": whatif, "/api/add": add, "/api/transcript": transcript, "/api/reset": reset}


def handle(state, path, arg, post=False):
    """Returns (status code, JSON-ready dict)."""
    fn = (POST if post else GET).get(path)
    if not fn:
        return 404, {"error": "Not found"}
    token = _current.set(state)
    try:
        return 200, fn(arg)
    except BAD_INPUT as e:
        return 400, {"error": f"Missing field: {e}" if isinstance(e, KeyError) else str(e)}
    finally:
        _current.reset(token)
