"""Small actual evolution -> immutable freeze -> frozen inference -> comparison.

Practice init 0; matched selection-validation inits 1 and 2. No untouched test.
No model weights are trained. Qwen writes both revisions and frozen task programs.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from qwen_client import Qwen
from runtime import freeze,verify_snapshot,validate_skill,file_hash

HERE=Path(__file__).resolve().parent
SPEC="""You write a parameterized Python robot skill using ONLY these human-provided primitives.
All positions are robot0_base XYZ metres. No simulator object poses/contacts are available to you.
p.observe() -> {position:[x,y,z],orientation:[qx,qy,qz,qw],gripper_width,opening_command,steps}.
p.locate(name) -> {position:[x,y,z] estimated centre,top_z,score,source:'fresh RGB-D',geometry}.
Names supported: 'tomato sauce', 'basket'. Uses predicted Grounding DINO + SAM masks, simulator depth and calibration.
The can centre is fitted assuming upright cylinder; uncertainty about 1-2cm. Basket footprint is from segmented depth.
p.move_to(position,orientation) -> {ok,error_m,rotation_error_rad,steps}; maintains gripper command.
Pose uses absolute base XYZ and xyzw quaternion. Use the starting downward orientation from observe().
Fixed P-servo issues OSC_POSE actions, max100 steps/move, rejects error>16mm or rotation error>0.12rad.
p.gripper(opening) -> {ok,gripper_width}; opening=1 opens, opening=0 closes; 20 steps.
Closed-empty width is approximately 0; a width between .012 and .075 suggests an object between fingers.
Eef position is the gripper grasp site. A grasp near the estimated can centre may need a small positive Z offset.
Motion primitives do not plan safe multi-waypoint routes; the skill chooses clearance, approach, lift, transport, release.
Only one can must be picked and released into basket. Original environment asks two cans, so full env success differs.
Episode cap520 steps incl10 reset+30 final settling; max32 primitive calls. Stop via assertion on a failed grasp.
Code must define exactly def pick_place_can(p, object_name, receptacle_name, ...optional scalar defaults...).
Use arguments at runtime and locate(); do not hardcode any absolute XYZ or init identity.
No imports, loops, comprehensions, nested defs, filesystem, private attributes, dynamic calls or exception handling.
Allowed: scalar arithmetic, lists/dicts/subscripts, assignments, if, assert, return; min/max/abs/round/bool.
Only p.observe/p.locate/p.move_to/p.gripper can be called. Return a small descriptive dict, not a success score.
"""


def dump(path,obj):Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False))


def child(snapshot,out,init,program=None,probe=False):
    script=(snapshot/'episode.py') if snapshot else HERE/'episode.py'
    command=[sys.executable,'-u',str(script),'--out',str(out),'--init',str(init)]
    if probe:command+=['--probe']
    else:command+=['--snapshot',str(snapshot),'--program',str(program)]
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(HERE/'deps'))
    # Once frozen, imports must come exclusively from snapshot dependencies.
    if snapshot:env['PYTHONPATH']=str(snapshot)
    proc=subprocess.run(command,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=180)
    Path(str(out)+'.log').write_text(proc.stdout)
    if proc.returncode:raise RuntimeError(f'Episode process failed: {out}; inspect {out}.log')
    return json.loads((out/'result.json').read_text())


def rgb_prompt(scene,image):
    return [{'type':'text','text':json.dumps(scene,ensure_ascii=False)},
            {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(Path(image).read_bytes()).decode()}}]


def retrieve(snapshot,task):
    registry=json.loads((snapshot/'registry.json').read_text())
    words=set(task.lower().split())
    skills=sorted(registry['skills'],key=lambda s:-len(words&set(s['description'].lower().split())))
    return [{k:s.get(k) for k in ['id','revision','description','inputs','preconditions','dependencies']} for s in skills[:3]]


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',default='runs/pilot_20261211')
    parser.add_argument('--revisions',type=int,default=2);a=parser.parse_args()
    run=(HERE/a.run).resolve();run.mkdir(parents=True,exist_ok=True)
    q=Qwen(run);start=time.monotonic()
    config=dict(model='qwen4-max',enable_thinking=True,reasoning_effort='xhigh',
        practice_inits=[0],selection_validation_inits=[1,2],untouched_test_inits=[],
        horizon=520,max_primitive_calls=32,max_requests=None,total_budget_usd=q.config['budget_usd'],
        max_wall_s=1800,max_revisions=a.revisions,patience=2,
        target='2/2 selection-validation task successes; pilot only, not sufficient evolution evidence',
        champion_order='more task successes, fewer primitive failures, then fewer mean steps; ties keep previous',
        dino_revision=(Path.home()/'.cache/huggingface/hub/models--IDEA-Research--grounding-dino-tiny/refs/main').read_text().strip(),
        sam_revision=(Path.home()/'.cache/huggingface/hub/models--facebook--sam2.1-hiera-small/refs/main').read_text().strip(),
        versions={n:importlib.metadata.version(n) for n in ['mujoco','robosuite','transformers','torch','numpy','scipy']})
    dump(run/'pilot_config.json',config)
    probe=run/'primitive_probe'
    if not (probe/'observation.json').exists():child(None,probe,0,probe=True)
    initial=json.loads((probe/'observation.json').read_text())
    # Both evolver and inference selection see only this practice observation/RGB.
    image=next(probe.glob('*tomato_sauce.png'))
    dependencies={name:HERE/name for name in ['primitives.py','runtime.py','episode.py']}
    dependencies.update({name:HERE/'deps'/name for name in ['look_perception.py','perception_gdino.py']})
    previous_code=None;practice_feedback=None;previous_snapshot=None;champion=None;rows=[];stale=0
    for revision in range(1,a.revisions+1):
        if time.monotonic()-start>config['max_wall_s']:break
        prompt=dict(task='Pick the tomato sauce can and release it into the basket.',practice_observation=initial,
            revision=revision,previous_code=previous_code,practice_feedback=practice_feedback,
            instruction='Create the first skill.' if revision==1 else
            'Revise the skill using only practice feedback. Improve a diagnosed failure or execution efficiency while retaining safe transport.')
        response=q.call([{'role':'system','content':SPEC+"\nReturn only JSON with code, description, inputs, preconditions, change_reason."},
                         {'role':'user','content':rgb_prompt(prompt,image)}],f'evolve_v{revision}',max_tokens=12000)
        dump(run/f'evolution_v{revision}.json',response)
        code=response['code'];validate_skill(code)
        snapshot=freeze(run/'snapshots',revision,code,{k:response.get(k) for k in
            ['description','inputs','preconditions','change_reason']},config,dependencies,parent=previous_snapshot)
        print('FROZEN',snapshot.name,flush=True)
        choices=retrieve(snapshot,'pick tomato sauce can into basket')
        dump(run/f'retrieval_v{revision}.json',choices)
        inference=q.call([{'role':'system','content':
            'Frozen inference. Library cannot change. Output only JSON {"code":"..."}. '
            'Task Python may ONLY directly call the existing listed skill with literal args/kwargs. '
            'No defs, assignments, loops, imports, primitives or new code. One skill call is enough. '
            'Runtime supplies primitive port p, do not pass p yourself.'},
            {'role':'user','content':json.dumps(dict(task='Put the tomato sauce can into the basket.',skills=choices,
                observation=initial),ensure_ascii=False)}],f'infer_v{revision}',max_tokens=3000)
        program=run/f'frozen_program_v{revision}.py';program.write_text(inference['code'])
        dump(run/f'inference_v{revision}.json',inference)
        results=[]
        for split,ids in [('practice',[0]),('selection_validation',[1,2])]:
            for init in ids:
                out=run/f'v{revision}_{split}_init{init}'
                outcome=child(snapshot,out,init,program=program)
                results.append(dict(split=split,init=init,**outcome))
                print(json.dumps(dict(revision=revision,split=split,init=init,status=outcome['status'],score=outcome['score'])),flush=True)
                if split=='practice':
                    trace=json.loads((out/'trace.json').read_text())
                    practice_feedback=dict(task_success=outcome['score']['task_success'],
                        execution_status=outcome['status'],error=outcome.get('error'),primitive_trace=trace)
        validation=[r for r in results if r['split']=='selection_validation']
        row=dict(revision=revision,snapshot=snapshot.name,
            practice_success=sum(r['score']['task_success'] for r in results if r['split']=='practice'),
            validation_success=sum(r['score']['task_success'] for r in validation),validation_n=len(validation),
            primitive_failures=sum(r['status']=='failed' for r in validation),
            mean_steps=sum(r['score']['steps'] for r in validation)/len(validation),
            full_environment_success=sum(r['score']['full_environment_success'] for r in validation),
            integrity_verified=bool(verify_snapshot(snapshot)))
        rank=lambda r:(r['validation_success'],-r['primitive_failures'],-r['mean_steps'])
        promoted=champion is None or rank(row)>rank(champion)
        if promoted:champion=dict(row);stale=0
        else:stale+=1
        row.update(promoted=promoted,registry_status='verified_on_pilot' if row['practice_success'] and
                   row['validation_success']==len(validation) else 'candidate_unverified')
        rows.append(row);dump(run/'comparison.json',rows)
        dump(run/'registry_status.json',dict(champion=champion,entries=rows,
            disclaimer='Pilot/selection-validation status, not generalization or sufficient-evolution proof'))
        previous_code=code;previous_snapshot=snapshot.name
        if stale>=config['patience']:break
    dump(run/'summary.json',dict(comparison=rows,champion=champion,wall_s=time.monotonic()-start,
        actual_sufficient_evolution=False,reason='Small pilot; no untouched test; same selection-validation used to choose champion'))
    print('PILOT_FINISHED',json.dumps(rows),flush=True)


if __name__=='__main__':main()
