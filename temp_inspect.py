from pathlib import Path
text = Path('judge_simulator.py').read_text(encoding='utf-8')
start = text.index("if attempt == max_retries - 1:")
end = text.index("class DeepSeekProvider", start)
print(repr(text[start:end]))
