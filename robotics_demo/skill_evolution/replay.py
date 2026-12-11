"""Replay an already selected task program from a verified snapshot. No API call."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from runtime import verify_snapshot


def main():
    p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--program',required=True)
    p.add_argument('--out',required=True);p.add_argument('--init',type=int,default=1);a=p.parse_args()
    snapshot=Path(a.snapshot).resolve();verify_snapshot(snapshot)
    config=json.loads((snapshot/'config.json').read_text())
    for package,version in config['versions'].items():
        if importlib.metadata.version(package)!=version:raise RuntimeError(f'Dependency version drift: {package}')
    for repo,key in [('IDEA-Research--grounding-dino-tiny','dino_revision'),('facebook--sam2.1-hiera-small','sam_revision')]:
        current=(Path.home()/f'.cache/huggingface/hub/models--{repo}/refs/main').read_text().strip()
        if current!=config[key]:raise RuntimeError(f'Model-cache revision drift: {repo}')
    env=dict(os.environ,PYTHONPATH=str(snapshot),PYTHONDONTWRITEBYTECODE='1',MUJOCO_GL='cgl',
        HF_HUB_OFFLINE='1',TOKENIZERS_PARALLELISM='false',
        LIBERO_CONFIG_PATH=str(Path.home()/'project/GAES_Loop/eval/runs/rollout_pilot/libero_cfg'))
    subprocess.run([sys.executable,str(snapshot/'episode.py'),'--snapshot',str(snapshot),
        '--program',str(Path(a.program).resolve()),'--out',str(Path(a.out).resolve()),'--init',str(a.init)],
        env=env,check=True,timeout=180)
    verify_snapshot(snapshot)


if __name__=='__main__':main()
