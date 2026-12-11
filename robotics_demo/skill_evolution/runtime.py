"""Constrained Python skill grammar and content-addressed immutable libraries."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
import types

PURE={'min':min,'max':max,'abs':abs,'round':round,'bool':bool}
PRIMITIVES={'observe','locate','move_to','gripper'}


def validate_skill(code):
    tree=ast.parse(code)
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        raise ValueError('Exactly one top-level parameterized skill function is allowed')
    fn=tree.body[0]
    if fn.name!='pick_place_can' or [a.arg for a in fn.args.args[:3]]!=['p','object_name','receptacle_name']:
        raise ValueError('Expected def pick_place_can(p, object_name, receptacle_name, ...)')
    if fn.decorator_list or fn.args.vararg or fn.args.kwarg:raise ValueError('No decorators or variadic arguments')
    allowed=(ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.Assign,ast.Expr,ast.Return,ast.Assert,
             ast.If,ast.Pass,ast.Name,ast.Load,ast.Store,ast.Constant,ast.List,ast.Tuple,ast.Dict,
             ast.Subscript,ast.BinOp,ast.UnaryOp,ast.BoolOp,ast.Compare,ast.IfExp,ast.Call,ast.keyword,
             ast.Attribute,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.USub,ast.UAdd,ast.And,ast.Or,ast.Not,
             ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.Is,ast.IsNot)
    nodes=list(ast.walk(tree))
    if len(nodes)>1200:raise ValueError('Skill too large')
    if sum(isinstance(n,ast.FunctionDef) for n in nodes)!=1:raise ValueError('No nested functions')
    for n in nodes:
        if not isinstance(n,allowed):raise ValueError(f'Disallowed syntax: {type(n).__name__}')
        if isinstance(n,ast.Name) and n.id.startswith('_'):raise ValueError('No private names')
        if isinstance(n,ast.Attribute):
            if not isinstance(n.value,ast.Name) or n.value.id!='p' or n.attr not in PRIMITIVES:
                raise ValueError('Only the four primitive attributes are reachable')
        if isinstance(n,ast.Call):
            if isinstance(n.func,ast.Name):
                if n.func.id not in PURE:raise ValueError('Only pure builtins and primitives can be called')
            elif not isinstance(n.func,ast.Attribute):raise ValueError('Indirect calls forbidden')
        if isinstance(n,(ast.List,ast.Tuple)) and len(n.elts)==3:
            if all(isinstance(x,ast.Constant) and isinstance(x.value,(int,float)) for x in n.elts):
                raise ValueError('Absolute hardcoded XYZ vectors forbidden; derive from locate/observe')
    return tree


def load_skill(code):
    tree=validate_skill(code)
    namespace={'__builtins__':PURE}
    exec(compile(tree,'<frozen-skill>','exec'),namespace)
    return namespace['pick_place_can']


def run_program(code,skills,port):
    """Task program can only call frozen skill names with literal arguments."""
    tree=ast.parse(code)
    if not 1<=len(tree.body)<=3:raise ValueError('Expected 1-3 frozen skill calls')
    calls=[]
    for stmt in tree.body:
        if not isinstance(stmt,ast.Expr) or not isinstance(stmt.value,ast.Call):raise ValueError('Only direct skill calls')
        call=stmt.value
        if not isinstance(call.func,ast.Name) or call.func.id not in skills:raise ValueError('Unknown frozen skill')
        args=[ast.literal_eval(x) for x in call.args]
        kwargs={k.arg:ast.literal_eval(k.value) for k in call.keywords if k.arg is not None}
        if len(kwargs)!=len(call.keywords):raise ValueError('No argument expansion')
        calls.append((call.func.id,args,kwargs))
    return [{'skill':name,'args':args,'kwargs':kwargs,'result':skills[name](port,*args,**kwargs)} for name,args,kwargs in calls]


def file_hash(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_snapshot(path):
    path=Path(path);manifest=json.loads((path/'manifest.json').read_text())
    actual={str(p.relative_to(path)):file_hash(p) for p in path.rglob('*') if p.is_file() and p.name!='manifest.json'}
    if actual!=manifest['files']:raise ValueError('Frozen snapshot integrity mismatch')
    return manifest


def freeze(root,revision,code,metadata,config,dependencies,parent=None):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    validate_skill(code)
    files={name:Path(source).read_bytes() for name,source in dependencies.items()}
    files['skills/pick_place_can.py']=code.encode()
    files['registry.json']=json.dumps({'skills':[dict(metadata,id='pick_place_can',revision=revision,
        status='candidate',code='skills/pick_place_can.py',dependencies=sorted(PRIMITIVES),
        parent_snapshot=parent)]},indent=2,sort_keys=True).encode()
    files['config.json']=json.dumps(config,indent=2,sort_keys=True).encode()
    digest=hashlib.sha256(b''.join(name.encode()+b'\0'+body for name,body in sorted(files.items()))).hexdigest()
    path=root/f'v{revision:02d}_{digest[:12]}'
    if path.exists():raise FileExistsError('Immutable snapshot already exists')
    path.mkdir()
    for name,body in files.items():
        target=path/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
    manifest=dict(snapshot_id=path.name,content_sha256=digest,revision=revision,parent_snapshot=parent,
        files={name:hashlib.sha256(body).hexdigest() for name,body in files.items()},
        model_weights='external HF cached revisions pinned in config; no training performed')
    (path/'manifest.json').write_text(json.dumps(manifest,indent=2))
    for p in path.rglob('*'):
        if p.is_file():p.chmod(0o444)
    for p in sorted([p for p in path.rglob('*') if p.is_dir()],reverse=True):p.chmod(0o555)
    path.chmod(0o555)
    verify_snapshot(path);return path
