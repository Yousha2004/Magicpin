from pathlib import Path
p = Path('judge_simulator.py')
text = p.read_text(encoding='utf-8')
old = '''if attempt == max_retries - 1:
                        LLM_METRICS['retries'] += 1
                        print(f"\\n  [WARN] Rate limit hit. Max retries reached ({max_retries}).")
                        raise e
                    LLM_METRICS['retries'] += 1
                    continue
                    print(f"\\n  [WARN] Rate limit hit. Retrying in {delay}s... (attempt {attempt + 1})")
                    time.sleep(delay)
                    continue
                raise e


'''
new = '''if attempt == max_retries - 1:
                        LLM_METRICS['retries'] += 1
                        print(f"\\n  [WARN] Rate limit hit. Max retries reached ({max_retries}).")
                        raise e
                    LLM_METRICS['retries'] += 1
                    continue
                raise e


'''
if old not in text:
    raise SystemExit('Old block not found')
p.write_text(text.replace(old, new), encoding='utf-8')
print('patched')
