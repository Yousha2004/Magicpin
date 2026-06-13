import uuid
from typing import Dict, List, Optional, Any

# In-memory stores
contexts: Dict[tuple, dict] = {}           # (scope, context_id) -> context payload
conversations: Dict[str, List[dict]] = {}  # conversation_id -> list of turns
suppressed: set = set()                    # set of suppression_keys
ended_conversations: set = set()           # set of ended conversation_ids


def store_context(scope: str, context_id: str, version: int, payload: dict) -> bool:
    """Store context if version >= current version. Return True if stored."""
    key = (scope, context_id)
    if key in contexts:
        current_version = contexts[key].get("version", 0)
        if version <= current_version:
            return False  # Stale or duplicate version
    
    contexts[key] = {
        "version": version,
        "payload": payload
    }
    return True


def get_context(scope: str, context_id: str) -> Optional[dict]:
    """Retrieve context payload if exists."""
    ctx = contexts.get((scope, context_id))
    return ctx["payload"] if ctx else None


def clear_state() -> None:
    """Reset all in-memory state stores."""
    contexts.clear()
    conversations.clear()
    suppressed.clear()
    ended_conversations.clear()


def mark_suppressed(key: str):
    """Add key to suppression set."""
    if key:
        suppressed.add(key)


def is_suppressed(key: str) -> bool:
    """Check if key is suppressed."""
    return bool(key and key in suppressed)


def append_conversation_turn(conv_id: str, role: str, text: str, timestamp: str):
    """Append a turn to the conversation history."""
    if conv_id not in conversations:
        conversations[conv_id] = []
    
    conversations[conv_id].append({
        "from": role,
        "msg": text,
        "ts": timestamp
    })


def get_conversation_history(conv_id: str) -> List[dict]:
    """Get the full history for a conversation."""
    return conversations.get(conv_id, [])


def end_conversation(conv_id: str):
    """Mark conversation as ended."""
    ended_conversations.add(conv_id)


def is_conversation_ended(conv_id: str) -> bool:
    """Check if conversation is ended."""
    return conv_id in ended_conversations


def generate_conversation_id(merchant_id: str, customer_id: Optional[str], trigger_id: str) -> str:
    """Generate a unique conversation ID."""
    if customer_id:
        base = f"conv_{merchant_id}_{customer_id}_{trigger_id}"
    else:
        base = f"conv_{merchant_id}_{trigger_id}"
    
    # Hash or shorten to keep it clean, but UUID is safest for uniqueness
    short_uuid = str(uuid.uuid4())[:8]
    return f"{base}_{short_uuid}"
