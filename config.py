"""
Vera Bot — Configuration
========================
All settings read from environment variables with sensible defaults.

Set these before running:
    export LLM_PROVIDER=gemini          # gemini | openai | anthropic | deepseek | groq | ollama | openrouter
    export LLM_API_KEY=your-key-here
    export LLM_MODEL=                   # optional, defaults per provider
    export BOT_PORT=8080
"""

import os
from pathlib import Path

# Load .env manually
env_file = Path(__file__).parent / ".env"
if env_file.exists():
    with open(env_file) as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ[k] = v
# ── LLM Provider ──────────────────────────────────────────────────────────────
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini")
LLM_API_KEY = (
    os.getenv("LLM_API_KEY") or
    os.getenv("GEMINI_API_KEY") or
    os.getenv("OPENAI_API_KEY") or
    os.getenv("ANTHROPIC_API_KEY") or
    os.getenv("DEEPSEEK_API_KEY") or
    os.getenv("GROQ_API_KEY") or
    os.getenv("OLLAMA_API_KEY") or
    os.getenv("OPENROUTER_API_KEY") or
    ""
)
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-2.0-flash")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

# Default models per provider
DEFAULT_MODELS = {
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-sonnet-20241022",
    "deepseek": "deepseek-chat",
    "groq": "llama-3.1-70b-versatile",
    "ollama": "llama3",
    "openrouter": "anthropic/claude-3-haiku",
}


def get_model() -> str:
    return LLM_MODEL or DEFAULT_MODELS.get(LLM_PROVIDER, "gemini-2.0-flash")


# ── Bot Server ────────────────────────────────────────────────────────────────
BOT_PORT = int(os.getenv("BOT_PORT", "8080"))
TEAM_NAME = os.getenv("TEAM_NAME", "Vera Reborn")
TEAM_MEMBERS = os.getenv("TEAM_MEMBERS", "AI Builder").split(",")
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "builder@example.com")

# ── Composer Settings ─────────────────────────────────────────────────────────
COMPOSER_TEMPERATURE = 0.15  # Low for consistency, slight creativity
COMPOSER_MAX_TOKENS = 1200
REPLY_MAX_TOKENS = 800
COMPOSER_LLM_CACHE_ENABLED = os.getenv("COMPOSER_LLM_CACHE_ENABLED", "1") in ("1", "true", "True")
COMPOSER_LLM_CACHE_SIZE = int(os.getenv("COMPOSER_LLM_CACHE_SIZE", "256"))
COMPOSER_LLM_MIN_DELAY = int(os.getenv("COMPOSER_LLM_MIN_DELAY", "1"))
COMPOSER_LLM_BACKOFF_BASE = int(os.getenv("COMPOSER_LLM_BACKOFF_BASE", "2"))
COMPOSER_LLM_MAX_RETRY_DELAY = int(os.getenv("COMPOSER_LLM_MAX_RETRY_DELAY", "16"))

# ── Dataset Paths ─────────────────────────────────────────────────────────────
DATASET_DIR = os.getenv("DATASET_DIR", os.path.join(os.path.dirname(__file__), "dataset"))
EXPANDED_DIR = os.path.join(DATASET_DIR, "expanded")
