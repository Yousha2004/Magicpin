# Vera Bot — Magicpin AI Challenge Implementation

This is the implementation of the AI merchant assistant bot for the Magicpin challenge.

## Architecture

The bot is structured into three main components:

1. **FastAPI Server (`bot.py`)**: Exposes the 5 required endpoints (`/v1/healthz`, `/v1/metadata`, `/v1/context`, `/v1/tick`, `/v1/reply`).
2. **State Manager (`state.py`)**: Handles in-memory storage of the 4 context types, conversation histories, and suppression keys.
3. **LLM Composer Engine (`composer.py`)**: The brain of the bot. It uses prompt routing based on `trigger.kind` to generate highly contextual, specific, and voice-matched messages. It supports 7 different LLM providers via HTTP API.

## Features

- **Idempotent Context Ingestion**: Detects stale or duplicate context versions and returns 409 Conflict.
- **Trigger-Specific Prompts**: 25 different prompt strategies depending on the `trigger.kind` (e.g., `research_digest` has a different prompt than `perf_dip`).
- **Auto-Reply Detection**: The reply engine detects canned WhatsApp auto-replies, re-prompts the owner once, backs off on the second, and exits on the third.
- **Intent Detection**: Detects commitment phrases ("let's do it", "ok go ahead") and transitions from qualifying mode to action execution mode.
- **Hostile/Opt-Out Detection**: Gracefully handles frustration and stops messaging.
- **Code-Mixing**: Naturally mixes Hindi and English when the merchant's `language_pref` includes `hi`.

## Running Locally

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Set your LLM provider and API key:
   ```bash
   # In PowerShell
   $env:LLM_PROVIDER="openrouter"
   $env:LLM_API_KEY="your-openrouter-api-key"
   $env:LLM_MODEL="openai/gpt-4o-mini"
   ```

3. Start the bot:
   ```bash
   python bot.py
   ```
   The bot will run on `http://localhost:8080`.

4. Run the Judge Simulator:
   ```bash
   python judge_simulator.py --bot-url http://localhost:8080
   ```

## Generating the Submission File

1. Ensure you have run `generate_dataset.py` to expand the dataset.
2. Run the submission generator:
   ```bash
   python generate_submission.py
   ```
   This will output `submission.jsonl` using the LLM composer.
