from pathlib import Path
path = Path('judge_simulator.py')
text = path.read_text(encoding='utf-8')
old = '''                    LLM_METRICS['retries'] += 1
                    continue
                    print(f"\\n  [WARN] Rate limit hit. Retrying in {delay}s... (attempt {attempt + 1})")
                    time.sleep(delay)
                    continue'''
new = '''                    LLM_METRICS['retries'] += 1
                    continue'''
if old not in text:
    print('Old pattern not found')
    raise SystemExit(1)
path.write_text(text.replace(old, new), encoding='utf-8')
print('patched')
