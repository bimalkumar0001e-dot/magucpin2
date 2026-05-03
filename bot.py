"""
Vera challenge bot — FastAPI harness per challenge-testing-brief.md.
Run: uvicorn bot:app --host 0.0.0.0 --port 8080
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from composer import compose

START = time.time()

app = FastAPI(title="Vera Challenge Bot", version="0.1.0")

# (scope, context_id) -> {"version": int, "payload": dict}
CONTEXTS: dict[tuple[str, str], dict[str, Any]] = {}

# merchant_id -> suppression_key fired this session (dedup outbound)
SUPPRESSION_SENT: dict[str, set[str]] = {}

CONV_TURNS: dict[str, list[dict[str, Any]]] = {}


@app.get("/")
async def root():
    return {
        "status": "ok",
        "message": "Vera Challenge Bot is running.",
        "endpoints": ["/v1/healthz", "/v1/metadata", "/docs"],
    }

# Optional: wipe on teardown
@app.post("/v1/teardown")
async def teardown():
    CONTEXTS.clear()
    SUPPRESSION_SENT.clear()
    CONV_TURNS.clear()
    return {"cleared": True}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class ContextPush(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: dict[str, Any] = Field(default_factory=dict)
    delivered_at: Optional[str] = None


@app.get("/v1/healthz")
async def healthz():
    counts = {"category": 0, "merchant": 0, "customer": 0, "trigger": 0}
    for (scope, _), _ in CONTEXTS.items():
        if scope in counts:
            counts[scope] += 1
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START),
        "contexts_loaded": counts,
    }


@app.get("/v1/metadata")
async def metadata():
    return {
        "team_name": os.getenv("VERA_TEAM_NAME", "magicpin-ai-challenge"),
        "team_members": os.getenv("VERA_TEAM_MEMBERS", "participant").split(","),
        "model": os.getenv("VERA_MODEL_LABEL", "template-composer-v1"),
        "approach": "deterministic 4-context composer with trigger-kind dispatch",
        "contact_email": os.getenv("VERA_CONTACT_EMAIL", ""),
        "version": os.getenv("VERA_BOT_VERSION", "0.1.0"),
        "submitted_at": os.getenv("VERA_SUBMITTED_AT", _utc_now_iso()),
    }


@app.post("/v1/context")
async def push_context(body: ContextPush):
    valid_scopes = {"category", "merchant", "customer", "trigger"}
    if body.scope not in valid_scopes:
        return JSONResponse(
            status_code=400,
            content={"accepted": False, "reason": "invalid_scope", "details": body.scope},
        )

    key = (body.scope, body.context_id)
    cur = CONTEXTS.get(key)
    if cur:
        if body.version < cur["version"]:
            return JSONResponse(
                status_code=409,
                content={
                    "accepted": False,
                    "reason": "stale_version",
                    "current_version": cur["version"],
                },
            )
        if body.version == cur["version"]:
            return {
                "accepted": True,
                "ack_id": f"noop_{body.context_id}_v{body.version}",
                "stored_at": _utc_now_iso(),
            }

    CONTEXTS[key] = {"version": body.version, "payload": dict(body.payload)}
    return {"accepted": True, "ack_id": f"ack_{body.context_id}_v{body.version}", "stored_at": _utc_now_iso()}


class TickBody(BaseModel):
    now: str
    available_triggers: list[str] = Field(default_factory=list)


@app.post("/v1/tick")
async def tick_endpoint(body: TickBody):
    actions: list[dict[str, Any]] = []

    trigger_entries: list[tuple[str, int, dict]] = []
    for tid in body.available_triggers:
        rec = CONTEXTS.get(("trigger", tid))
        if not rec:
            continue
        trg = rec["payload"]
        u = int(trg.get("urgency") or 0)
        trigger_entries.append((tid, u, trg))

    trigger_entries.sort(key=lambda x: -x[1])

    seen_conv_merchant: set[tuple[str, str]] = set()

    for tid, _u, raw_trigger in trigger_entries:
        if len(actions) >= 20:
            break

        merchant_id = raw_trigger.get("merchant_id")
        if not merchant_id:
            continue

        merchant = (CONTEXTS.get(("merchant", merchant_id)) or {}).get("payload")
        if not merchant:
            continue

        slug = merchant.get("category_slug") or ""
        category = (CONTEXTS.get(("category", slug)) or {}).get("payload") or {}

        cust_id = raw_trigger.get("customer_id")
        customer_payload: Optional[dict] = None
        if cust_id:
            customer_payload = (CONTEXTS.get(("customer", cust_id)) or {}).get("payload")

        sk = raw_trigger.get("suppression_key") or tid
        sent = SUPPRESSION_SENT.setdefault(merchant_id, set())
        if sk in sent:
            continue

        if raw_trigger.get("scope") == "customer" and cust_id and not customer_payload:
            continue

        try:
            composed = compose(
                dict(category),
                dict(merchant),
                dict(raw_trigger),
                dict(customer_payload) if customer_payload else None,
            )
        except Exception as exc:  # noqa: BLE001
            composed = {
                "body": f"Vera — quick note ({raw_trigger.get('kind','nudge')}): we hit a composer edge case internally. Retry after context refresh. [{type(exc).__name__}]",
                "cta": "open_ended",
                "send_as": "vera",
                "suppression_key": sk,
                "rationale": "composer_exception_fallback",
                "template_name": "vera_generic_info_v1",
                "template_params": [merchant.get("identity", {}).get("name", ""), raw_trigger.get("kind", "")],
            }

        key_pair = (merchant_id, tid)
        if key_pair in seen_conv_merchant:
            continue
        seen_conv_merchant.add(key_pair)

        conv_id = f"conv_{merchant_id}_{tid}"

        actions.append({
            "conversation_id": conv_id,
            "merchant_id": merchant_id,
            "customer_id": cust_id if raw_trigger.get("scope") == "customer" else None,
            "send_as": composed["send_as"],
            "trigger_id": tid,
            "template_name": composed.get("template_name", "vera_generic_v1"),
            "template_params": composed.get("template_params") or [],
            "body": composed["body"],
            "cta": composed["cta"],
            "suppression_key": composed.get("suppression_key", sk),
            "rationale": composed.get("rationale", ""),
        })
        sent.add(sk)
        CONV_TURNS.setdefault(conv_id, []).append({"from": "vera", "body": composed["body"]})

    return {"actions": actions}


class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str = "merchant"
    message: str = ""
    received_at: Optional[str] = None
    turn_number: int = 1


AUTO_REPLY_PATTERNS = [
    r"thank you for contacting",
    r"thank you for your message",
    r"bahut.?bahut.?shukriya",
    r"hamari team tak",
    r"team tak pahuncha",
    r"responding shortly",
    r"respond (?:as soon|within)",
    r"automated assistant",
]


def _is_auto_reply(text: str) -> bool:
    t = text.lower().strip()
    return any(re.search(p, t) for p in AUTO_REPLY_PATTERNS)


def _is_hostile(text: str) -> bool:
    t = text.lower()
    needles = ["stop messaging", "stop msg", "this is spam", "useless spam", "spam", "not interested", "chup"]
    return any(n in t for n in needles)


def _is_commitment(text: str) -> bool:
    t = text.lower().replace("'", "'")
    marks = ["let's do it", "lets do it", "ok let's", "okay let's", "ok lets", "okay lets"]
    tails = ["what's next", "whats next", "go ahead", "do it"]
    return any(m in t for m in marks) or ("next" in t and ("what" in t or "tell me" in t))


@app.post("/v1/reply")
async def reply_endpoint(body: ReplyBody):
    hist = CONV_TURNS.setdefault(body.conversation_id, [])
    hist.append({"from": body.from_role, "msg": body.message})
    msg = (body.message or "").strip()

    if body.from_role == "merchant":
        if _is_auto_reply(msg):
            return {
                "action": "end",
                "rationale": "Merchant channel returned canned/auto-reply phrasing — pausing outbound to conserve turns.",
            }
        if _is_hostile(msg):
            return {
                "action": "end",
                "rationale": "Merchant explicitly signalled STOP / spam — Vera exits politely.",
            }
        if _is_commitment(msg):
            return {
                "action": "send",
                "body": (
                    "Love it — locking execution: (1) I draft GBP copy + pinned service-priced offer "
                    "(2) You reply OK once to approve (3) I queue the WhatsApp drip. Ping me edits anytime."
                ),
                "cta": "open_ended",
                "rationale": "High-intent merchant — skipping re-qualification; concrete next milestones only.",
            }
        return {
            "action": "send",
            "body": (
                "Samajh gaya — one pick so I move fast: A) GBP post pack B) Reply templates for reviews "
                "C) Offer wording refresh. Reply A/B/C."
            ),
            "cta": "open_ended",
            "rationale": "Merchant mid-thread — narrow to one lever to preserve momentum.",
        }

    # customer role (rare in simulator)
    return {
        "action": "send",
        "body": "Thanks for your reply — the clinic desk will confirm shortly.",
        "cta": "open_ended",
        "rationale": "Customer-role stub reply.",
    }
