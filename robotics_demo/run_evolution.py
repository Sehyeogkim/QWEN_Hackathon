"""MacBook entry point for a bounded two-revision pilot on the existing Mac mini."""
import argparse
from datetime import datetime
from pathlib import Path
import shlex
import subprocess


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--host',default='macmini')
    p.add_argument('--run-id',default=datetime.now().strftime('pilot_%Y%m%d_%H%M%S'));a=p.parse_args()
    if not a.run_id.replace('_','').replace('-','').isalnum():p.error('Use an alphanumeric run ID')
    root=Path(__file__).resolve().parent;remote='/Users/jeff/project/Qwen_hackathon/skill_evolution'
    ssh=['ssh','-o','BatchMode=yes',a.host]
    subprocess.run(ssh+[f'mkdir -p {remote}/deps'],check=True)
    subprocess.run(['scp','-q',*map(str,(root/'skill_evolution').glob('*.py')),f'{a.host}:{remote}/'],check=True)
    subprocess.run(['scp','-q',str(root/'look_perception.py'),f'{a.host}:{remote}/deps/'],check=True)
    command=(f'cp /Users/jeff/project/Qwen_hackathon/prototype/perception_gdino.py {remote}/deps/ && '
        f'cd {remote} && MUJOCO_GL=cgl HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false '
        'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deps '
        'LIBERO_CONFIG_PATH=/Users/jeff/project/GAES_Loop/eval/runs/rollout_pilot/libero_cfg '
        '/Users/jeff/project/GAES_Loop/eval/.venv-libero/bin/python -u pilot.py '
        f'--run {shlex.quote("runs/"+a.run_id)} --revisions 2')
    result=subprocess.run(ssh+[command])
    local=root/'skill_evolution/runs'/a.run_id;local.parent.mkdir(exist_ok=True)
    subprocess.run(['scp','-qr',f'{a.host}:{remote}/runs/{a.run_id}',str(local)],check=True)
    print(f'Artifacts: {local}')
    raise SystemExit(result.returncode)


if __name__=='__main__':main()
