import subprocess
import time
import re
import os
import signal

def run_evaluation():
    print("Starting bot.py...")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    
    # Start bot
    bot_process = subprocess.Popen(
        ["python", "bot.py"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env
    )
    
    time.sleep(4) # wait for startup
    
    print("Running judge_simulator.py (full_evaluation)...")
    try:
        # Run judge
        result = subprocess.run(
            ["python", "judge_simulator.py", "--scenario", "full_evaluation"],
            capture_output=True,
            text=True,
            timeout=1200, # Increased timeout for backoffs
            env=env
        )
        
        output = result.stdout + "\n" + result.stderr
        
        # Extract score
        # Example output: AVERAGE SCORE: 38/50 (76%)
        score_match = re.search(r"AVERAGE SCORE:\s+(\d+)/50", output)
        score = int(score_match.group(1)) if score_match else 0
        
        # Save output to file for debugging
        with open("last_eval.log", "w", encoding="utf-8") as f:
            f.write(output)
            
        print(f"Evaluation complete. Average Score: {score}/50")
        return score, output
        
    finally:
        print("Killing bot.py...")
        # Kill bot process
        bot_process.kill()
        bot_process.wait()

if __name__ == "__main__":
    run_evaluation()
