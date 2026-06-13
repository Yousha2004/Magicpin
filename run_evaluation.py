"""Safe evaluation runner

Usage: python run_evaluation.py

Behavior:
- Detect active provider/model from `config`.
- POST /v1/reset to clear state and cache.
- Run `judge_simulator.py --bot-url http://127.0.0.1:{port} --scenario full_evaluation`.
- Monitor output for HTTP 429 / "Rate limit" events; if they exceed a threshold, stop.
- If an alternate provider key is present (OPENAI/ANTHROPIC/etc), switch and retry once.
- Save full judge stdout to `evaluation_report.txt` and a summary JSON to `evaluation_summary.json`.
"""
import os
import sys
import time
import subprocess
import json
from pathlib import Path

import config
import urllib.request
import urllib.parse

ROOT = Path(__file__).parent
REPORT_TXT = ROOT / "evaluation_report.txt"
SUMMARY_JSON = ROOT / "evaluation_summary.json"

BOT_URL = os.getenv("BOT_URL", f"http://127.0.0.1:{config.BOT_PORT}")
JUDGE_CMD = [sys.executable, "judge_simulator.py", "--bot-url", BOT_URL, "--scenario", "full_evaluation"]

ALT_PROVIDERS = [
    ("openai", "OPENAI_API_KEY"),
    ("anthropic", "ANTHROPIC_API_KEY"),
]

MAX_429 = int(os.getenv("EVAL_MAX_429", "6"))


def reset_bot(clear_cache=True):
    url = BOT_URL.rstrip("/") + "/v1/reset"
    data = {"clear_cache": clear_cache}
    req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode()
            print("Reset response:", body)
            return True
    except Exception as e:
        print("Failed to reset bot:", e)
        return False


def has_env_key(varname):
    # Check .env file too (config already loaded it), but prefer os.environ
    return bool(os.getenv(varname))


def run_judge_with_monitor(env=None):
    env = env or os.environ.copy()
    proc = subprocess.Popen(JUDGE_CMD, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True)
    lines = []
    count_429 = 0
    try:
        for line in proc.stdout:
            lines.append(line)
            sys.stdout.write(line)
            if "429" in line or "Rate limit" in line or "rate limit" in line:
                count_429 += 1
                print(f"[monitor] Detected rate-limit event #{count_429}")
            if count_429 > MAX_429:
                print(f"[monitor] Exceeded {MAX_429} rate-limit events, terminating judge.")
                proc.terminate()
                break
        proc.wait(timeout=5)
    except Exception as e:
        print("Monitor loop error:", e)
        try:
            proc.kill()
        except Exception:
            pass
    return proc.returncode, lines, count_429


def save_report(lines):
    REPORT_TXT.write_text("".join(lines))
    print("Saved full report to:", REPORT_TXT)


def summarize(lines):
    text = "".join(lines)
    summary = {
        "final_score": None,
        "failed_scenarios": [],
        "per_category_metrics": {},
        "top_deductions": [],
        "llm_metrics": {},
        "raw_text_excerpt": text[:2000]
    }
    try:
        import re
        m = re.search(r"JSON SUMMARY\s*(\{[\s\S]*?\})", text)
        if m:
            obj = json.loads(m.group(1))
            summary.update(obj)
        else:
            m = re.search(r"\{\s*\"final_score\"[\s\S]*?\}", text)
            if m:
                obj = json.loads(m.group(0))
                summary.update(obj)
    except Exception:
        pass
    SUMMARY_JSON.write_text(json.dumps(summary, indent=2))
    print("Saved summary to:", SUMMARY_JSON)
    return summary


def main():
    print("Active provider/model:", config.LLM_PROVIDER, config.get_model())

    # Reset bot
    ok = reset_bot(clear_cache=True)
    if not ok:
        print("Warning: bot reset failed; aborting.")
        sys.exit(1)

    # First run with current env
    print("Running judge with provider:", os.getenv("LLM_PROVIDER", config.LLM_PROVIDER))
    rc, lines, c429 = run_judge_with_monitor()
    save_report(lines)
    summary = summarize(lines)

    if c429 > MAX_429:
        # try alternate providers if keys present
        for provider, keyvar in ALT_PROVIDERS:
            if has_env_key(keyvar):
                print(f"Switching to provider {provider} using env {keyvar} and retrying once.")
                new_env = os.environ.copy()
                new_env["LLM_PROVIDER"] = provider
                # ensure LLM_API_KEY picks up the provider var
                new_env["LLM_API_KEY"] = os.getenv(keyvar)
                reset_bot(clear_cache=True)
                rc2, lines2, c429_2 = run_judge_with_monitor(env=new_env)
                lines = lines + ["\n--- retry with " + provider + " ---\n"] + lines2
                save_report(lines)
                summary = summarize(lines)
                break
        else:
            print("No alternate provider key found; evaluation aborted due to repeated 429s.")

    print("Evaluation finished. Summary saved to:", SUMMARY_JSON)


if __name__ == "__main__":
    main()
