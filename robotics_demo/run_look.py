"""Run the stationary look demo on the existing Mac mini, then fetch artifacts.

    python3 run_look.py

Uses SSH/scp only. Never reads .env or calls a model API. No packages are installed.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shlex
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", default="macmini")
    p.add_argument("--init", type=int, default=0)
    args = p.parse_args()
    if not 0 <= args.init < 50:
        p.error("--init must be between 0 and 49")
    root = Path(__file__).resolve().parent
    tag = datetime.now().strftime("%Y%m%d-%H%M%S")
    remote = "/Users/jeff/project/Qwen_hackathon/look_demo"
    remote_output = f"{remote}/runs/{tag}"
    local = root/"look_runs"/tag
    sources = [root/name for name in ("robot.py", "look_perception.py", "test_look_geometry.py")]
    ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", args.host]
    # Isolated directory: do not overwrite prototype/, remote robot.py, or ongoing runs.
    subprocess.run(ssh+[f"mkdir -p {shlex.quote(remote)}"], check=True)
    subprocess.run(["scp", "-q", *map(str,sources), f"{args.host}:{remote}/"], check=True)
    command = (
        f"cd {shlex.quote(remote)} && "
        "MUJOCO_GL=cgl HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false MPLBACKEND=Agg "
        "LIBERO_CONFIG_PATH=/Users/jeff/project/GAES_Loop/eval/runs/rollout_pilot/libero_cfg "
        "/Users/jeff/project/GAES_Loop/eval/.venv-libero/bin/python -u robot.py "
        f"--init {args.init} --output {shlex.quote(remote_output)} </dev/null")
    process = subprocess.Popen(ssh+[command], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
    log = []
    for line in process.stdout:
        log.append(line)
        print(line, end="", flush=True)
    returncode = process.wait()
    local.parent.mkdir(exist_ok=True)
    # Fetch partial artifacts too if detection fails; do not substitute an old successful result.
    subprocess.run(["scp", "-qr", f"{args.host}:{remote_output}", str(local)], check=True)
    metadata = dict(host=args.host, remote_output=remote_output, local_output=str(local),
                    command=command, returncode=returncode)
    (local/"reproduce.json").write_text(json.dumps(metadata,indent=2))
    (local/"run.log").write_text("".join(log))
    print(f"Artifacts: {local}", flush=True)
    raise SystemExit(returncode)


if __name__ == "__main__":
    main()
