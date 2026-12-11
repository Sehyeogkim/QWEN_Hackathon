"""Snapshot-bound RGB localization RPC with versioned exact-image cache/provenance."""
import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import numpy as np
from PIL import Image
from qwen_client import Qwen

ROOT=Path.home()/'project/Qwen_hackathon/skill_evolution'
RUN=ROOT/'runs/object10_20261211'
MODEL='qwen4-max';EFFORT='xhigh';MAX_TOKENS=12000
PROMPT=('Locate one named physical product in a robot camera RGB image. Do not select the basket or another product. '
    'The scene uses LIBERO grocery textures: cream cheese is a small flat blue/white box; butter is a small box; '
    'chocolate pudding is a small dark pudding package; salad dressing is a tall dressing bottle; '
    'bbq sauce is a barbecue sauce bottle. Milk/orange juice are cartons. '
    'Return JSON {"found":true,"box_px":[left,top,right,bottom],"confidence":0.0}. '
    'Coordinates are actual pixels, NOT normalized; tightly bound the whole visible target. '
    'If absent set found=false. No robot XYZ or motion planning.')


def version():
    details=dict(model=MODEL,effort=EFFORT,enable_thinking=True,max_completion_tokens=MAX_TOKENS,prompt=PROMPT,
        backend_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        client_sha256=hashlib.sha256(Path(__file__).with_name('qwen_client.py').read_bytes()).hexdigest(),
        endpoint='https://dashscope-intl.aliyuncs.com/compatible-mode/v1')
    return hashlib.sha256(json.dumps(details,sort_keys=True).encode()).hexdigest(),details


def verify_local(expected=None):
    from library_runtime import verify
    snapshot=Path(__file__).resolve().parent
    manifest=verify(snapshot)
    digest=hashlib.sha256((snapshot/'manifest.json').read_bytes()).hexdigest()
    if expected and digest!=expected:raise RuntimeError('Remote snapshot manifest differs from caller')
    return dict(snapshot_id=manifest['snapshot_id'],manifest_sha256=digest)


def key_for(name,rgb):
    v,_=version()
    return hashlib.sha256(rgb.tobytes()+name.encode()+v.encode()).hexdigest()


def resolve(name,rgb,out):
    verification=verify_local();key=key_for(name,rgb)
    image=Path(out)/f'vision_{key[:16]}.png';Image.fromarray(rgb).save(image)
    host=os.environ.get('OBJECT_VISION_HOST')
    if host:
        snapshot=Path(__file__).resolve().parent
        # Same relative snapshot path on both machines; never invoke mutable ROOT scripts.
        remote_snapshot=ROOT/snapshot.relative_to(ROOT)
        remote_image=RUN/'vision_inputs'/f'{key}.png'
        subprocess.run(['ssh','-o','BatchMode=yes',host,f'mkdir -p {shlex.quote(str(remote_image.parent))}'],check=True)
        subprocess.run(['scp','-q',str(image),f'{host}:{remote_image}'],check=True)
        command=('/Users/jeff/project/GAES_Loop/eval/.venv-libero/bin/python -B '
            f'{shlex.quote(str(remote_snapshot/"vision_box.py"))} --image {shlex.quote(str(remote_image))} '
            f'--name {shlex.quote(name)} --key {key} --expected-manifest {verification["manifest_sha256"]}')
        proc=subprocess.run(['ssh','-o','BatchMode=yes',host,command],capture_output=True,text=True,timeout=650)
        if proc.returncode:raise RuntimeError('Snapshot vision RPC failed: '+proc.stderr[-1000:])
        result=json.loads(proc.stdout.split('VISION_RESULT ')[-1])
        if result['execution']['manifest_sha256']!=verification['manifest_sha256']:
            raise RuntimeError('Remote detector manifest attestation mismatch')
    else:result=local_box(name,image,key)
    (Path(out)/f'vision_{key[:16]}.json').write_text(json.dumps(result,indent=2))
    return result


def local_box(name,image,key,expected=None):
    verification=verify_local(expected)
    rgb=np.asarray(Image.open(image).convert('RGB'))
    if key_for(name,rgb)!=key:raise RuntimeError('RGB/object/backend cache-key mismatch')
    v,settings=version();cache=RUN/'vision_cache_v4'/v;cache.mkdir(parents=True,exist_ok=True)
    path=cache/f'{key}.json'
    with (cache/f'{key}.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if path.exists():
            result=json.loads(path.read_text());hit=True
        else:
            h,w=rgb.shape[:2];q=Qwen(RUN/'vision_api_v4')
            result=q.call([{'role':'system','content':PROMPT},{'role':'user','content':[
                {'type':'text','text':f'Target: {name}. Image size {w}x{h} pixels.'},
                {'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(Path(image).read_bytes()).decode()}}]}],
                'vision_'+name.replace(' ','_'),max_tokens=MAX_TOKENS)
            if not result.get('found'):raise RuntimeError(f'RGB localization missing: {name}')
            box=result.get('box_px',[])
            if len(box)!=4 or not 0<=box[0]<box[2]<=w or not 0<=box[1]<box[3]<=h:
                raise RuntimeError(f'Invalid RGB box: {box}')
            result.update(object_name=name,rgb_key=key,backend_version=v,settings=settings,
                original_provider=q.last_record,origin_snapshot=verification,image_size=[w,h],
                source='Qwen4-Max RGB only; no GT')
            temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(result,indent=2));temporary.replace(path);hit=False
    result.update(cache_hit=hit,execution=verification)
    verify_local(expected)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--image',required=True);p.add_argument('--name',required=True)
    p.add_argument('--key',required=True);p.add_argument('--expected-manifest',required=True);a=p.parse_args()
    print('VISION_RESULT '+json.dumps(local_box(a.name,a.image,a.key,a.expected_manifest)))
