"""Turns a raw conversation into transactions the engine can evaluate.

One customer message and the reply to it make one transaction. Outcome signals come from
what the customer does next, using phrases and thresholds held in an adapter YAML file.
"""
from __future__ import annotations
import re
from datetime import timedelta


def _words(text, stop):
    return {re.sub(r"(ing|ed|s)$", "", w) for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in stop}


def _similar(a, b):
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def _find(text, phrases):
    text = text.lower().replace("\u2019", "'")
    return next((p for p in phrases if re.search(rf"(?<!\w){re.escape(p)}(?!\w)", text)), None)


def parse_turns(text, adapter):
    """Lines look like 'Customer: ...' and 'Bot: ...'. Unlabelled lines continue the last turn."""
    turns = []
    for line in text.splitlines():
        m = re.match(r"\s*([A-Za-z ]{1,20}):\s*(.*)", line)
        who = m and next((k for k in ("customer", "bot") if m[1].strip().lower() in adapter["speakers"][k]), None)
        if who:
            turns.append([who, m[2].strip()])
        elif line.strip() and turns:
            turns[-1][1] += " " + line.strip()
    return turns


def to_transactions(text, adapter, start, session="LIVE"):
    turns = parse_turns(text, adapter)
    if not any(w == "customer" for w, _ in turns):
        raise ValueError("No customer message found. Start lines with 'Customer:' and 'Bot:'.")
    pairs = []
    for who, said in turns:
        if who == "customer":
            pairs.append([said, ""])
        elif pairs:
            pairs[-1][1] = (pairs[-1][1] + " " + said).strip()
    stop, topics, rows, history = set(adapter["ignore_words"]), [], [], 0
    kept = []
    for q, a in pairs:
        # "Thanks" or "that is wrong" is feedback on the previous answer, not a new request
        good, bad = _find(q, adapter["signals"]["confirmed"]), _find(q, adapter["signals"]["rejected"])
        words = _words(q, stop)
        topic = next((i for i, t in enumerate(topics) if _similar(words, t) >= adapter["same_question_similarity"]), None)
        if kept and (bad or topic is not None and topic == kept[-1]["topic"]):
            kept[-1].update(ok="false", why=f'customer said "{bad}"' if bad else "customer asked again")
        elif kept and good:
            kept[-1].update(ok="true", why=f'customer said "{good}"')
        if good and not bad and len(words) <= adapter["feedback_max_words"] and kept:
            continue
        if topic is None:
            if bad and kept:                       # a complaint stays on the topic it complains about
                topic = kept[-1]["topic"]
            else:
                topics.append(words)
                topic = len(topics) - 1
        kept.append({"q": q, "a": a, "topic": topic, "ok": "", "why": "no customer feedback yet"})
    kind = adapter["default_transaction_type"]
    for i, k in enumerate(kept):
        kind = next((t for t, ph in adapter["intents"].items() if _find(k["q"], ph)), kind)
        error, none = _find(k["a"], adapter["signals"]["errored"]), _find(k["a"], adapter["signals"]["no_answer"])
        status = "error" if error else "no_response" if none or not k["a"] else "completed"
        why = f'bot said "{error or none}"' if error or none else "bot gave no reply" if not k["a"] else k["why"]
        history += len(k["q"]) + len(k["a"])       # each call resends the conversation so far
        rows.append({"transaction_id": f"{session}-{i + 1}", "timestamp": (start + timedelta(minutes=i)).isoformat(),
                     "industry": adapter["industry"], "transaction_type": kind, "channel": "live_test", "team": "live_test",
                     "session_id": f"{session}-topic{k['topic'] + 1}", "status": status, "answer_correct": k["ok"],
                     "tokens_k": round((history / adapter["characters_per_token"] + adapter["prompt_tokens"]) / 1000, 2),
                     "api_calls": 1, "agent_minutes": 0, "message": k["q"], "reply": k["a"], "signal": why})
    return rows
