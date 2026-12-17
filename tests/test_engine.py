import csv, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from roi_engine import ConfigError, Registry, aggregate, evaluate, opportunities, load_registry, parse_config

CFG = """
industry: demo
version: "1"
effective_from: 2026-01-01
transaction_types: {ask: {journey: help}}
loop_detection: {key: [session_id], window_minutes: 30}
outcomes:
  - {name: looped, when: [{field: repeat_count, op: gte, value: 3}]}
  - {name: wrong, when: [{field: ok, op: eq, value: false}]}
  - {name: success, when: [{field: ok, op: eq, value: true}]}
default_outcome: unclassified
cost_drivers:
  cpu: {category: infrastructure, usage_field: cpu, rate: 0.5}
  staff: {category: labour, usage_field: mins, rate: 0.25}
outcome_values: {default: {success: 4, wrong: -5, looped: -10, unclassified: 0}}
"""

def row(i, ok="true", ts="2026-01-02T10:00:00", **k):
    return {"transaction_id": str(i), "industry": "demo", "transaction_type": "ask", "timestamp": ts,
            "session_id": f"s{i}", "ok": ok, "cpu": "1", "mins": "2", **k}

def run(*rows, cfgs=(CFG,)):
    return evaluate(rows, Registry(parse_config(c) for c in cfgs))

def test_roi_by_hand():
    (r,), _ = run(row(1))           # cost 1*0.5 + 2*0.25 = 1, value 4, net 3, ROI 300%
    assert (r["infra_cost"], r["labour_cost"], r["net_return"], r["roi"]) == (.5, .5, 3, 3)

def test_penalty():
    (r,), _ = run(row(1, "false"))
    assert r["outcome"] == "wrong" and r["net_return"] == -6

def test_loop_starts_at_third_repeat_and_window_expires():
    t = ["10:00", "10:05", "10:10", "11:30"]
    res, _ = run(*[row(i, ts=f"2026-01-02T{x}:00", session_id="same") for i, x in enumerate(t)])
    assert [r["outcome"] for r in res] == ["success", "success", "looped", "success"]

def test_unknown_outcome_is_not_called_success():
    (r,), _ = run(row(1, ok=""))
    assert r["outcome"] == "unclassified"

def test_version_chosen_by_transaction_date():
    v2 = CFG.replace('"1"', '"2"').replace("2026-01-01", "2026-02-01").replace("success: 4", "success: 9")
    res, _ = run(row(1), row(2, ts="2026-02-01T00:00:00"), cfgs=(CFG, v2))
    assert [(r["config_version"], r["value"]) for r in res] == [("1", 4), ("2", 9)]

def test_versions_are_immutable():
    with pytest.raises(ConfigError):
        Registry([parse_config(CFG), parse_config(CFG)])

def test_bad_rows_are_rejected_with_reason():
    res, rej = run(row(1), row(1), row(2, transaction_type="zzz"), row(3, ts="bad"), row(4, ts="2020-01-01"))
    assert len(res) == 1 and len(rej) == 4

def test_shared_cost_reconciles():
    cfg = CFG + "shared_costs: {rent: {category: infrastructure, amount_per_day: 30, allocate_by: cpu}}\n"
    res, _ = run(row(1, cpu="1"), row(2, cpu="2"), cfgs=(cfg,))
    shared = [r["cost_lines"][-1]["cost"] for r in res]
    assert shared == pytest.approx([10, 20])

def test_zero_cost_has_no_roi():
    (r,), _ = run(row(1, cpu="0", mins="0"))
    assert r["roi"] is None

def test_aggregate_uses_totals_not_average_of_ratios():
    res, _ = run(row(1), row(2, cpu="20"))
    a, = aggregate(res, "journey")
    assert a["roi"] == pytest.approx((8 - 11.5) / 11.5)

def test_config_validation():
    with pytest.raises(ConfigError):
        parse_config(CFG.replace("wrong: -5, ", ""))

def test_all_sample_industries():
    rows = [r for p in (ROOT / "data").glob("*.csv") for r in csv.DictReader(open(p, encoding="utf-8"))]
    res, rej = evaluate(rows, load_registry(ROOT / "configs"))
    assert not rej and len(res) == len(rows)
    for ind in {r["industry"] for r in res}:
        assert {"success", "wrong", "looped", "errored", "no_answer"} <= {r["outcome"] for r in res if r["industry"] == ind}

def test_engine_has_no_industry_names():
    code = "".join(p.read_text(encoding="utf-8").lower() for p in (ROOT / "roi_engine").glob("*.py"))
    assert not [w for w in ("insurance", "hospital", "chatbot", "supply_chain", "ecommerce", "voice") if w in code]

def test_opportunity_is_gap_to_average_success():
    res, _ = run(row(1), row(2, "false"))      # success nets 3, wrong nets -6, so the gap is 9
    (o,) = opportunities(res, "outcome")
    assert o["outcome"] == "wrong" and o["upside"] == 9

def test_sensitivity_breakeven():
    from roi_engine import sensitivity
    res, _ = run(row(1), row(2, "false"))      # rewards +4, penalties -5, cost 2, net -3
    s = sensitivity(res, .2)
    by = {d["name"]: d["breakeven"] for d in s["drivers"]}
    assert s["net_return"] == -3 and by["success"] == .75 and by["wrong"] == -.6
    assert (s["low"], s["high"]) == pytest.approx(((-3 - 1.8) / 2, (-3 + 1.8) / 2))

def chat(text):
    from datetime import datetime
    import yaml
    from roi_engine.transcript import to_transactions
    adapter = yaml.safe_load((ROOT / "adapters" / "chat_transcript.yaml").read_text(encoding="utf-8"))
    rows = to_transactions(text, adapter, datetime(2026, 11, 30, 12))
    return [r["outcome"] for r in evaluate(rows, load_registry(ROOT / "configs"))[0]]

def test_transcript_loop():
    q = "Customer: Where is my order?\nBot: Orders take 3 to 5 days.\n"
    assert chat(q + "Customer: But where is my order?\nBot: Orders take 3 to 5 days.\n" + q) == ["wrong", "wrong", "looped"]

def test_transcript_other_outcomes():
    assert chat("Customer: Where is my order?\nBot: It arrives today.\nCustomer: Thanks!") == ["success"]
    assert chat("Customer: I want a refund\nBot: Something went wrong.") == ["errored"]
    assert chat("Customer: I want a refund\nBot: Sorry, I don't understand.") == ["no_answer"]
    assert chat("Customer: I want a refund\nBot: Done.\nCustomer: That's wrong\nBot: Sorry.") == ["wrong", "unclassified"]
    assert chat("Customer: Where is my order?\nBot: It is on the way.") == ["unclassified"]

def test_different_questions_are_not_a_loop():
    out = chat("Customer: Where is my order?\nBot: On the way.\nCustomer: Can I change the delivery address?\nBot: Yes.\n"
               "Customer: Is the courier phone number known?\nBot: Yes.")
    assert "looped" not in out

def test_visitors_do_not_share_uploads():
    import api
    a, b = api.State(), api.State()
    assert api.handle(a, "/api/add", {"sample": True}, post=True)[0] == 200
    assert "professional_services" in api.handle(a, "/api/overview", {})[1]["industries"]
    assert "professional_services" not in api.handle(b, "/api/overview", {})[1]["industries"]
