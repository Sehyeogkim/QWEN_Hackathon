"""Aggregate two host shards; feedback exports PRACTICE ONLY, never validation traces."""
import argparse
import json
from pathlib import Path
from runtime import verify_snapshot

NAMES=['alphabet soup','cream cheese','salad dressing','bbq sauce','ketchup',
       'tomato sauce','butter','milk','chocolate pudding','orange juice']


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--revision',type=int,required=True)
    a=p.parse_args();root=Path(a.run);rows=[];feedback=[]
    for host in ['air','macmini']:
        shard=root/f'v{a.revision}_{host}_rgbd'
        for file in sorted(shard.glob('task*_init*/result.json')):
            result=json.loads(file.read_text());task=result['task_id'];init=result['init_id']
            rows.append(dict(host=host,object_name=NAMES[task],split='practice' if init==0 else 'selection_validation',**result))
            if init==0:
                trace=json.loads((file.parent/'trace.json').read_text()) if (file.parent/'trace.json').exists() else []
                feedback.append(dict(task_id=task,object_name=NAMES[task],status=result['status'],
                    error=result.get('error'),task_success=result['score']['task_success'],primitive_trace=trace))
                # Export ONLY practice RGB, never validation images or GT labels, for the evolver.
                clouds=sorted(file.parent.glob('02_*.npz'))
                if clouds:
                    import numpy as np
                    from PIL import Image
                    with np.load(clouds[0]) as cloud:
                        Image.fromarray(cloud['rgb']).save(root/f'practice_task{task:02d}.png')
    rows.sort(key=lambda r:(r['task_id'],r['init_id']))
    summary=dict(revision=a.revision,completed=len(rows),practice_success=sum(r['score']['task_success'] for r in rows if r['init_id']==0),
        validation_success=sum(r['score']['task_success'] for r in rows if r['init_id']==1),
        validation_n=sum(r['init_id']==1 for r in rows),primitive_failures=sum(r['status']=='failed' for r in rows),
        infrastructure_failures=sum(r['status']=='infrastructure_failed' for r in rows),rows=rows)
    (root/f'results_v{a.revision}.json').write_text(json.dumps(summary,indent=2))
    (root/f'practice_feedback_v{a.revision}.json').write_text(json.dumps(feedback,indent=2))
    lines=['| Task | Object | Host | Practice init0 | Validation init1 |','|---|---|---|---|---|']
    for task,name in enumerate(NAMES):
        taskrows=[r for r in rows if r['task_id']==task]
        cells=[]
        for init in [0,1]:
            r=next((r for r in taskrows if r['init_id']==init),None)
            cells.append('pending' if r is None else f'{"PASS" if r["score"]["task_success"] else "FAIL"} ({r["score"]["steps"]} steps)')
        host=taskrows[0]['host'] if taskrows else 'pending'
        lines.append(f'| {task} | {name} | {host} | {cells[0]} | {cells[1]} |')
    (root/f'results_v{a.revision}.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps({k:v for k,v in summary.items() if k!='rows'}))


if __name__=='__main__':main()
