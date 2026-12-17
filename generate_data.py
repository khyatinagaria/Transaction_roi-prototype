"""Creates SYNTHETIC sample transactions. The numbers are invented for the demo."""
import csv, random
from datetime import datetime, timedelta
from pathlib import Path

START, DAYS, N = datetime(2026, 9, 1), 91, 900
HERE = Path(__file__).parent


def pick(r, **w):
    return r.choices(list(w), list(w.values()))[0]


def chatbot(r, o, t):
    return dict(status={"errored": r.choice(["error", "timeout"]), "no_answer": "no_response"}.get(o, "completed"),
                answer_correct={"success": "true", "wrong": "false", "looped": "false"}.get(o, ""),
                tokens_k=round(r.uniform(1, 9), 1), api_calls=r.randint(1, 5),
                agent_minutes=round(r.uniform(1, 5), 1) if r.random() < .25 else 0)

def ecommerce(r, o, t):
    q = r.randint(1, 4)
    return dict(http_status={"errored": 502, "no_answer": 408}.get(o, 200), requested_qty=q,
                cart_qty={"wrong": q + 1, "success": q, "looped": 0}.get(o, ""),
                order_value=round(r.uniform(15, 140), 2) if t == "checkout" else "",
                compute_seconds=round(r.uniform(.5, 6), 1), gateway_calls=int(t == "checkout"),
                support_minutes=round(r.uniform(2, 8), 1) if t == "return_request" else 0)

def insurance(r, o, t):
    over = round(r.uniform(20, 180), 2) if o == "wrong" and t == "claim_payout" else 0
    return dict(claim_status={"errored": "system_error", "no_answer": "abandoned", "success": "closed",
                              "unclassified": "pending", "wrong": "closed" if over else "reopened"}.get(o, "closed"),
                document_requests=r.randint(3, 5) if o == "looped" else r.randint(0, 2), overpaid_amount=over,
                pages=r.randint(3, 40), adjuster_minutes=r.randint(5, 45))

def hospital(r, o, t):
    return dict(his_status={"errored": "failed", "no_answer": "no_reply", "unclassified": "pending"}.get(o, "done"),
                resubmissions=r.randint(2, 4) if o == "looped" else r.randint(0, 1),
                correction_needed="yes" if o == "wrong" else "no",
                system_minutes=r.randint(1, 10), staff_minutes=r.randint(4, 25))

def supply_chain(r, o, t):
    q, late = r.randint(10, 500), o == "wrong" and r.random() < .5
    return dict(edi_status={"errored": "rejected", "no_answer": "unacknowledged"}.get(o, "accepted"),
                reschedules=r.randint(3, 5) if o == "looped" else r.randint(0, 2), ordered_qty=q,
                delivered_qty="" if o in ("errored", "no_answer", "unclassified") else q - 5 * (o == "wrong" and not late),
                delay_hours=r.randint(25, 90) if late else r.randint(0, 20),
                edi_messages=r.randint(2, 12), planner_minutes=r.randint(2, 20))

def voice(r, o, t):
    m = round(r.uniform(1, 12), 1)
    return dict(call_status={"errored": "dropped", "no_answer": "not_understood"}.get(o, "completed"),
                resolution={"success": "resolved", "wrong": "incorrect", "looped": "incorrect"}.get(o, ""),
                call_minutes=m, agent_minutes=round(m * .8, 1) if r.random() < .4 else 0)

def professional_services(r, o, t):
    return dict(ticket_state={"errored": "failed", "no_answer": "unanswered", "unclassified": "open"}.get(o, "delivered"),
                revision_rounds=r.randint(4, 6) if o == "looped" else r.randint(0, 3),
                client_rejected="yes" if o == "wrong" else "no",
                tool_minutes=r.randint(5, 60), billable_minutes=r.randint(15, 90))

SPECS = {
    chatbot: (["order_status", "refund_request", "product_question"], ["web_chat", "whatsapp"], ["bot_core", "care_team"]),
    ecommerce: (["add_to_cart", "checkout", "return_request"], ["web", "mobile_app"], ["storefront", "payments"]),
    insurance: (["claim_intake", "claim_assessment", "claim_payout"], ["portal", "branch"], ["claims_north", "claims_south"]),
    hospital: (["appointment_booking", "insurance_preauthorisation", "discharge_billing"], ["front_desk", "online"], ["opd", "ipd"]),
    supply_chain: (["purchase_order", "shipment", "goods_receipt"], ["edi", "email"], ["inbound", "outbound"]),
    voice: (["billing_call", "technical_support", "plan_change"], ["ivr", "voice_agent"], ["tier_1", "tier_2"]),
    professional_services: (["client_query", "document_review"], ["email", "portal"], ["tax", "legal"]),
}


def generate(fn, seed):
    r = random.Random(seed)
    ind, (types, channels, teams) = fn.__name__, SPECS[fn]
    rows, session = [], 0
    while len(rows) < N:
        session += 1
        t, ch, tm = r.choice(types), r.choice(channels), r.choice(teams)
        ts = START + timedelta(days=r.randrange(DAYS), minutes=r.randint(480, 1200))
        bad = 1.5 if ch == channels[1] else 1          # second channel performs worse
        o = pick(r, success=70, wrong=9 * bad, looped=5 * bad, errored=6 * bad, no_answer=5 * bad, unclassified=1)
        # Loops in conversational systems are several events in one session
        repeats = r.randint(3, 5) if o == "looped" and fn in (chatbot, voice, ecommerce) else 1
        for i in range(repeats):
            rows.append(dict(transaction_id=f"{ind[:3].upper()}-{len(rows) + 1:05d}",
                             timestamp=(ts + timedelta(minutes=2 * i)).isoformat(), industry=ind,
                             transaction_type=t, channel=ch, team=tm, session_id=f"S{session:05d}", **fn(r, o, t)))
    return rows


if __name__ == "__main__":
    for i, fn in enumerate(SPECS):
        rows = generate(fn, 100 + i)
        folder = "demo_upload" if fn is professional_services else "data"
        with open(HERE / folder / f"{fn.__name__}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, rows[0].keys())
            w.writeheader()
            w.writerows(rows)
        print(fn.__name__, len(rows))
