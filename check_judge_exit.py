import time
import subprocess
for i in range(60):
    p = subprocess.run(['tasklist', '/FI', 'PID eq 15060'], capture_output=True, text=True)
    out = p.stdout
    if 'python.exe' not in out:
        print('gone', i)
        break
    print('alive', i)
    time.sleep(5)
else:
    print('still alive after timeout')
