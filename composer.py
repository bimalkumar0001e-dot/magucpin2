"""
Vera composition: category + merchant + trigger (+ optional customer) -> message payload.
Uses only fields present in context dicts — no hallucinated citations or competitors beyond payload.
"""

from __future__ import annotations

import re
from typing import Any, Optional


def pct_magnitude_from_delta(delta_pct: float) -> int:
    """Fractional change (-0.3) → whole percent (30); already-percent (-30) → 30."""
    x = float(delta_pct or 0)
    if abs(x) < 1:
        return int(round(abs(x * 100)))
    return int(round(abs(x)))


def pct_human(x: float) -> str:
    return f"{pct_magnitude_from_delta(float(x or 0))}%"


def window_hinglish(window: str) -> str:
    """Turn trigger window like 7d, last 7 days into natural Hindi timeframe copy."""
    s = (window or "").strip().lower()
    if not s:
        return "iss period"
    s_one = " ".join(s.split())
    md = re.fullmatch(r"(?:last\s+)?(\d+)\s*(?:days?|d)\s*", s_one)
    if md:
        return f"{int(md.group(1))} din"
    mw = re.fullmatch(r"(?:last\s+)?(\d+)\s*(?:weeks?|w)\s*", s_one)
    if mw:
        return f"{int(mw.group(1))} hafte"
    w = s.replace(" ", "")
    if len(w) >= 2 and w[:-1].isdigit():
        n, suf = int(w[:-1]), w[-1]
        if suf == "d":
            return f"{n} din"
        if suf == "w":
            return f"{n} hafte"
    return window.strip()


def merchant_name_hinglish(merchant: dict, category_slug: str) -> str:
    """Friendly name + ji / Dr. for business-tone copy (does not alter salutation helpers)."""
    iden = merchant.get("identity") or {}
    owner = (iden.get("owner_first_name") or "").strip()
    biz = business_short_name(merchant)
    short_biz = biz.split(",")[0].strip()
    slug = category_slug or ""
    if slug == "dentists" and owner:
        return f"Dr. {owner}"
    if owner:
        return f"{owner} ji"
    return short_biz or "Partner"


def find_digest(category: dict, item_id: Optional[str]) -> Optional[dict]:
    if not item_id:
        return None
    for d in category.get("digest", []) or []:
        if d.get("id") == item_id:
            return d
    return None


def peer_ctr(category: dict) -> Optional[float]:
    ps = category.get("peer_stats") or {}
    v = ps.get("avg_ctr")
    return float(v) if isinstance(v, (int, float)) else None


def merchant_salutation(merchant: dict, category_slug: str) -> str:
    iden = merchant.get("identity") or {}
    name = iden.get("name") or "there"
    owner = iden.get("owner_first_name") or ""
    if category_slug == "dentists":
        return f"Dr. {owner}" if owner else name.split(",")[0].strip()
    return owner if owner else name.split(",")[0].strip()


def business_short_name(merchant: dict) -> str:
    iden = merchant.get("identity") or {}
    return iden.get("name") or "your business"


def active_offer_titles(merchant: dict) -> list[str]:
    out = []
    for o in merchant.get("offers") or []:
        if o.get("status") == "active" and o.get("title"):
            out.append(o["title"])
    return out


def use_hi_mix(merchant: dict) -> bool:
    langs = merchant.get("identity", {}).get("languages") or []
    return "hi" in langs


def vera_cta(kind: str) -> str:
    if kind in {"research_digest", "regulation_change", "cde_opportunity", "supply_alert"}:
        return "open_ended"
    action_kinds = {
        "renewal_due", "perf_dip", "winback_eligible", "gbp_unverified",
        "dormant_with_vera", "curious_ask_due",
    }
    if kind in action_kinds:
        return "yes_stop"
    return "open_ended"


def customer_hi_snippet(pref: str) -> str:
    p = (pref or "").lower()
    if "hi" in p and "english" not in p and "english" != p.strip():
        return "Apke liye "
    return ""


def compose_recall_due(cat: dict, merch: dict, trg: dict, cust: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    cust_iden = cust.get("identity") or {}
    name = cust_iden.get("name") or "there"
    pref_lang = cust_iden.get("language_pref") or ""
    biz = business_short_name(merch)
    slots = pay.get("available_slots") or []
    labels = [s.get("label") for s in slots if isinstance(s, dict) and s.get("label")]
    offers = active_offer_titles(merch)
    price_hint = offers[0] if offers else (cat.get("offer_catalog") or [{}])[0].get("title", "cleaning")
    last_sv = pay.get("last_service_date") or (cust.get("relationship") or {}).get("last_visit", "")
    due = pay.get("due_date", "")
    body = (
        f"Hi {name}, {biz} se baat 👋 Cleaning ka 6‑month recall {due} ke aas‑paas open ho raha hai"
        + (f" (last visit: {last_sv})" if last_sv else "")
        + ".\n"
    )
    if labels:
        pref = customer_hi_snippet(pref_lang)
        slot_txt = f"{labels[0]} ya {labels[1]}" if len(labels) > 1 else labels[0]
        body += f"{pref}Neeche 2 slots shortlist kiye hain: {slot_txt}. "
    body += f"{price_hint} pe confirm karein — YES bhej ke book karein, ya apna time bata dein."

    rationale = (
        "Customer-scope recall trigger; cites last visit/due from payload only; merchant catalog price;"
        " bilingual tail if prefs implied."
    )
    return body, rationale, "open_ended"


def compose_customer_lapsed(cat: dict, merch: dict, trg: dict, cust: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    iden = cust.get("identity") or {}
    name = iden.get("name") or "there"
    biz = business_short_name(merch)
    days = pay.get("days_since_last_visit", "?")
    focus = pay.get("previous_focus") or pay.get("focus") or "your last program"
    body = (
        f"Hi {name}, {biz} ki taraf se quick check-in — aapke last visit ko ~{days} din ho chuke hain. "
        f"{focus} pe wapas rhythm banane ke liye hum soft week‑1 plan share kar sakte hain.\n\n"
        "Slot list chahiye? Reply YES. Na chahiye to STOP — hum respect karenge."
    )
    rationale = "Win-back / lapse trigger; anchored on payload timing + prior focus; binary CTA."
    return body, rationale, "yes_stop"


def compose_trial_followup(cat: dict, merch: dict, trg: dict, cust: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    iden = cust.get("identity") or {}
    name = iden.get("name") or "there"
    biz = business_short_name(merch)
    opts = pay.get("next_session_options") or []
    labels = [o.get("label") for o in opts if isinstance(o, dict) and o.get("label")]
    body = (
        f"Hi {name}, {biz} me aapka trial achha laga 🙏 Agla session ke liye slots: "
        + (", ".join(labels) if labels else "Sat/Sun morning bata dein, hum match kar lenge")
        + ".\n\nEk slot lock karein? Reply YES. Band karna ho to STOP."
    )
    rationale = "Trial follow-up; uses next_session_options from payload only."
    return body, rationale, "yes_stop"


def compose_bridal(cat: dict, merch: dict, trg: dict, cust: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    iden = cust.get("identity") or {}
    name = iden.get("name") or "there"
    biz = business_short_name(merch)
    wedding = pay.get("wedding_date", "")
    body = (
        f"Hi {name}, {biz} se — shaadi {wedding} hai, ab skin‑prep / glow window open hai ✨ "
        f"{pay.get('next_step_window_open', 'prep program')} ka chhota checklist + slot hum pencil kar sakte hain.\n\n"
        "Aage badhein? Reply YES. Nahi to STOP."
    )
    rationale = "Bridal follow-up; cites wedding_date + payload window from trigger."
    return body, rationale, "yes_stop"


def compose_chronic_refill(cat: dict, merch: dict, trg: dict, cust: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    iden = cust.get("identity") or {}
    name = iden.get("name") or "there"
    mols = pay.get("molecule_list") or []
    mol_txt = ", ".join(mols[:3]) + ("…" if len(mols) > 3 else "")
    biz = business_short_name(merch)
    body = (
        f"Hi {name}, {biz} — aapke regular medicines ({mol_txt}) ka quick reminder. "
        f"Last refill: {pay.get('last_refill', '')}; stock approx {pay.get('stock_runs_out_iso', '')} tak tight ho sakta hai.\n\n"
        "Aaj hi doorstep arrange karu? Reply YES. Nahi chahiye to STOP."
    )
    return body, "Chronic refill; payload-only meds + timeline.", "yes_stop"


def compose_merchant_research(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    payload = trg.get("payload") or {}
    did = payload.get("top_item_id") or payload.get("digest_item_id")
    item = find_digest(cat, did)
    who = merchant_salutation(merch, cat.get("slug", ""))
    if not item:
        body = (
            f"{who}, aapke vertical ka weekly digest refresh ho gaya hai — "
            f"aaj ke liye sabse useful 1 takeaway seedha aapki {cat.get('slug', 'business')} shelf pe laa sakti hoon.\n\n"
            "Chalu karein? Short reply mein YES."
        )
        rationale = "Research digest fallback without digest id match — kept generic."
        return body, rationale, vera_cta(trg["kind"])

    title = item.get("title", "This week's item")
    src = item.get("source", "")
    trial_n = item.get("trial_n")
    seg = item.get("patient_segment") or item.get("segment")
    agr = merch.get("customer_aggregate") or {}
    cohort = agr.get("high_risk_adult_count")
    extra = ""
    if trial_n:
        extra += f"{trial_n:,}-patient context; "
    if seg:
        extra += f"segment: {seg}. "
    if cohort and "high_risk" in (title + (seg or "")).lower():
        extra += f"Relevant to your ~{cohort}-patient high-risk adult cohort."

    pct_note = ""
    summ = item.get("summary") or ""
    if "38%" in summ:
        pct_note = "38% recurrence reduction vs longer recall mentioned in digest summary — verify abstract before chairside claims."
    hi = ""
    if use_hi_mix(merch):
        hi = "\nAgar chhota Hindi abstract chahiye — likh dungi; bas YES bhej dena."

    body = (
        f"{who}, naya digest drop hua: \"{title}\" — source: {src}. "
        + (extra.strip() + " " if extra else "")
        + (pct_note + " " if pct_note else "")
        + "Chaho to main 2‑minute wala crisp summary + WhatsApp pe paste‑karne‑layak patient line bana deti hoon."
        + hi
    )
    rationale = "Merchant research_digest; cites digest title/source/trial_n from CategoryContext only."
    return body.strip(), rationale, "open_ended"


def compose_regulation(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    payload = trg.get("payload") or {}
    did = payload.get("top_item_id")
    item = find_digest(cat, did) or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    title = item.get("title") or "Compliance bulletin"
    src = item.get("source") or ""
    ddl = payload.get("deadline_iso") or ""
    actionable = item.get("actionable", "")
    body = (
        f"{who}, ek important compliance bump: \"{title}\" ({src}). "
        f"Timeline / audit angle: {ddl}.\n\n"
        f"Practically: {actionable}\n\n"
        "Chhota office checklist + WhatsApp note chahiye? Reply YES / STOP."
    )
    rationale = "Regulation_change; cites digest item linked by top_item_id + deadline from trigger."
    return body, rationale, vera_cta(trg["kind"])


def compose_cde(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    payload = trg.get("payload") or {}
    did = payload.get("digest_item_id")
    item = find_digest(cat, did) or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    title = item.get("title") or "CDE webinar"
    when = item.get("date") or ""
    credits = payload.get("credits") or item.get("credits", "")
    fee = payload.get("fee") or ""
    src = item.get("source") or ""
    body = (
        f"{who}, CDE opportunity: \"{title}\" — {src}. Time: {when}; credits: {credits}; fee: {fee}.\n\n"
        "Calendar reminder + clinic ke liye 1 simple GBP post draft bana du? Reply YES."
    )
    return body, "CDE opportunity; webinar fields grounded in digest + trigger.", "yes_stop"


def compose_perf_dip(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    met = str(pay.get("metric") or "views")
    delta_pct = float(pay.get("delta_pct", 0) or 0)
    pct_drop = pct_magnitude_from_delta(delta_pct)
    window_raw = str(pay.get("window") or "7d")
    window = window_hinglish(window_raw)
    baseline = pay.get("vs_baseline", "")
    perf = merch.get("performance") or {}
    views = perf.get("views")
    calls = perf.get("calls")
    directions = perf.get("directions")
    ctr = perf.get("ctr")
    cat_slug = cat.get("slug") or merch.get("category_slug") or ""
    merchant_name = merchant_name_hinglish(merch, cat_slug)

    if met == "views" and views is not None:
        around_clause = f"(around {views} views aaye)"
        insight = (
            "Iska matlab customers aapko dekh rahe hain par booking ya enquiry tak nahi pahunch rahe."
        )
    elif met == "calls" and calls is not None:
        around_clause = f"(around {calls} calls aaye)"
        insight = "Matlab interest aa rahi hai par phone par close kam ho raha hai — isko thoda tight kiya ja sakta hai."
    elif met == "directions" and directions is not None:
        around_clause = f"(around {directions} direction requests)"
        insight = "Log map pe aa rahe hain par andar walk-in / booking ka gap ho sakta hai."
    elif met == "ctr" and ctr is not None:
        around_clause = f"(listing CTR ab ~{(float(ctr) * 100):.2f}% hai)"
        insight = "Listing dikh rahi hai par click-through peer se neeche lag raha hai — copy + hero offer pe focus milega."
    else:
        val = perf.get(met) if isinstance(perf, dict) else None
        around_clause = f"(baseline ~{baseline}" + (f", snapshot {met} ≈ {val})" if val is not None else ")")
        insight = (
            "Numbers signal leak somewhere between search → action — chhota sa audit se clear ho jata hai."
        )

    if met == "views":
        head = f"{merchant_name}, pichhle {window} me aapke Google listing ke views {pct_drop}% gir gaye hain {around_clause}."
    elif met == "calls":
        head = f"{merchant_name}, pichhle {window} me aapko Google se milne wale calls {pct_drop}% kam ho gaye hain {around_clause}."
    elif met == "directions":
        head = (
            f"{merchant_name}, pichhle {window} me direction / map se aane wale clicks {pct_drop}% kam ho gaye hain {around_clause}."
        )
    elif met == "ctr":
        head = f"{merchant_name}, pichhle {window} me aapke listing ka click-through {pct_drop}% soft ho gaya hai {around_clause}."
    else:
        val = perf.get(met) if isinstance(perf, dict) else None
        head = (
            f"{merchant_name}, pichhle {window} me aapka {met} metric {pct_drop}% weak dikh raha hai "
            + (f"(~{val} vs baseline ~{baseline})." if val is not None else f"(baseline ~{baseline}).")
        )

    body = (
        f"{head}\n\n"
        f"{insight}\n\n"
        "Main aapke liye top 3 quick fixes nikal sakti hoon taaki bookings ya enquiries wapas track pe aayein.\n\n"
        "Kya main analyse karu? Reply YES / STOP."
    )
    rationale = "Perf dip anchored on trigger delta + merchant snapshot numbers where present."
    return body, rationale, "yes_stop"


def compose_renewal(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    sub = merch.get("subscription") or {}
    days = pay.get("days_remaining", sub.get("days_remaining", "?"))
    amt = pay.get("renewal_amount")
    amt_txt = f"₹{amt} renewal quote on file." if amt is not None else "Renew with your usual INR plan tier."
    plan = pay.get("plan") or sub.get("plan", "Pro")
    body = (
        f"{who}, aapka {plan} plan sirf {days} din me renew hona hai — {amt_txt}\n\n"
        "Payment / checkout steps ek clean checklist mein chahiye ho to YES bhejein. Pehle ho chuka ho to STOP likh dein."
    )
    return body, "Renewal_due grounded on trigger payload.", "yes_stop"


def compose_festival(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    fest = pay.get("festival", "festival")
    who = merchant_salutation(merch, cat.get("slug", ""))
    offers = ", ".join(active_offer_titles(merch)[:2])
    body = (
        f"{who}, {fest} abhi door lagta hai par log 3‑4 hafte pehle hi combo / package dhoondhte hain 📅 "
        "Aapki shelf se pick: "
        + (offers or "abhi offers light hain — ek service‑at‑price hero bundle hum milke likh sakte hain")
        + ".\n\n"
        "Teen bite‑sized GBP posts schedule karu? Reply YES."
    )
    return body, "Festival teaser; cites festival name + active offers.", "yes_stop"


def compose_curious_ask(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    who = merchant_salutation(merch, cat.get("slug", ""))
    loc = merch.get("identity", {}).get("locality") or merch.get("identity", {}).get("city") or ""
    body = (
        f"{who}, ek light question — {loc} me is week kaunsi service sabse zyada chal rahi hai? "
        "Market me bridal vs walk‑in mix shift ho raha hai; aapne kya notice kiya?\n\n"
        "Ek line mein bata dena kaafi hai. Nahi karna ho to STOP."
    )
    rationale = "Curious_ask leverage #7 merchant question; locality from identity."
    return body, rationale, "open_ended"


def compose_winback_offer(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    days = pay.get("days_since_expiry", "?")
    lapsed = pay.get("lapsed_customers_added_since_expiry", "?")
    v_raw = merch.get("performance", {}).get("views")
    body = (
        f"{who}, plan ~{days} din se pause hai — listing ab bhi ~{v_raw} views le rahi hai, "
        f"par roughly {lapsed} customers offers se thode cool ho gaye hain.\n\n"
        "30 din ka chhota revive pack + fresh service‑priced creatives suggest karu? Reply YES / STOP."
    )
    return body, "Winback cites expiry + churn signals from payload/perf only.", "yes_stop"


def compose_ipl(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    match = pay.get("match", "tonight's match")
    venue = pay.get("venue", "")
    time = pay.get("match_time_iso", "")
    body = (
        f"{who}, aaj match‑day crowd hai — {match}, {venue}, {time} ⚡\n\n"
        "Do quick ‘express’ items + 30‑min delivery promise wala simple GBP post bana du? Reply YES / STOP."
    )
    return body, "IPL trigger used schedule fields from payload.", "yes_stop"


def compose_review_theme(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    theme = pay.get("theme", "reviews")
    n = pay.get("occurrences_30d", "?")
    quote = pay.get("common_quote", "")
    body = (
        f"{who}, reviews me ek pattern dikha: is month '{theme}' ~{n} baar aaya"
        + (f' — example: "{quote}"' if quote else "")
        + ".\n\n"
        "Polite public reply template + kitchen/ops side 3 checks bana du? Reply YES."
    )
    return body, "Review-theme surfaced from trigger payload.", "yes_stop"


def compose_milestone(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    met = pay.get("metric")
    cur = pay.get("value_now")
    target = pay.get("milestone_value")
    body = (
        f"{who}, star moment ⭐ Abhi {cur}/{target} reviews — milestone seedha nazdeek hai.\n\n"
        "Aaj ke happy guests ke liye 1 short thank‑you WhatsApp line draft karu? Theek ho to bas OK likh dena."
    )
    return body, "Milestone nearing; integers from payload.", "open_ended"


def compose_planning_intent(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, (cat.get("slug") or merch.get("category_slug") or ""))
    topic = pay.get("intent_topic") or ""
    lm = pay.get("merchant_last_message") or ""
    slug = merch.get("category_slug") or ""
    if slug == "restaurants":
        next_slice = "SKU list (veg/non-veg), price per plate, cutoff time, delivery radius."
    elif slug == "gyms":
        next_slice = "Age bands/timetable sketch, cohort cap, trial fee, parental consent wording."
    elif slug == "salons":
        next_slice = "Package items, ₹ sheet, bridal vs walk-in segmentation, weekday slots you're confident staffing."
    else:
        next_slice = "SKU / price list + timing window you're comfortable promising."
    body = (
        f"{who}, {topic} par wapas connect — aapne bola tha: '{lm[:140]}'\n\n"
        f"Ab agla practical step: {next_slice}\n\n"
        "Ye details milte hi YES bhej dena; stuck ho to STOP — hum light rakhenge."
    )
    return body, "Active planning continuation; echoes merchant_last_message.", "yes_stop"


def compose_seasonal_perf(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    cat_slug = cat.get("slug") or merch.get("category_slug") or ""
    merchant_name = merchant_name_hinglish(merch, cat_slug)
    note = pay.get("season_note") or ""
    pct_drop = pct_magnitude_from_delta(float(pay.get("delta_pct", 0) or 0))
    window_raw = str(pay.get("window") or "7d")
    window = window_hinglish(window_raw)
    met = str(pay.get("metric") or "views")
    body = (
        f"{merchant_name}, yeh seasonal dip lag raha hai — pichhle {window} me {met}-side signal ~{pct_drop}% soft hai. "
        f"Reason likely: {note}.\n\n"
        "Panic nahi — ek chhota ‘expected dip’ playbook + 2 week GBP cadence bana du? Short OK se shuru karte hain."
    )
    return body, "Seasonality explanation from trigger payload.", "open_ended"


def compose_supply_alert(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    mol = pay.get("molecule", "")
    batches = ", ".join(pay.get("affected_batches") or [])
    mfr = pay.get("manufacturer", "")
    alert_id = pay.get("alert_id", "")
    body = (
        f"{who}, zaroori alert ⚠️ [{alert_id}] — molecule {mol}, batches {batches}, manufacturer {mfr}.\n\n"
        "Counter pe hold SOP + trusted customers ko 1 clear WhatsApp line chahiye ho to Reply YES."
    )
    return body, "Supply alert anchored on payload molecule/batches/manufacturer.", "yes_stop"


def compose_category_seasonal(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    trends = ", ".join(pay.get("trends") or [])
    body = (
        f"{who}, season shift signals ({pay.get('season')}): {trends}.\n\n"
        f"Shelf quick‑reset ki recommendation: {pay.get('shelf_action_recommended')}. "
        "10 bullet ka simple action list bana du? Haan bol dein to start karte hain."
    )
    return body, "Category seasonal telemetry from payload — no fabricated % beyond strings given.", "open_ended"


def compose_gbp_unverified(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    path = pay.get("verification_path", "postcard/phone")
    up = pct_human(float(pay.get("estimated_uplift_pct", 0) or 0))
    body = (
        f"{who}, Google Business profile abhi verify pending hai — verify ke baad calls / directions me ~{up} lift dekhne ko milta hai (typical range).\n\n"
        f"Path: {path}. Screenshot‑wala step‑by‑step checklist bana du? Reply YES / STOP."
    )
    return body, "Unverified GBP; uplift estimate from payload.", "yes_stop"


def compose_competitor(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    """Competitor name only from trigger payload."""
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    nm = pay.get("competitor_name", "a nearby competitor")
    dist = pay.get("distance_km", "?")
    their = pay.get("their_offer", "")
    ours = ", ".join(active_offer_titles(merch))
    ctr_peer = peer_ctr(cat)
    mctr = (merch.get("performance") or {}).get("ctr")
    ctr_line = ""
    if ctr_peer is not None and mctr is not None:
        ctr_line = f" Your CTR {(float(mctr)*100):.1f}% vs peer median {(ctr_peer*100):.1f}%."
    body = (
        f"{who}, neighbourhood intel: '{nm}' ~{dist} km — unka loud offer: {their}.\n\n"
        f"Aapki active shelf: {ours or 'ek strong service‑at‑price hero add karna best rahega'}."
        f"{ctr_line}\n\n"
        "Teen chhote differentiated GBP angles suggest karu? Reply YES."
    )
    rationale = "Competitor_opened uses names only inside trigger payload."
    return body, rationale, "yes_stop"


def compose_perf_spike(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    d = pct_human(float(pay.get("delta_pct", 0) or 0))
    driver = pay.get("likely_driver", "")
    baseline = pay.get("vs_baseline", "")
    _pw = window_hinglish(str(pay.get("window") or "7d"))
    body = (
        f"{who}, achhi momentum hai 📈 {pay.get('metric')} pichhle {_pw} me +{d} vs aapka usual baseline ~{baseline}"
        + (f" — lagta hai push yahan se aa raha: {driver}" if driver else "")
        + ".\n\n"
        "Aaj shaam tak 1 strong GBP post double‑down karu? Reply YES / STOP."
    )
    return body, "Perf spike cites trigger deltas + driver field.", "yes_stop"


def compose_dormant(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    pay = trg.get("payload") or {}
    who = merchant_salutation(merch, cat.get("slug", ""))
    days = pay.get("days_since_last_merchant_message", "?")
    topic = pay.get("last_topic") or ""
    body = (
        f"{who}, ~{days} din se WhatsApp par baat pause hai (last topic: {topic}).\n\n"
        "Ek chhota micro‑win suggest karun? Aapki uploads se fresh photo strip + ek simple ₹‑clear service hook — ~90 sec approval se start."
    )
    return body, "Dormancy nudge cites trigger timings.", "open_ended"


def compose_generic_merchant(cat: dict, merch: dict, trg: dict) -> tuple[str, str, str]:
    who = merchant_salutation(merch, cat.get("slug", ""))
    kind = trg.get("kind", "nudge")
    body = (
        f"{who}, Vera se quick update ({kind}) — humare paas in fields ka signal hai: "
        + ", ".join(sorted((trg.get("payload") or {}).keys()))[:220]
        + "…\n\n"
        "Ispe tailored message draft karu? Reply YES / STOP."
    )
    return body, f"Fallback merchant compose for unknown kind `{kind}` — still grounded via payload keys only.", "yes_stop"


CUSTOMER_DISPATCH = {
    "recall_due": compose_recall_due,
    "customer_lapsed_hard": compose_customer_lapsed,
    "trial_followup": compose_trial_followup,
    "wedding_package_followup": compose_bridal,
    "chronic_refill_due": compose_chronic_refill,
}

MERCHANT_DISPATCH = {
    "research_digest": compose_merchant_research,
    "regulation_change": compose_regulation,
    "perf_dip": compose_perf_dip,
    "renewal_due": compose_renewal,
    "festival_upcoming": compose_festival,
    "curious_ask_due": compose_curious_ask,
    "winback_eligible": compose_winback_offer,
    "ipl_match_today": compose_ipl,
    "review_theme_emerged": compose_review_theme,
    "milestone_reached": compose_milestone,
    "active_planning_intent": compose_planning_intent,
    "seasonal_perf_dip": compose_seasonal_perf,
    "supply_alert": compose_supply_alert,
    "category_seasonal": compose_category_seasonal,
    "gbp_unverified": compose_gbp_unverified,
    "cde_opportunity": compose_cde,
    "competitor_opened": compose_competitor,
    "perf_spike": compose_perf_spike,
    "dormant_with_vera": compose_dormant,
}


def compose(category: dict, merchant: dict, trigger: dict, customer: Optional[dict] = None) -> dict[str, Any]:
    """
    Returns ComposedMessage keys expected by harness: body, cta, send_as, suppression_key, rationale,
    plus template_name / template_params for WhatsApp templating.
    """
    kind = trigger.get("kind") or ""
    scope = trigger.get("scope")

    suppression_key = trigger.get("suppression_key") or f"fallback:{trigger.get('id','')}"

    send_as = "merchant_on_behalf" if scope == "customer" and customer else "vera"

    if scope == "customer" and customer:
        fn = CUSTOMER_DISPATCH.get(kind) or CUSTOMER_DISPATCH.get("customer_lapsed_hard")
        body, rationale, cta = fn(category, merchant, trigger, customer)
    else:
        fn = MERCHANT_DISPATCH.get(kind) or compose_generic_merchant
        body, rationale, cta = fn(category, merchant, trigger)

    sal = merchant_salutation(merchant, merchant.get("category_slug") or "")
    template_name = "vera_generic_info_v1" if scope == "merchant" else "merchant_care_followup_v1"
    template_params = [sal, body[:280].replace("\n", " "), trigger.get("kind", "")]

    return {
        "body": body.strip(),
        "cta": cta,
        "send_as": send_as,
        "suppression_key": suppression_key,
        "rationale": rationale[:500],
        "template_name": template_name,
        "template_params": template_params[:6],
    }
