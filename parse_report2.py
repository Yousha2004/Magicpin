from pathlib import Path
import re
text = Path('evaluation_report.txt').read_bytes().decode('utf-8', errors='ignore')
for marker in ['\n--- JSON SUMMARY ---\n', '\nJSON SUMMARY\n', 'messages_scored', 'final_score', 'llm_metrics']:
    print(marker, text.find(marker))

match = re.search(r'\{[\s\S]*"llm_metrics"[\s\S]*\}\s*$', text)
print('regex match', bool(match))
if match:
    start = match.start()
    print('start', start)
    print(text[start:start+2000])
    print('--- END ---')
    try:
        obj = json.loads(text[start:])
        print('parsed', obj['final_score'])
    except Exception as e:
        print('parse error', e)
