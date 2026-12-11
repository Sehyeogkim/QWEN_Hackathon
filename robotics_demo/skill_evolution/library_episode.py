"""Execute a frozen library in an isolated process; results go outside snapshot."""
import argparse
import json
from pathlib import Path
import time
import importlib.metadata
from library_runtime import verify as verify_snapshot,load_library,execute_program
from object_primitives import Primitives,SkillPort


def main():
    p=argparse.ArgumentParser();p.add_argument('--task',type=int,default=0);p.add_argument('--snapshot');p.add_argument('--program')
    p.add_argument('--out',required=True);p.add_argument('--init',type=int,default=0);p.add_argument('--probe',action='store_true')
    a=p.parse_args();out=Path(a.out);snapshot=Path(a.snapshot) if a.snapshot else None
    if snapshot:
        verify_snapshot(snapshot)
        config=json.loads((snapshot/'config.json').read_text())
        for name,version in config['package_versions'].items():
            if importlib.metadata.version(name)!=version:raise RuntimeError(f'Package version drift: {name}')
        import perception_gdino
        for repository,key,attribute in [('IDEA-Research--grounding-dino-tiny','dino_revision','DINO_ID'),
                                         ('facebook--sam2.1-hiera-small','sam_revision','SAM_ID')]:
            cache=Path.home()/f'.cache/huggingface/hub/models--{repository}'
            if (cache/'refs/main').read_text().strip()!=config[key]:raise RuntimeError('Model-cache revision drift')
            directory=cache/'snapshots'/config[key]
            if not directory.is_dir():raise RuntimeError('Pinned local model snapshot missing')
            setattr(perception_gdino,attribute,str(directory))
    env=Primitives(out,a.init,task_id=a.task)
    started=time.monotonic();result={'status':'started','init_id':a.init,'task_id':a.task};library=None
    try:
        if a.probe:
            observation=env.observe()
            observation['objects']={n:env.locate(n) for n in [env.target_name,'basket']}
            env.write('observation.json',observation)
        else:
            library=load_library((snapshot/'library.py').read_text())
            result['skill_calls']=execute_program(Path(a.program).read_text(),library,SkillPort(env))
        # Physics settling after release is identical and not available as an LLM primitive.
        for _ in range(30):env._step([0,0,0,0,0,0,env.grip])
        result['status']='executed'
    except Exception as exc:
        result.update(status='failed',error=f'{type(exc).__name__}: {exc}')
    finally:
        if library is not None:env.write('skill_trace.json',library.trace)
        result.update(score=env.score(),wall_s=round(time.monotonic()-started,3))
        env.write('result.json',result);env.finish()
        if snapshot:verify_snapshot(snapshot)
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__':main()
