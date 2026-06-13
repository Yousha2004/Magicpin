from pathlib import Path
p = Path('judge_simulator.py')
text = p.read_text()
old1 = 'delay = base_delay * (2 ** attempt)'
new1 = 'delay = min(base_delay * (2 ** attempt), 64)'
old2 = 'print(f"\\\\n  [WARN] Rate limit hit. Retrying in {delay}s...")'
new2 = 'print(f"\\\\n  [WARN] Rate limit hit. Retrying in {delay}s... (attempt {attempt + 1})")'
text = text.replace(old1, new1)
text = text.replace(old2, new2)
p.write_text(text)
print('patched', old1 in text, old2 in text)
