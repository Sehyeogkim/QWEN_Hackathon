"""Execute a frozen library in an isolated process; results go outside snapshot."""
import argparse
import json
from pathlib import Path
import time
from runtime import verify_snapshot,load_skill,run_program
from object_primitives import Primitives,SkillPort


def main():
    p=argparse.ArgumentParser();p.add_argument('--task',type=int,default=0);p.add_argument('--snapshot');p.add_argument('--program')
    p.add_argument('--out',required=True);p.add_argument('--init',type=int,default=0);p.add_argument('--probe',action='store_true')
    a=p.parse_args();out=Path(a.out);snapshot=Path(a.snapshot) if a.snapshot else None
    if snapshot:verify_snapshot(snapshot)
    env=Primitives(out,a.init,task_id=a.task)
    started=time.monotonic();result={'status':'started','init_id':a.init,'task_id':a.task}
    try:
        if a.probe:
            observation=env.observe()
            observation['objects']={n:env.locate(n) for n in [env.target_name,'basket']}
            env.write('observation.json',observation)
        else:
            skill=load_skill((snapshot/'skills/pick_place_can.py').read_text())
            result['skill_calls']=run_program(Path(a.program).read_text(),{'pick_place_can':skill},SkillPort(env))
        # Physics settling after release is identical and not available as an LLM primitive.
        for _ in range(30):env._step([0,0,0,0,0,0,env.grip])
        result['status']='executed'
    except Exception as exc:
        result.update(status='failed',error=f'{type(exc).__name__}: {exc}')
    finally:
        result.update(score=env.score(),wall_s=round(time.monotonic()-started,3))
        env.write('result.json',result);env.finish()
        if snapshot:verify_snapshot(snapshot)
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
