"""One simulator at a time on this host; caller runs the two host shards concurrently."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from runtime import verify_snapshot


def main():
    p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--programs',required=True)
    p.add_argument('--tasks',required=True);p.add_argument('--out',required=True);p.add_argument('--host-label',required=True)
    a=p.parse_args();snapshot=Path(a.snapshot).resolve();verify_snapshot(snapshot)
    programs=json.loads(Path(a.programs).read_text());root=Path(a.out);root.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ,PYTHONPATH=str(snapshot),PYTHONDONTWRITEBYTECODE='1')
    rows=[]
    for task in map(int,a.tasks.split(',')):
        program=root/f'task{task:02d}_program.py';program.write_text(programs[str(task)])
        for init in [0,1]:
            out=root/f'task{task:02d}_init{init}'
            if (out/'result.json').exists():
                result=json.loads((out/'result.json').read_text())
            else:
                command=[sys.executable,str(snapshot/'object_episode.py'),'--snapshot',str(snapshot),
                    '--program',str(program.resolve()),'--task',str(task),'--init',str(init),'--out',str(out.resolve())]
                try:
                    proc=subprocess.run(command,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=660)
                    Path(str(out)+'.log').write_text(proc.stdout)
                    if not (out/'result.json').exists():raise RuntimeError('No completed episode result; see process log')
                    result=json.loads((out/'result.json').read_text())
                except Exception as exc:
                    result=dict(status='infrastructure_failed',task_id=task,init_id=init,error=str(exc),
                                score={'task_success':False,'steps':0,'full_environment_success':False})
                    out.mkdir(exist_ok=True);(out/'result.json').write_text(json.dumps(result,indent=2))
            row=dict(host=a.host_label,machine=socket.gethostname(),split='practice' if init==0 else 'selection_validation',**result)
            rows.append(row);(root/'results.json').write_text(json.dumps(rows,indent=2))
            print(json.dumps(dict(host=a.host_label,task=task,init=init,status=result['status'],
                success=result['score']['task_success'],steps=result['score']['steps'],error=result.get('error'))),flush=True)
            verify_snapshot(snapshot)
    print('SHARD_FINISHED',a.host_label,flush=True)


if __name__=='__main__':main()
