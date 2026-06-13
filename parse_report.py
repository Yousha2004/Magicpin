from pathlib import Path
import re
import json

path = Path('evaluation_report.txt')
text = path.read_bytes().decode('utf-8', errors='ignore')
print('len', len(text))
print('contains messages_scored', '"messages_scored"' in text)
idx = text.rfind('{\n  "messages_scored"')
print('idx', idx)
if idx != -1:
    try:
        candidate = text[idx:]
        data = json.loads(candidate)
        print('parsed final_score', data['final_score'])
    except Exception as e:
        print('parse failed', e)
        # try broader search for final_score
        m = re.search(r'\{[\s\S]*\"final_score\"[\s\S]*\n\}', text)
        print('regex', bool(m))
        if m:
            print(m.group()[:200])
            try:
                data = json.loads(m.group())
                print('parsed2', data.get('final_score'))
            except Exception as e2:
                print('parse2 failed', e2)
        else:
            print('no regex match')
else:
    m = re.search(r'\{[\s\S]*\"final_score\"[\s\S]*\n\}', text)
    print('regex fallback', bool(m))
    if m:
        print(m.group()[:200])
        try:
            data = json.loads(m.group())
            print('parsed2', data.get('final_score'))
        except Exception as e2:
            print('parse2 failed', e2)
