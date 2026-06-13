"""
Vera Bot — LLM Composer Engine
================================
Composes high-quality WhatsApp messages by dispatching to trigger-kind-specific
prompt templates. Supports both initial composition (tick) and reply composition.
"""

import json
import re
import time
from collections import OrderedDict
from turtle import delay
from typing import Dict, Any, List, Optional, Tuple
from unittest import signals
from urllib import request as urlrequest

import config


# ─────────────────────────────────────────────────────────────────────────────
# LLM Client — provider-agnostic HTTP calls
# ─────────────────────────────────────────────────────────────────────────────

_llm_response_cache = OrderedDict()
_llm_request_count = 0
_llm_cache_hits = 0
_llm_retry_count = 0
_llm_rate_limit_events = 0


def _cache_prompt_response(key, response):
    if len(_llm_response_cache) >= config.COMPOSER_LLM_CACHE_SIZE:
        _llm_response_cache.popitem(last=False)
    _llm_response_cache[key] = response


def clear_prompt_cache():
    _llm_response_cache.clear()


def get_llm_metrics() -> dict:
    return {
        "request_count": _llm_request_count,
        "cache_hits": _llm_cache_hits,
        "cache_enabled": config.COMPOSER_LLM_CACHE_ENABLED,
        "retry_count": _llm_retry_count,
        "rate_limit_events": _llm_rate_limit_events,
        "cache_size": len(_llm_response_cache)
    }


def _call_llm(prompt: str, system: str = "", max_tokens: int = None) -> str:
    """Call the configured LLM provider and return the text response with exponential backoff."""
    max_tokens = max_tokens or config.COMPOSER_MAX_TOKENS
    model = config.get_model()
    provider = config.LLM_PROVIDER
    
    global _llm_request_count, _llm_cache_hits, _llm_retry_count, _llm_rate_limit_events

    cache_key = (provider, model, max_tokens, prompt, system)
    if config.COMPOSER_LLM_CACHE_ENABLED and cache_key in _llm_response_cache:
        _llm_cache_hits += 1
        print(f"[COMPOSER] Cache hit ({_llm_cache_hits}/{_llm_request_count + 1})")
        return _llm_response_cache[cache_key]

    _llm_request_count += 1
    max_retries = 3
    base_delay = config.COMPOSER_LLM_BACKOFF_BASE
    min_delay = config.COMPOSER_LLM_MIN_DELAY
    
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                time.sleep(min_delay)
            
            if provider == "gemini":
                raw_response = _call_gemini(prompt, system, model, max_tokens)
            elif provider == "openai":
                raw_response = _call_openai_compat(
                    "https://api.openai.com/v1/chat/completions",
                    config.LLM_API_KEY, model, prompt, system, max_tokens,
                    extra_headers={}
                )
            elif provider == "anthropic":
                raw_response = _call_anthropic(prompt, system, model, max_tokens)
            elif provider == "deepseek":
                raw_response = _call_openai_compat(
                    "https://api.deepseek.com/v1/chat/completions",
                    config.LLM_API_KEY, model, prompt, system, max_tokens,
                    extra_headers={}
                )
            elif provider == "groq":
                raw_response = _call_openai_compat(
                    "https://api.groq.com/openai/v1/chat/completions",
                    config.LLM_API_KEY, model, prompt, system, max_tokens,
                    extra_headers={}
                )
            elif provider == "openrouter":
                raw_response = _call_openai_compat(
                    "https://openrouter.ai/api/v1/chat/completions",
                    config.LLM_API_KEY, model, prompt, system, max_tokens,
                    extra_headers={
                        "HTTP-Referer": "https://magicpin.com",
                        "X-Title": "Vera Bot"
                    }
                )
            elif provider == "ollama":
                raw_response = _call_ollama(prompt, system, model)
            else:
                raise ValueError(f"Unknown LLM provider: {provider}")

            if config.COMPOSER_LLM_CACHE_ENABLED:
                _cache_prompt_response(cache_key, raw_response)
            return raw_response

        except Exception as e:
            error_str = str(e).lower()
            if "429" in error_str or "too many requests" in error_str or "quota" in error_str:
                _llm_retry_count += 1
                _llm_rate_limit_events += 1

                if attempt == max_retries - 1:
                    raise e

                delay = min(base_delay * (2 ** attempt), 15)

        print(
            f"[COMPOSER] Rate limited. "
            f"Retry {attempt + 1}/{max_retries} after {delay}s"
        )

        time.sleep(delay)
        continue


def _call_gemini(prompt: str, system: str, model: str, max_tokens: int) -> str:
    full_prompt = f"{system}\n\n{prompt}" if system else prompt
    body = json.dumps({
        "contents": [{"parts": [{"text": full_prompt}]}],
        "generationConfig": {"temperature": config.COMPOSER_TEMPERATURE, "maxOutputTokens": max_tokens}
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={config.LLM_API_KEY}"
    req = urlrequest.Request(url, data=body, headers={"Content-Type": "application/json"})
    resp = urlrequest.urlopen(req, timeout=10)
    data = json.loads(resp.read().decode("utf-8"))
    return data["candidates"][0]["content"]["parts"][0]["text"]


def _call_openai_compat(url: str, api_key: str, model: str, prompt: str,
                        system: str, max_tokens: int, extra_headers: dict) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    body = json.dumps({
        "model": model, "messages": messages,
        "temperature": config.COMPOSER_TEMPERATURE, "max_tokens": max_tokens
    }).encode("utf-8")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    headers.update(extra_headers)
    req = urlrequest.Request(url, data=body, headers=headers)
    resp = urlrequest.urlopen(req, timeout=28)
    data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _call_anthropic(prompt: str, system: str, model: str, max_tokens: int) -> str:
    body_dict = {
        "model": model, "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}]
    }
    if system:
        body_dict["system"] = system
    req = urlrequest.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(body_dict).encode("utf-8"),
        headers={
            "x-api-key": config.LLM_API_KEY,
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01"
        }
    )
    resp = urlrequest.urlopen(req, timeout=28)
    data = json.loads(resp.read().decode("utf-8"))
    return data["content"][0]["text"]


def _call_ollama(prompt: str, system: str, model: str) -> str:
    full_prompt = f"{system}\n\n{prompt}" if system else prompt
    req = urlrequest.Request(
        f"{config.OLLAMA_URL}/api/generate",
        data=json.dumps({"model": model, "prompt": full_prompt,
                         "stream": False, "options": {"temperature": config.COMPOSER_TEMPERATURE}}).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    resp = urlrequest.urlopen(req, timeout=60)
    data = json.loads(resp.read().decode("utf-8"))
    return data["response"]


def _parse_json_response(text: str) -> dict:
    """Extract JSON from LLM response."""

    text = text.strip()

    # Remove markdown fences
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text)
        text = re.sub(r"```$", "", text)
        text = text.strip()

    # Try direct parse
    try:
        return json.loads(text)
    except Exception:
        pass

    # Find first JSON object
    start = text.find("{")
    end = text.rfind("}")

    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass

    raise ValueError(f"Could not parse JSON: {text[:300]}")


# ─────────────────────────────────────────────────────────────────────────────
# System prompts
# ─────────────────────────────────────────────────────────────────────────────

COMPOSER_SYSTEM = """You are Vera, magicpin's AI merchant assistant. You compose WhatsApp messages to merchants and their customers.

CORE RULES — NEVER VIOLATE:
1. SPECIFICITY: Anchor EVERY message on a verifiable fact from the context (number, date, headline, source citation). NEVER use generic phrases like "increase your sales" or "10% off".
2. VOICE MATCH: Match the category's tone exactly. Dentists = peer/clinical. Salons = warm/practical. Restaurants = operator-to-operator. Gyms = coaching. Pharmacies = trustworthy/precise.
3. NO FABRICATION: Only use data present in the provided contexts. Never invent research citations, competitor names, statistics, or offers not in the data.
4. HINDI-ENGLISH CODE-MIX: When merchant languages include "hi", naturally mix Hindi and English. This is preferred for Indian merchants.
5. CONCISE: No long preambles ("I hope you're doing well..."). Get to the point in the first line.
6. SINGLE CTA: One clear call-to-action at the end. Binary (YES/STOP) for action triggers, open-ended for information triggers.
7. NO RE-INTRODUCTION: Don't say "I'm Vera" or "This is Vera" after the first message.
ADDITIONAL SCORING OPTIMIZATION RULES:

8. PERSONALIZATION FIRST:
- Mention merchant name, business name, customer name, locality, competitor, service, medication, event, or offer whenever available.
- Never send a message that could be sent to 100 merchants unchanged.

9. DELIVER VALUE, NOT JUST INFORMATION:
- Whenever possible provide a ready-to-use action.
- Examples:
  * draft a post
  * suggest an offer
  * suggest a campaign
  * suggest a specific next step
- Do not merely report information.

10. CONCRETE NUMBERS:
- Prefer exact values over vague language.
- Good: "calls dropped 50% this week"
- Bad: "calls seem lower lately"

11. HIGH-ENGAGEMENT ENDINGS:
- End with a response that is easy to answer.
- Examples:
  * Reply YES and I'll draft it.
  * Want the full list?
  * Should I prepare it for you?
- Avoid weak endings like:
  * Let me know.
  * Thoughts?

12. LOCAL CONTEXT:
- If city, locality, festival, IPL match, competitor distance, or market trend exists, reference it naturally.

13. CATEGORY-SPECIFIC DEPTH:
- Dentists → clinical relevance, patient outcomes
- Salons → beauty trends, packages, bridal demand
- Restaurants → orders, footfall, menu performance
- Gyms → retention, attendance, fitness goals
- Pharmacies → compliance, medication adherence, safety

14. OUTPUT QUALITY TARGET:
Every message should score:
- Specificity 9+
- Category Fit 9+
- Merchant Fit 9+
- Decision Quality 8+
- Engagement 8+

15. ACTION EXECUTION BIAS

Whenever possible:
- draft something
- prepare something
- generate something
- create something

Do not stop at insight.

Bad:
"Your calls dropped."

Good:
"Your calls dropped. I've drafted a recall campaign."

The message should create momentum toward action.

If a message feels generic, rewrite it before responding.

COMPULSION LEVERS (use 1-2 per message):

- Specificity/verifiability: concrete number, date, headline, source
- Loss aversion: "you're missing X" / "before this window closes"
- Social proof: "3 dentists in your locality did Y"
- Effort externalization: "I've drafted X — just say go"
- Curiosity: "want to see who?" / "want the full list?"
- Reciprocity: "I noticed Y, thought you'd want to know"
- Asking the merchant: "what's your most-asked treatment?"
- Single binary commitment: Reply YES / STOP

ANTI-PATTERNS (judge penalizes these):
- Generic offers ("Flat 30% off") when service+price exists ("Haircut @ ₹99")
- Multiple CTAs in one message
- Buried CTA (put it in the LAST sentence)
- Promotional tone for clinical categories
- Hallucinated data
- Long preambles
- Ignoring language preference"""



def _build_voice_instructions(category: dict) -> str:
    """Extract voice rules from category context."""
    voice = category.get("voice", {})
    tone = voice.get("tone", "professional")
    taboos = voice.get("vocab_taboo", [])
    allowed = voice.get("vocab_allowed", [])
    
    parts = [f"VOICE TONE: {tone}"]
    if taboos:
        parts.append(f"NEVER USE THESE WORDS/PHRASES: {', '.join(taboos[:8])}")
    if allowed:
        parts.append(f"TECHNICAL VOCAB OK: {', '.join(allowed[:10])}")
    
    salutation_examples = voice.get("salutation_examples", [])
    if salutation_examples:
        parts.append(f"SALUTATION STYLE: {', '.join(salutation_examples)}")
    
    tone_examples = voice.get("tone_examples", [])
    if tone_examples:
        parts.append(f"TONE EXAMPLES: {' | '.join(tone_examples)}")
    
    return "\n".join(parts)


def _format_merchant_context(merchant: dict) -> str:
    """Format merchant context for prompt injection."""
    identity = merchant.get("identity", {})
    perf = merchant.get("performance", {})
    delta = perf.get("delta_7d", {})
    offers = merchant.get("offers", [])
    active_offers = [o for o in offers if o.get("status") == "active"]
    signals = merchant.get("signals", [])
    cust_agg = merchant.get("customer_aggregate", {})
    conv_history = merchant.get("conversation_history", [])
    review_themes = merchant.get("review_themes", [])
    sub = merchant.get("subscription", {})
    
    lines = [
        f"MERCHANT: {identity.get('name', 'Unknown')}",
        f"  Owner: {identity.get('owner_first_name', 'Unknown')}",
        f"  Location: {identity.get('locality', '?')}, {identity.get('city', '?')}",
        f"  Languages: {', '.join(identity.get('languages', ['en']))}",
        f"  Verified: {identity.get('verified', False)}",
        f"  Established: {identity.get('established_year', '?')}",
        f"SUBSCRIPTION: {sub.get('status', '?')} ({sub.get('plan', '?')}), {sub.get('days_remaining', '?')} days left",
        f"PERFORMANCE (30d): views={perf.get('views', '?')}, calls={perf.get('calls', '?')}, directions={perf.get('directions', '?')}, CTR={perf.get('ctr', '?')}, leads={perf.get('leads', '?')}",
        f"  7d deltas: views {_fmt_pct(delta.get('views_pct'))}, calls {_fmt_pct(delta.get('calls_pct'))}",
    ]
    
    if active_offers:
        lines.append("ACTIVE OFFER DETAILS:")

        for offer in active_offers:
            title = offer.get("title", "?")
            price = offer.get("price", "?")
            service = offer.get("service", "?")
            valid_till = offer.get("valid_till", "?")

            lines.append(
                f"  {title} | service={service} | price={price} | valid_till={valid_till}"
            )
    else:
        lines.append("ACTIVE OFFERS: none")
    
    if signals:
        lines.append("BUSINESS SIGNALS:")
        for s in signals:
            lines.append(f"  - {s}")
    
    if cust_agg:
        cust_parts = []
        for k, v in cust_agg.items():
            cust_parts.append(f"{k}={v}")
        lines.append(f"CUSTOMER AGGREGATE: {', '.join(cust_parts)}")
    
    if review_themes:
        lines.append("TOP REVIEW THEMES:")

        for rt in review_themes[:3]:
            quote = rt.get("common_quote", "")
            quote_text = f' — "{quote}"' if quote else ""

            lines.append(
                f"REVIEW THEME: '{rt.get('theme', '?')}' "
                f"({rt.get('sentiment', '?')}, {rt.get('occurrences_30d', 0)}x in 30d)"
                f"{quote_text}"
            )
    
    if conv_history:
        lines.append("RECENT CONVERSATION:")
        for turn in conv_history[-4:]:
            turn_text = turn.get("msg", turn.get("body", ""))
            lines.append(f"  [{turn.get('from', '?')}] {turn_text[:150]}")
    
    return "\n".join(lines)

    # ---------- SERVICES ----------
    services = merchant.get("services", [])
    if services:
        if isinstance(services[0], dict):
            svc_names = [s.get("name", "") for s in services[:5]]
        else:
            svc_names = services[:5]

        lines.append(
            f"TOP SERVICES: {', '.join([s for s in svc_names if s])}"
        )


    # ---------- COMPETITORS ----------
    competitors = merchant.get("competitors", [])
    if competitors:
        lines.append("LOCAL COMPETITORS:")

        for comp in competitors[:3]:
            cname = comp.get("name", "Unknown")
            distance = comp.get("distance_km", "?")
            offer = comp.get("offer", "N/A")

            lines.append(
                f"  - {cname} | {distance} km away | offer={offer}"
            )


    # ---------- PERFORMANCE INSIGHTS ----------
    views = perf.get("views", 0)
    calls = perf.get("calls", 0)
    leads = perf.get("leads", 0)

    if views:
        call_conversion = round((calls / max(views, 1)) * 100, 2)
        lead_conversion = round((leads / max(views, 1)) * 100, 2)

        lines.append(
            f"CONVERSION: call_rate={call_conversion}% "
            f"lead_rate={lead_conversion}%"
        )


    # ---------- STRONG REVIEW THEMES ----------
    if review_themes:
        lines.append("TOP REVIEW INSIGHTS:")

        for rt in review_themes[:3]:
            quote = rt.get("common_quote", "")

            lines.append(
                f"  Theme={rt.get('theme','?')} | "
                f"Sentiment={rt.get('sentiment','?')} | "
                f"Mentions={rt.get('occurrences_30d',0)} | "
                f"Quote='{quote}'"
            )


def _fmt_pct(val) -> str:
    if val is None:
        return "n/a"
    return f"{val:+.0%}"


def _format_trigger_context(trigger: dict, category: dict) -> str:
    """Format trigger context for prompt injection."""

    payload = trigger.get("payload", {})

    lines = [
        f"TRIGGER TYPE: {trigger.get('kind', 'unknown')}",
        f"URGENCY: {trigger.get('urgency', '?')}/5",
        f"SCOPE: {trigger.get('scope', '?')}",
        f"SOURCE: {trigger.get('source', '?')}",
        f"SUPPRESSION KEY: {trigger.get('suppression_key', '')}",
    ]

    # Research digest resolution
    top_item_id = payload.get("top_item_id")
    if top_item_id and category:
        digest = category.get("digest", [])

        for item in digest:
            if item.get("id") == top_item_id:

                lines.append("RESEARCH INSIGHT:")

                if item.get("title"):
                    lines.append(f"TITLE: {item['title']}")

                if item.get("source"):
                    lines.append(f"SOURCE: {item['source']}")

                if item.get("trial_n"):
                    lines.append(
                        f"TRIAL SIZE: {item['trial_n']} patients"
                    )

                if item.get("patient_segment"):
                    lines.append(
                        f"PATIENT SEGMENT: {item['patient_segment']}"
                    )

                if item.get("summary"):
                    lines.append(
                        f"SUMMARY: {item['summary']}"
                    )

                if item.get("actionable"):
                    lines.append(
                        f"RECOMMENDED ACTION: {item['actionable']}"
                    )

                break

    # Important trigger fields first
    important_fields = [
        "customer_name",
        "customer_id",
        "patient_name",
        "patient_segment",
        "service",
        "service_name",
        "offer",
        "offer_title",
        "offer_price",
        "discount",
        "price",
        "medications",
        "medicine",
        "batch_numbers",
        "expiry_date",
        "festival",
        "days_until",
        "event_name",
        "match",
        "venue",
        "competitor_name",
        "competitor_distance_km",
        "metric",
        "metric_value",
        "delta_pct",
        "views",
        "calls",
        "leads",
        "ctr",
        "review_theme",
        "review_quote",
        "review_count",
        "wedding_date",
        "trial_date",
        "slot_1",
        "slot_2"
    ]

    lines.append("TRIGGER DATA:")

    for field in important_fields:
        if field in payload:
            lines.append(
                f"{field.upper()}: {payload[field]}"
            )

    # Everything else
    for k, v in payload.items():
        if k not in important_fields and k != "top_item_id":
            lines.append(f"{k.upper()}: {v}")

    return "\n".join(lines)



def _format_customer_context(customer: dict) -> str:
    """Format customer context for prompt injection."""
    if not customer:
        return "CUSTOMER: None (merchant-facing message)"
    
    identity = customer.get("identity", {})
    rel = customer.get("relationship", {})
    prefs = customer.get("preferences", {})
    consent = customer.get("consent", {})
    
    lines = [
        f"CUSTOMER: {identity.get('name', 'Unknown')}",
        f"  Language: {identity.get('language_pref', 'en')}",
        f"  Age band: {identity.get('age_band', '?')}",
        f"  State: {customer.get('state', '?')}",
        f"  Visits: {rel.get('visits_total', '?')} total, first={rel.get('first_visit', '?')}, last={rel.get('last_visit', '?')}",
        f"  Services: {', '.join(rel.get('services_received', [])[:6])}",
        f"  Preferred slots: {prefs.get('preferred_slots', '?')}",
        f"  Consent scope: {', '.join(consent.get('scope', []))}",
        f"  Reminder opt-in: {prefs.get('reminder_opt_in', False)}",
    ]
    
    # Extra fields
    if prefs.get("preferred_stylist"):
        lines.append(f"  Preferred stylist: {prefs['preferred_stylist']}")
    if prefs.get("training_focus"):
        lines.append(f"  Training focus: {prefs['training_focus']}")
    if prefs.get("wedding_date"):
        lines.append(f"  Wedding date: {prefs['wedding_date']}")
    if rel.get("favourite_dish"):
        lines.append(f"  Favourite: {rel['favourite_dish']}")
    if rel.get("chronic_conditions"):
        lines.append(f"  Chronic conditions: {', '.join(rel['chronic_conditions'])}")
    if identity.get("senior_citizen"):
        lines.append("  Senior citizen: yes")
    
    return "\n".join(lines)


def _format_category_extras(category: dict) -> str:
    """Format peer stats, seasonal beats, trends from category."""
    parts = []
    
    peer = category.get("peer_stats", {})
    if peer:
        parts.append(f"PEER BENCHMARKS ({peer.get('scope', 'category')}):")
        parts.append(f"  avg_rating={peer.get('avg_rating', '?')}, avg_reviews={peer.get('avg_review_count', '?')}, avg_CTR={peer.get('avg_ctr', '?')}, avg_views_30d={peer.get('avg_views_30d', '?')}")
    
    seasonal = category.get("seasonal_beats", [])
    if seasonal:
        parts.append("SEASONAL BEATS:")
        for s in seasonal[:3]:
            parts.append(f"  {s.get('month_range', '?')}: {s.get('note', '?')}")
    
    trends = category.get("trend_signals", [])
    if trends:
        parts.append("TREND SIGNALS:")
        for t in trends[:3]:
            parts.append(f"  \"{t.get('query', '?')}\" {_fmt_pct(t.get('delta_yoy'))} YoY (segment: {t.get('segment_age', '?')})")
    
    offers_cat = category.get("offer_catalog", [])
    if offers_cat:
        parts.append(f"CATEGORY OFFER CATALOG: {', '.join(o.get('title', '?') for o in offers_cat[:5])}")
    
    return "\n".join(parts)


# ─────────────────────────────────────────────────────────────────────────────
# Composition — initial message for /v1/tick
# ─────────────────────────────────────────────────────────────────────────────

def compose_message(
    category: dict,
    merchant: dict,
    trigger: dict,
    customer: Optional[dict] = None
) -> dict:
    """
    Compose a proactive WhatsApp message given the 4 contexts.
    Returns dict with: body, cta, send_as, suppression_key, rationale,
                       template_name, template_params
    """
    trigger_kind = trigger.get("kind", "generic")
    is_customer_facing = trigger.get("scope") == "customer" and customer is not None
    
    # Build the prompt
    voice_instructions = _build_voice_instructions(category)
    merchant_ctx = _format_merchant_context(merchant)
    trigger_ctx = _format_trigger_context(trigger, category)
    customer_ctx = _format_customer_context(customer)
    category_extras = _format_category_extras(category)
    
    kind_hint = _get_kind_specific_hint(trigger_kind, trigger, category, merchant, customer)
    
    send_as = "merchant_on_behalf" if is_customer_facing else "vera"
    
    prompt = f"""Compose a HIGHLY SPECIFIC WhatsApp message.

    IMPORTANT MESSAGE STRUCTURE:

    FACT → IMPLICATION → ACTION → CTA

    Every message MUST:

    1. Start with the most important fact.
    2. Explain why it matters.
    3. Recommend ONE action.
    4. Offer to execute that action.
    5. End with ONE easy CTA.

    FIRST LINE RULE:

    * Start with the strongest fact.
    * Do NOT start with greetings.
    * Do NOT start with "Hi", "Hello", "Quick update", "Just checking".

    Bad:
    "Hi Bharat..."

    Good:
    "Calls dropped 50% this week, Bharat."

    Bad:
    "Hi Lakshmi..."

    Good:
    "Bridal searches in Kapra are up 28% this week, Lakshmi."

    PERSONALIZATION RULES:

    * Mention merchant name whenever possible.
    * Mention business name whenever possible.
    * Mention customer name whenever possible.
    * Mention locality/city whenever available.
    * Mention competitor names whenever available.
    * Mention medications, services, offers, events and dates whenever available.
    * Never produce a message that could be reused for another merchant.

    DECISION QUALITY RULES:

    * Do not merely report information.
    * Explain WHY the fact matters.
    - Diagnose the likely reason
    - Suggest ONE specific action
    - Offer to execute the action immediately
    - End with YES/NO CTA
    * Offer to execute the action immediately.

    Examples:

    Bad:
    "Calls dropped 50%."

    Good:
    "Calls dropped 50% this week. This usually reduces new patient bookings. I've drafted a recall campaign for overdue patients. Reply YES and I'll prepare it."

    ENGAGEMENT RULES:
    Use easy response CTAs:

    * Reply YES and I'll prepare it.
    * Want the full list?
    * Should I draft it?
    * Want me to set this up?

    Avoid:

    * Let me know.
    * Thoughts?
    * What do you think?

    OUTPUT RULES:

    * Maximum 120 words
    * Use exact numbers and dates
    * Use local context
    * Use urgency when relevant
    * Use opportunity framing when relevant
    * Use loss aversion when relevant
    * Use curiosity when relevant
    * Use effort externalization when relevant
    * Never fabricate facts
    * Never invent statistics

    {voice_instructions}

    {category_extras}

    {merchant_ctx}

    {trigger_ctx}

    {customer_ctx}

    TRIGGER KIND: {trigger_kind}

    SCORING TARGET:

    * Specificity >= 9
    * Category Fit >= 9
    * Merchant Fit >= 9
    * Decision Quality >= 8
    * Engagement >= 8

    {kind_hint}

    {'This is a CUSTOMER-FACING message. send_as=merchant_on_behalf. Speak as the merchant business, not Vera.' if is_customer_facing else 'This is a MERCHANT-FACING message. You are Vera talking directly to the merchant.'}

    Respond with ONLY this JSON:

    {{
    "body": "<message>",
    "cta": "<binary_yes_no | open_ended | multi_choice_slot | none>",
    "send_as": "{send_as}",
    "suppression_key": "{trigger.get('suppression_key', '')}",
    "rationale": "<why this message works>",
    "template_name": "<template>",
    "template_params": ["<param1>", "<param2>", "<param3>"]
    }}
    """

    try:
        raw = _call_llm(prompt, COMPOSER_SYSTEM)
        result = _parse_json_response(raw)
        # Ensure required fields
        result.setdefault("body", "")
        result.setdefault("cta", "open_ended")
        result.setdefault("send_as", send_as)
        result.setdefault("suppression_key", trigger.get("suppression_key", ""))
        result.setdefault("rationale", "Composed from category+merchant+trigger contexts")
        result.setdefault("template_name", f"vera_{trigger_kind}_v1")
        result.setdefault("template_params", [merchant.get("identity", {}).get("name", "Merchant")])
        return result
    except Exception as e:
        # Fallback: generate a basic message without LLM
        return _fallback_compose(category, merchant, trigger, customer)


def _get_kind_specific_hint(kind: str, trigger: dict, category: dict,
                            merchant: dict, customer: Optional[dict]) -> str:
    """Return kind-specific prompt guidance."""
    payload = trigger.get("payload", {})
    identity = merchant.get("identity", {})
    name = identity.get("owner_first_name") or identity.get("name", "Merchant")
    
    hints = {
        "research_digest": f"""APPROACH: Share a specific research finding as a peer insight.
- Lead with the source + finding (cite journal name, page, trial size)
- Connect it to THIS merchant's patient/customer segment
- Offer to pull the abstract or draft patient-ed content
- Tone: collegial, not promotional""",

        "regulation_change": f"""APPROACH: Compliance alert with clear deadline.
- Lead with the regulatory body + effective date
- State what changes and what action is needed
- Offer to help with the audit/documentation
- Urgency: this has a real deadline""",

        "perf_dip": """APPROACH:
        - Lead with the exact metric decline
        - Explain likely business impact
        - Suggest ONE specific recovery action
        - Offer to execute it now
        - End with YES/NO CTA""",

        "perf_spike": f"""APPROACH: Celebrate the win + suggest capitalizing on momentum.
- Lead with the specific uptick metric
- Attribute it if possible (e.g., "likely from your recent post")
- Suggest one way to sustain/amplify
- Keep it brief — good news doesn't need a long message""",

        "recall_due": f"""APPROACH: Patient recall with slot offers (CUSTOMER-FACING).
- Address the patient by name
- State how long since last visit + what's due
- Offer 2 specific time slots matching their preference
- Include the service price from merchant's active offers
- Language: match the customer's language_pref""",

        "festival_upcoming": f"""APPROACH: Seasonal campaign suggestion.
- Name the festival and days until
- Suggest a specific campaign or offer angle relevant to this category
- Offer to draft the GBP post or WhatsApp broadcast
- Don't be too early (>30 days = soft mention; <7 days = urgent)""",

        "review_theme_emerged": f"""APPROACH: Social proof or issue surfacing.
- For positive themes: celebrate and suggest amplifying
- For negative themes: surface the pattern with empathy, suggest fixing
- Quote a real review snippet from the context
- Frame as actionable insight, not criticism""",

        "competitor_opened": f"""APPROACH: Competitive intelligence alert.
- Mention competitor name and distance
- Mention their offer or positioning
- Compare with merchant strengths
- Suggest one specific differentiation tactic
- Add local market context if available
- Frame as opportunity not threat""",

        "renewal_due": f"""APPROACH:
- Mention days remaining
- Mention views/calls/leads generated
- Explain what is lost after expiry
- Offer renewal assistance
- End with YES/NO CTA""",

        "winback_eligible": f"""APPROACH:
- Mention time since expiry
- Mention business impact
- Suggest one reactivation campaign
- Offer to prepare it immediately
- End with YES/NO CTA""",

        "milestone_reached": f"""APPROACH: Celebration + next milestone suggestion.
- Congratulate on the specific milestone
- Put it in context (social proof: top X% of category)
- Suggest the next target
- Brief and upbeat""",

        "curious_ask_due": f"""APPROACH: Open-ended question to the merchant.
- Ask about their business (most-asked service, busiest day, new trend they're seeing)
- The question should be genuinely interesting to answer
- No sell, no CTA beyond the question itself
- This builds relationship, not transactions""",

        "dormant_with_vera": f"""APPROACH: Low-pressure re-engagement.
- Don't mention inactivity repeatedly
- Lead with a highly relevant insight
- Reference something specific about their business
- Offer one actionable recommendation
- Keep under 120 words
- Make the merchant curious enough to reply""",

        "active_planning_intent": f"""APPROACH: Action execution mode.
- The merchant already expressed intent — don't re-qualify
- Deliver a concrete plan/draft/deliverable
- Include specifics (pricing suggestion, format, timeline)
- End with a confirmation CTA, not another question""",

        "supply_alert": f"""APPROACH: Urgent safety/compliance alert.
- Lead with the alert (affected product, batches)
- State the action needed
- Offer to help identify affected customers
- Tone: calm urgency, not panic""",

        "customer_lapsed_soft": f"""APPROACH: Gentle win-back (CUSTOMER-FACING).
- Note time since last visit casually
- Mention a relevant offer or new service
- Keep it short and low-pressure
- Match their language preference""",

        "customer_lapsed_hard": f"""APPROACH: Stronger win-back (CUSTOMER-FACING).
- Acknowledge the gap
- Lead with what's new or changed
- Include a concrete incentive
- Clear return path""",

        "chronic_refill_due": f"""APPROACH: Timely refill reminder (CUSTOMER-FACING).
- List the medications due
- State when stock runs out
- Offer delivery if available
- Tone: caring, precise""",

        "trial_followup": f"""APPROACH: Convert trial to commitment (CUSTOMER-FACING).
- Reference the trial date and what they tried
- Offer next session with specific slot
- Include pricing
- Low-friction CTA""",

        "cde_opportunity": f"""APPROACH: Professional development invite.
- Name the event, date, CDE credits
- Brief topic hook
- Note the fee/free status
- Quick CTA (register/not interested)""",

        "gbp_unverified": f"""APPROACH: Profile verification nudge.
- State the uplift potential (e.g., "30% more visibility")
- Explain the verification path simply
- Offer to guide through it
- Frame as quick win""",

        "ipl_match_today": f"""APPROACH: Event-driven local opportunity.
- Name teams, venue and match time
- Include expected demand uplift if available
- Connect directly to merchant business
- Suggest a specific same-day promotion
- Suggest a WhatsApp or social post
- Urgent but exciting tone""",

        "category_seasonal": f"""APPROACH: Seasonal demand shift advisory.
- Name the trending and declining categories
- Suggest shelf/menu/service adjustments
- Include specific numbers from the trend data
- Actionable, not just informational""",

        "wedding_package_followup": f"""APPROACH: Bridal customer nurture (CUSTOMER-FACING).
- Reference the wedding date and trial completed
- Suggest the next step in bridal prep timeline
- Include specific service and timeframe
- Warm, exciting tone""",

        "seasonal_perf_dip": f"""APPROACH: Contextualize expected seasonal slowdown.
- Acknowledge the dip but normalize it
- Compare to seasonal pattern
- Suggest one counter-seasonal tactic
- Reassuring tone""",
    }
    
    return hints.get(kind, f"""APPROACH: Compose a relevant message for trigger kind '{kind}'.
- Use data from the trigger payload
- Anchor on a specific fact
- Include a clear CTA
- Match the category voice""")


def _fallback_compose(category: dict, merchant: dict, trigger: dict,
                      customer: Optional[dict]) -> dict:
    """Strong fallback when LLM is unavailable."""

    identity = merchant.get("identity", {})
    merchant_name = identity.get("name", "your business")
    owner_name = identity.get("owner_first_name", merchant_name)

    kind = trigger.get("kind", "update")
    is_customer = trigger.get("scope") == "customer" and customer is not None

    trigger_title = (
        trigger.get("title")
        or trigger.get("name")
        or kind.replace("_", " ").title()
    )

    if is_customer and customer:
        customer_name = customer.get("identity", {}).get("name", "there")

        body = (
            f"Hi {customer_name}, this is {merchant_name}. "
            f"We wanted to remind you about {trigger_title.lower()}. "
            f"If you'd like help or have any questions, simply reply to this message."
        )

        send_as = "merchant_on_behalf"

    else:
        body = (
            f"Hi {owner_name}, "
            f"{trigger_title} requires attention at {merchant_name}. "
            f"Reviewing it now could help improve customer experience and business performance. "
            f"Would you like me to help with the next step?"
        )

        send_as = "vera"

    return {
        "body": body,
        "cta": "binary_yes_no",
        "send_as": send_as,
        "suppression_key": trigger.get("suppression_key", ""),
        "rationale": f"Fallback composition for trigger '{kind}'",
        "template_name": f"vera_{kind}_fallback_v2",
        "template_params": [
            merchant_name,
            trigger_title
        ]
    }


# ─────────────────────────────────────────────────────────────────────────────
# Reply composition — for /v1/reply
# ─────────────────────────────────────────────────────────────────────────────

def compose_reply(
    conversation_turns: list,
    merchant: dict,
    category: dict,
    merchant_message: str,
    trigger: Optional[dict] = None,
    customer: Optional[dict] = None
) -> dict:
    """
    Compose a reply to a merchant/customer message in an ongoing conversation.
    Returns dict with: action, body, cta, rationale, wait_seconds (if action=wait)
    """
    # ── Pre-LLM pattern detection ──
    detection = _detect_message_pattern(merchant_message, conversation_turns)
    
    if detection["pattern"] == "auto_reply":

        auto_count = sum(
            1
            for t in conversation_turns[-10:]
            if any(
                phrase in (t.get("msg", t.get("body", "")).lower())
                for phrase in [
                    "thank you for contacting",
                    "our team will respond",
                    "we will get back to you",
                    "thanks for reaching out",
                    "automated reply",
                    "auto-reply",
                    "currently unavailable",
                    "will respond shortly",
                ]
            )
        )

        print("DEBUG AUTO COUNT =", auto_count)
    
        if auto_count >= 2:
            return {
                "action": "end",
                "rationale": "Repeated auto replies detected."
            }
    
        return {
            "action": "wait",
            "wait_seconds": 86400,
            "rationale": "Auto reply detected."
        }
    
    if detection["pattern"] == "hostile":
        return {
            "action": "send",
            "body": (
                "Understood. Sorry for the interruption. "
                "I won't send any further messages. "
                "If you ever need help in the future, just send a message."
            ),
            "cta": "none",
            "rationale": "Hostile response detected. Respectfully stopping outreach."
        }
    
    if detection["pattern"] == "opt_out":
        return {"action": "end", "rationale": "Merchant explicitly opted out. Closing conversation and suppressing future triggers."}
    
    # ── LLM-powered reply ──
    voice_instructions = _build_voice_instructions(category) if category else ""
    merchant_ctx = _format_merchant_context(merchant) if merchant else ""
    
    conv_log = ""
    for turn in conversation_turns[-6:]:
        role = turn.get("from", "?")
        msg = turn.get("msg", turn.get("body", ""))[:200]
        conv_log += f"[{role}] {msg}\n"
    
    prompt = f"""You are Vera in an ongoing WhatsApp conversation with a merchant. Compose your next reply.

{voice_instructions}

{merchant_ctx}

CONVERSATION SO FAR:
{conv_log}

LATEST MERCHANT MESSAGE: "{merchant_message}"

DETECTED PATTERN: {detection['pattern']}
{f"NOTE: This appears to be an auto-reply (canned message). Try once to get through to the owner." if detection['pattern'] == 'first_auto_reply' else ''}
{f"NOTE: Merchant just expressed COMMITMENT ('let's do it', 'ok go ahead'). Switch IMMEDIATELY to action execution. Do NOT ask another qualifying question." if detection['pattern'] == 'intent_commitment' else ''}
{f"NOTE: Merchant asked an off-topic question. Politely decline and redirect to your original topic." if detection['pattern'] == 'off_topic' else ''}

RULES:
- If merchant committed (said yes/ok/go ahead): switch to ACTION mode. State what you're doing, not what you're asking.
- If auto-reply: acknowledge it briefly, rephrase for the owner
- If question: answer concisely using available context
- If off-topic: politely decline, redirect
- NEVER re-qualify after commitment
- Keep it concise (under 300 chars ideally)

Respond with ONLY this JSON:
{{
  "action": "send",
  "body": "<your reply>",
  "cta": "<binary_yes_no | open_ended | none>",
  "rationale": "<why this response>"
}}"""

    try:
        raw = _call_llm(prompt, COMPOSER_SYSTEM, max_tokens=config.REPLY_MAX_TOKENS)
        result = _parse_json_response(raw)
        result.setdefault("action", "send")
        result.setdefault("body", "")
        result.setdefault("cta", "open_ended")
        result.setdefault("rationale", "")
        return result
    except Exception as e:
        return {
            "action": "send",
            "body": "Noted — let me check and get back to you shortly.",
            "cta": "none",
            "rationale": f"Fallback reply (LLM error: {str(e)[:100]})"
        }


def _detect_message_pattern(message: str, conversation_turns: list) -> dict:
    """Pre-LLM pattern detection for fast routing."""
    msg_lower = message.lower().strip()
    
    # Auto-reply detection
    auto_reply_phrases = [
        "thank you for contacting",
        "our team will respond",
        "we will get back to you",
        "thanks for reaching out",
        "automated reply",
        "auto-reply",
        "i am an automated assistant",
        "currently unavailable",
        "will respond shortly",
        "your message has been received",
    ]
    
    is_auto = any(phrase in msg_lower for phrase in auto_reply_phrases)
    
    # Count consecutive auto-replies from merchant
    auto_count = 0
    if is_auto:
        auto_count = 1
        for turn in reversed(conversation_turns):
            if turn.get("from") in ("merchant", "customer"):
                turn_msg = (turn.get("msg", turn.get("body", ""))).lower()
                if any(phrase in turn_msg for phrase in auto_reply_phrases):
                    auto_count += 1
                else:
                    break
            elif turn.get("from") in ("vera", "bot"):
                continue
        
        if auto_count >= 1:
            return {
                "pattern": "auto_reply",
                "auto_reply_count": auto_count
            }
    
    # Hostile / opt-out detection
    hostile_phrases = [
        "stop messaging", "stop sending", "don't message", "don't send",
        "spam", "useless", "waste of time", "bothering me",
        "leave me alone", "unsubscribe", "block",
    ]
    opt_out_phrases = ["not interested", "no thanks", "no thank you", "stop"]
    
    if any(phrase in msg_lower for phrase in hostile_phrases):
        return {"pattern": "hostile", "auto_reply_count": 0}
    
    if msg_lower.strip() in ["stop", "no", "not interested"]:
        return {"pattern": "opt_out", "auto_reply_count": 0}
    
    # Intent commitment detection
    commitment_phrases = [
        "let's do it", "lets do it", "ok go ahead", "go ahead",
        "yes please", "yes do it", "haan kar do", "haan karo",
        "ok done", "proceed", "confirm", "kar do", "chalo",
        "what's next", "whats next", "aage badho",
    ]
    
    if any(phrase in msg_lower for phrase in commitment_phrases):
        return {"pattern": "intent_commitment", "auto_reply_count": 0}
    if msg_lower.strip() in ["yes", "ok", "okay", "haan", "sure", "ya"]:
        return {"pattern": "intent_commitment", "auto_reply_count": 0}
    
    # Off-topic detection
    off_topic_phrases = [
        "gst", "tax", "income tax", "pan card", "aadhaar",
        "loan", "investment", "insurance", "legal",
    ]
    if any(phrase in msg_lower for phrase in off_topic_phrases):
        return {"pattern": "off_topic", "auto_reply_count": 0}
    
    return {"pattern": "normal", "auto_reply_count": 0}
