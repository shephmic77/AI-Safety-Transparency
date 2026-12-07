"""Run the whole pipeline end to end:  python run_all.py   (add --skip-download if data/raw is filled)."""
import subprocess
import sys

STEPS = ["download_data.py", "load_mit.py", "extract_passages.py", "entity_resolution.py",
         "label_passages.py", "integrate.py", "task_a_coverage.py", "task_b_search.py --demo",
         "evaluate_integration.py"]

if __name__ == "__main__":
    for step in STEPS:
        if "--skip-download" in sys.argv and step.startswith("download"):
            continue
        print(f"\n=== {step} ===", flush=True)
        subprocess.run([sys.executable, *step.split()], check=True)
