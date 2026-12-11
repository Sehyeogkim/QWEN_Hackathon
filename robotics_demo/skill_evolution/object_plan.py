"""Prepare/evolve a full frozen Object-10 library. API calls run only on Mac mini."""
import argparse
import base64
import json
from pathlib import Path
import importlib.metadata
from qwen_client import Qwen
from runtime import freeze,validate_skill

HERE=Path(__file__).resolve().parent
NAMES=['alphabet soup','cream cheese','salad dressing','bbq sauce','ketchup',
       'tomato sauce','butter','milk','chocolate pudding','orange juice']
SPEC="""Write one parameterized Python skill pick_place_can(p, object_name, receptacle_name, ...).
Despite its legacy name this skill must handle all ten LIBERO-Object named objects, not only cans.
Only primitives: p.observe(), p.locate(name), p.move_to(position,orientation), p.gripper(opening).
observe returns base-frame position, xyzw orientation, gripper_width, opening_command and steps.
locate returns estimated base position,top_z,score,source,geometry from RGB-D predicted masks.
For cans/basket the box is from DINO; other products use RGB-only Qwen4-Max/xhigh boxes.
SAM and simulator depth supply geometry; no GT boxes, dimensions or poses are used.
The two soup/tomato cans use upright-cylinder geometry. Other objects use generic surface half-width correction
and supporting depth plane; their centres/heights may be biased. Basket uses segmented footprint midpoint.
move_to uses absolute base XYZ and xyzw quaternion, 100-step cap and 16mm final error gate.
Keep downward orientation from observe unless you compute a quaternion explicitly from runtime observations.
gripper(1) opens; gripper(0) closes, 20 control steps; returns gripper_width.
Closed-empty width is near zero, fully open about .0774m. Object width can vary.
Horizon280 incl10 reset and30 finalsettle, max32 primitive calls. No high-level grasp/place macro exists.
Use runtime locate positions, no absolute XYZ. Choose safe approach/lift/transport/release poses.
Only assignments, scalar arithmetic, list/dict/subscript, if/assert/return, min/max/abs/round/bool.
No imports/loops/comprehensions/private attributes/file I/O/new helpers/exception handling.
Only p's four primitive methods are callable. No GT poses, dimensions or contacts are provided.
Return a descriptive summary, never declare the environment success yourself.
Return JSON with code,description,inputs,outputs,preconditions,change_reason.
"""


def write(path,obj):Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False))


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',default='runs/object10_20261211')
    p.add_argument('--revision',type=int,required=True);p.add_argument('--feedback')
    a=p.parse_args();run=(HERE/a.run).resolve();run.mkdir(parents=True,exist_ok=True)
    q=Qwen(run)
    if a.revision==1:
        previous=HERE/'runs/pilot_20261211/snapshots/v02_952616c01cbd/skills/pick_place_can.py'
        code=previous.read_text()
        metadata=dict(description='Pick a named object and release it into basket using runtime RGB-D positions.',
            inputs=['object_name','receptacle_name'],outputs='execution summary; independent evaluator scores success',
            preconditions=['fresh RGB-D detection','graspable object','clearance inside workspace'],
            change_reason='Transfer baseline: exact prior Qwen-generated can skill, with fixed Object-10 perception adapter')
        write(run/'baseline_provenance.json',dict(source=str(previous),human_skill_code_edits=False))
    else:
        previous=json.loads((run/f'revision{a.revision-1}.json').read_text())
        code=(Path(previous['snapshot'])/'skills/pick_place_can.py').read_text()
        feedback=json.loads(Path(a.feedback).read_text())
        content=[{'type':'text','text':json.dumps(dict(
            task='Handle LIBERO-Object ten tasks: pick named object and place it into basket.',
            objects=NAMES,previous_code=code,practice_only_feedback=feedback,
            instruction='Revise for diagnosed practice failures across objects. Validation details are withheld.'),ensure_ascii=False)}]
        for image in sorted(Path(a.feedback).parent.glob('practice_task*.png')):
            content.extend([{'type':'text','text':image.stem+' practice RGB before motion'},
                {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(image.read_bytes()).decode()}}])
        response=q.call([{'role':'system','content':SPEC},{'role':'user','content':content}],
            f'object_evolve_v{a.revision}',max_tokens=16000)
        write(run/f'evolution_v{a.revision}.json',response)
        code=response['code'];metadata={k:response.get(k) for k in ['description','inputs','outputs','preconditions','change_reason']}
    validate_skill(code)
    config=dict(suite='libero_object',task_ids=list(range(10)),task_names=NAMES,
        practice_inits=[0],selection_validation_inits=[1],untouched_test=[],horizon=280,
        max_primitive_calls=32,settle_steps=10,final_settle_steps=30,model='qwen4-max',reasoning_effort='xhigh',
        total_budget_usd=300.,canonical_ledger='macmini:prototype/runs/cost_ledger.jsonl',
        simulators_per_host=1,min_free_memory_percent=20,
        assignment={'air':[0,2,4,6,8],'macmini':[1,3,5,7,9]},
        dino_revision=(Path.home()/'.cache/huggingface/hub/models--IDEA-Research--grounding-dino-tiny/refs/main').read_text().strip(),
        sam_revision=(Path.home()/'.cache/huggingface/hub/models--facebook--sam2.1-hiera-small/refs/main').read_text().strip(),
        package_versions={n:importlib.metadata.version(n) for n in ['mujoco','robosuite','torch','numpy','scipy','transformers']},
        task_success='original task predicate AND lift>4cm AND bilateral contact observed AND released')
    deps={n:HERE/n for n in ['object_primitives.py','object_episode.py','runtime.py','vision_box.py','qwen_client.py']}
    deps.update({n:HERE/'deps'/n for n in ['look_perception.py','perception_gdino.py']})
    snapshot=freeze(run/'snapshots',a.revision,code,metadata,config,deps,
                    parent=previous['snapshot_id'] if a.revision>1 else 'transfer:pilot_v02_952616c01cbd')
    selection=q.call([{'role':'system','content':
        'Frozen inference: return JSON {"programs":{"0":"pick_place_can(...)",...,"9":"..."}}. '
        'Each code must be a single direct call to the listed frozen skill with literal object_name and receptacle_name. '
        'No p arg, imports, functions, primitives, loops, assignments or new skill code.'},
        {'role':'user','content':json.dumps(dict(skill_id='pick_place_can',skill=metadata,
            tasks={str(i):f'pick up the {n} and place it in the basket' for i,n in enumerate(NAMES)}))}],
        f'object_infer_v{a.revision}',max_tokens=5000)
    if set(selection['programs'])!=set(map(str,range(10))):raise ValueError('Missing task program')
    write(run/f'programs_v{a.revision}.json',selection['programs'])
    write(run/f'revision{a.revision}.json',dict(snapshot=str(snapshot),snapshot_id=snapshot.name,revision=a.revision,
        programs=str(run/f'programs_v{a.revision}.json')))
    print('OBJECT_READY',snapshot.name,flush=True)


if __name__=='__main__':main()
