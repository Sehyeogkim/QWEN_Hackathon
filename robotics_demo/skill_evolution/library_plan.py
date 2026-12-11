"""Model chooses skill names/count/decomposition; freeze whole registry and dependency DAG."""
import argparse
import base64
import json
from pathlib import Path
import re
from qwen_client import Qwen
from library_runtime import freeze_library,inspect_library
from object_plan import NAMES,SPEC

HERE=Path(__file__).resolve().parent


def dump(path,obj):Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False))


def retrieve(registry,task):
    entries={s['name']:s for s in registry['skills']};words=set(re.findall('[a-z]+',task.lower()))
    selected=sorted(entries,key=lambda n:-len(words&set(re.findall('[a-z]+',(n+' '+entries[n]['description']).lower()))))[:8]
    needed=set(selected)
    def add(name):
        for d in entries[name]['skill_dependencies']:
            if d not in needed:needed.add(d);add(d)
    for name in selected:add(name)
    return [entries[n] for n in selected+sorted(needed-set(selected))]


def main():
    p=argparse.ArgumentParser();p.add_argument('--stage',choices=['baseline','evolve'],required=True)
    p.add_argument('--run',default='runs/object10_20261211');p.add_argument('--feedback')
    p.add_argument('--reuse-programs')
    a=p.parse_args();run=(HERE/a.run).resolve();q=Qwen(run/'library_api')
    if a.stage=='baseline':
        source=HERE/'runs/pilot_20261211/snapshots/v02_952616c01cbd/skills/pick_place_can.py'
        code=source.read_text();parent='transfer:pilot_v02_952616c01cbd'
        metadata=[dict(name='pick_place_can',description='Pick a named object and release it in a basket from runtime RGB-D.',
            inputs=['object_name','receptacle_name'],outputs='execution summary',preconditions=['visible graspable object'])]
    else:
        previous=json.loads((run/'library_baseline.json').read_text());parent=previous['snapshot_id']
        code=(Path(previous['snapshot'])/'library.py').read_text()
        feedback=json.loads(Path(a.feedback).read_text())
        instructions=SPEC.replace('Write one parameterized Python skill pick_place_can(p, object_name, receptacle_name, ...).',
            'Choose your own parameterized Python skill names and library decomposition.')
        instructions=instructions.replace('Despite its legacy name this skill must handle','The library should handle')
        instructions=instructions.replace('/new helpers','')
        instructions=instructions.replace("Only p's four primitive methods are callable.",
            "The four primitive methods and registered library functions are callable.")
        instructions+='''
You may add new skills, split reusable approach/grasp/transport/place skills, specialize by geometry, or keep one generic skill.
The validator does NOT force a skill name or count (resource bound16 functions). Decide from practice evidence.
Every function takes primitive port p first. Functions may call other registered functions as helper(p,...).
All function dependencies must form a DAG: no recursion, imports, loops, annotations, decorators or nested defs.
Return JSON {"code":"complete library source with ALL existing/new functions to retain",
"skills":[{"name":"...","description":"...","inputs":...,"outputs":...,"preconditions":...}],"change_reason":"..."}.
You see practice feedback/images only. Never use or invent GT object coordinates or contact data.
Frozen perception cannot be changed. Depth centre estimates may be shape-biased; use runtime geometry and safe bounded retry if needed.
Flat objects have top_z close to the table; previous can-specific grasp clamping may be inappropriate.
Do not add function names merely to inflate a skill count; add only useful reusable capabilities.
'''
        content=[{'type':'text','text':json.dumps(dict(previous_library=code,task_objects=NAMES,practice_feedback=feedback))}]
        for image in sorted(Path(a.feedback).parent.glob('practice_task*.png')):
            content.extend([{'type':'text','text':image.stem+' practice RGB'},
                {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(image.read_bytes()).decode()}}])
        response=q.call([{'role':'system','content':instructions},{'role':'user','content':content}],
            'evolve_expandable_library',max_tokens=22000)
        dump(run/'library_evolution_response.json',response)
        code=response['code'];metadata=response['skills'];inspect_library(code)
    config=json.loads((run/'snapshots/v01_941214e25c81/config.json').read_text())
    config.update(runtime_contract='multi-skill-DAG-v1',perception_version='snapshot-bound-rgb-box-sam-depth-v4',
        perception_change='Same geometry; RGB box output budget12000; snapshot-verified RPC; model/effort/prompt/backend-versioned exact-image cache and provider provenance',
        skill_name_count='model chooses, bounded to16 for pilot resources',total_budget_usd=300)
    deps={n:HERE/n for n in ['object_primitives.py','library_runtime.py','vision_box.py','qwen_client.py']}
    deps['object_episode.py']=HERE/'library_episode.py'
    deps.update({n:HERE/'deps'/n for n in ['look_perception.py','perception_gdino.py']})
    snapshot=freeze_library(run/'library_snapshots',a.stage,code,metadata,config,deps,parent=parent)
    registry=json.loads((snapshot/'registry.json').read_text())
    retrieved={str(i):retrieve(registry,f'pick up the {name} and place it in basket') for i,name in enumerate(NAMES)}
    dump(run/f'library_retrieval_{a.stage}.json',retrieved)
    messages=[{'role':'system','content':
        'Frozen library inference: return JSON {"programs":{"0":"...",...,"9":"..."}}. '
        'Each task program may contain 1-6 direct calls to EXISTING registered skill names with literal args/kwargs. '
        'Primitive port p is supplied automatically; do not pass p. No definitions, imports, assignments, primitive calls or new code. '
        'Select/compose useful retrieved skills; the library source is fixed.'},
        {'role':'user','content':json.dumps(dict(tasks={str(i):f'pick up the {n} and place it in the basket' for i,n in enumerate(NAMES)},
                                              relevant_skills=retrieved))}]
    if a.reuse_programs:
        programs={'programs':json.loads(Path(a.reuse_programs).read_text())}
        dump(run/f'library_program_reuse_{a.stage}.json',{'source':a.reuse_programs,'reason':'same skill code/signatures; dependency integrity gates updated'})
    else:programs=q.call(messages,f'library_infer_{a.stage}',max_tokens=8000)
    if set(programs['programs'])!=set(map(str,range(10))):raise ValueError('Missing program')
    dump(run/f'library_programs_{a.stage}.json',programs['programs'])
    info=dict(stage=a.stage,snapshot=str(snapshot),snapshot_id=snapshot.name,skill_count=len(registry['skills']),
        skill_names=[s['name'] for s in registry['skills']],programs=str(run/f'library_programs_{a.stage}.json'))
    dump(run/f'library_{a.stage}.json',info);print('LIBRARY_READY',json.dumps(info),flush=True)


if __name__=='__main__':main()
