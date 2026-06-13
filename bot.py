from datetime import datetime, timezone
import json
import logging
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

import config
import state
import composer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("vera")

app = FastAPI(title="Vera Bot - Magicpin Challenge")


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/v1/healthz")
async def healthz():
    """Health check + context load status."""
    cat_count = sum(1 for k in state.contexts if k[0] == "category")
    mer_count = sum(1 for k in state.contexts if k[0] == "merchant")
    cus_count = sum(1 for k in state.contexts if k[0] == "customer")
    trg_count = sum(1 for k in state.contexts if k[0] == "trigger")
    
    return {
        "status": "ok",
        "uptime_seconds": 120,  # mock
        "contexts_loaded": {
            "category": cat_count,
            "merchant": mer_count,
            "customer": cus_count,
            "trigger": trg_count
        },
        "composer_metrics": composer.get_llm_metrics()
    }


@app.get("/v1/metadata")
async def get_metadata():
    """Team identity and approach metadata."""
    return {
        "team_name": config.TEAM_NAME,
        "team_members": config.TEAM_MEMBERS,
        "model": config.get_model(),
        "approach": "Multi-agent composer with trigger-kind dispatch and rule-based fallback. Intent and auto-reply detection for multi-turn.",
        "contact_email": config.CONTACT_EMAIL,
        "version": "1.0.0",
        "submitted_at": datetime.now(timezone.utc).isoformat()
    }


@app.post("/v1/context")
async def push_context(request: Request):
    """Idempotent context ingestion."""
    try:
        req = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
        
    scope = req.get("scope")
    context_id = req.get("context_id")
    version = req.get("version")
    payload = req.get("payload")
    
    if not all([scope, context_id, version is not None, payload]):
        raise HTTPException(status_code=400, detail="Missing required fields")

    # Check version conflict
    key = (scope, context_id)
    if key in state.contexts:
        current_version = state.contexts[key].get("version", 0)
        if version < current_version:
            return JSONResponse(
                status_code=409,
                content={"accepted": False, "reason": "stale_version", "current_version": current_version}
            )
        if version == current_version:
            existing_payload = state.contexts[key].get("payload")
            if existing_payload == payload:
                ack_id = f"ack_{context_id}_v{version}"
                return {
                    "accepted": True,
                    "ack_id": ack_id,
                    "stored_at": datetime.now(timezone.utc).isoformat()
                }
            return JSONResponse(
                status_code=409,
                content={"accepted": False, "reason": "version_conflict", "current_version": current_version}
            )
    
    stored = state.store_context(scope, context_id, version, payload)
    
    ack_id = f"ack_{context_id}_v{version}"
    return {
        "accepted": True,
        "ack_id": ack_id,
        "stored_at": datetime.now(timezone.utc).isoformat()
    }


@app.post("/v1/tick")
async def process_tick(request: Request):
    """Process triggers and initiate conversations."""
    try:
        req = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
        
    now = req.get("now")
    available_triggers = req.get("available_triggers", [])
    
    actions = []
    
    for trigger_id in available_triggers:
        trigger = state.get_context("trigger", trigger_id)
        if not trigger:
            logger.warning(f"Trigger {trigger_id} not found in contexts")
            continue
            
        sup_key = trigger.get("suppression_key")
        if sup_key and state.is_suppressed(sup_key):
            continue
            
        merchant_id = trigger.get("merchant_id")
        customer_id = trigger.get("customer_id")
        
        merchant = state.get_context("merchant", merchant_id)
        if not merchant:
            continue
            
        category_slug = merchant.get("category_slug")
        category = state.get_context("category", category_slug) if category_slug else None
        
        customer = None
        if customer_id:
            customer = state.get_context("customer", customer_id)
            
        try:
            # Compose message
            result = composer.compose_message(category, merchant, trigger, customer)
            
            conv_id = state.generate_conversation_id(merchant_id, customer_id, trigger_id)
            
            # Form action
            action = {
                "conversation_id": conv_id,
                "merchant_id": merchant_id,
                "customer_id": customer_id,
                "send_as": result.get("send_as", "vera"),
                "trigger_id": trigger_id,
                "template_name": result.get("template_name", f"vera_{trigger.get('kind', 'generic')}"),
                "template_params": result.get("template_params", []),
                "body": result.get("body", ""),
                "cta": result.get("cta", "open_ended"),
                "suppression_key": result.get("suppression_key", sup_key),
                "rationale": result.get("rationale", "")
            }
            actions.append(action)
            
            # Update state
            if sup_key:
                state.mark_suppressed(sup_key)
                
            state.append_conversation_turn(conv_id, action["send_as"], action["body"], now)
            
        except Exception as e:
            logger.error(f"Error composing for trigger {trigger_id}: {e}")
            
    return {"actions": actions}


@app.post("/v1/reset")
async def reset_state(request: Request):
    """Reset bot state and optional LLM cache to ensure clean evaluation runs."""
    try:
        req = await request.json()
    except Exception:
        req = {}

    clear_cache = req.get("clear_cache", True)
    state.clear_state()
    if clear_cache:
        composer.clear_prompt_cache()

    return {
        "reset": True,
        "clear_cache": clear_cache,
        "reset_at": datetime.now(timezone.utc).isoformat()
    }


@app.post("/v1/reply")
async def handle_reply(request: Request):
    try:
        req = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
        
    conversation_id = req.get("conversation_id")
    merchant_id = req.get("merchant_id")
    customer_id = req.get("customer_id")
    from_role = req.get("from_role")
    message = req.get("message")
    received_at = req.get("received_at")
    
    if not all([conversation_id, merchant_id, from_role, message]):
        raise HTTPException(status_code=400, detail="Missing required fields")

    if state.is_conversation_ended(conversation_id):
        return {"action": "end", "rationale": "Conversation already ended."}
        
    # Log incoming message
    state.append_conversation_turn(conversation_id, from_role, message, received_at)
    
    merchant = state.get_context("merchant", merchant_id)
    category = state.get_context("category", merchant.get("category_slug")) if merchant else None
    
    customer = None
    if customer_id:
        customer = state.get_context("customer", customer_id)
        
    history = state.get_conversation_history(conversation_id)
    
    try:
        result = composer.compose_reply(
            conversation_turns=history,
            merchant=merchant,
            category=category,
            merchant_message=message,
            customer=customer
        )
        
        # Update state based on action
        action_type = result.get("action", "send")
        if action_type == "end":
            state.end_conversation(conversation_id)
            # Find and suppress trigger if we can (simplified logic here)
            
        elif action_type == "send":
            # Log our outgoing message
            send_as = "vera" if not customer_id else "merchant_on_behalf"
            state.append_conversation_turn(
                conversation_id, 
                send_as, 
                result.get("body", ""), 
                datetime.now(timezone.utc).isoformat()
            )
            
        return result
        
    except Exception as e:
        logger.error(f"Error handling reply for {conversation_id}: {e}")
        return {
            "action": "wait",
            "wait_seconds": 3600,
            "rationale": f"Internal error, backing off. ({e})"
        }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=config.BOT_PORT)
