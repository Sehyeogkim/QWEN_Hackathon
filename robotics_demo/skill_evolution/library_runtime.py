"""Multi-skill capability grammar, DAG dependencies and immutable whole-library freeze."""
import ast
import hashlib
import json
import time
from pathlib import Path

PURE={'min':min,'max':max,'abs':abs,'round':round,'bool':bool,'float':float,'int':int,'str':str,'dict':dict,'list':list}
PRIMITIVES={'observe','locate','move_to','gripper'}


def inspect_library(code):
    tree=ast.parse(code)
    if not 1<=len(tree.body)<=16 or any(not isinstance(n,ast.FunctionDef) for n in tree.body):
        raise ValueError('Library requires 1-16 top-level skill functions; names/count are model-chosen')
    names={n.name for n in tree.body}
    if len(names)!=len(tree.body):raise ValueError('Duplicate skill name')
    if names&set(PURE):raise ValueError('Skill shadows a pure builtin')
    allowed=(ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.Assign,ast.Expr,ast.Return,ast.Assert,
        ast.If,ast.Pass,ast.Name,ast.Load,ast.Store,ast.Constant,ast.List,ast.Tuple,ast.Dict,ast.Subscript,
        ast.BinOp,ast.UnaryOp,ast.BoolOp,ast.Compare,ast.IfExp,ast.Call,ast.keyword,ast.Attribute,
        ast.Add,ast.Sub,ast.Mult,ast.Div,ast.USub,ast.UAdd,ast.And,ast.Or,ast.Not,
        ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.Is,ast.IsNot)
    if len(list(ast.walk(tree)))>6000:raise ValueError('Library exceeds pilot code-size bound')
    dependencies={};primitive_dependencies={}
    for fn in tree.body:
        if fn.name.startswith('_') or not fn.args.args or fn.args.args[0].arg!='p':
            raise ValueError('Each skill needs a public name and primitive port p as its first arg')
        if fn.decorator_list or fn.args.vararg or fn.args.kwarg:raise ValueError('No decorators/variadic args')
        dependencies[fn.name]=set();primitive_dependencies[fn.name]=set()
        for n in ast.walk(fn):
            if not isinstance(n,allowed):raise ValueError(f'Disallowed syntax {type(n).__name__}')
            if isinstance(n,ast.FunctionDef) and n is not fn:raise ValueError('No nested definitions')
            if isinstance(n,ast.Name) and n.id.startswith('_'):raise ValueError('No private names')
            if isinstance(n,ast.Attribute):
                if not isinstance(n.value,ast.Name) or n.value.id!='p' or n.attr not in PRIMITIVES:
                    raise ValueError('Only fixed primitive attributes may be reached')
            if isinstance(n,ast.Call):
                if isinstance(n.func,ast.Name):
                    if n.func.id in names:dependencies[fn.name].add(n.func.id)
                    elif n.func.id not in PURE:raise ValueError(f'Unknown callable {n.func.id}')
                elif isinstance(n.func,ast.Attribute):primitive_dependencies[fn.name].add(n.func.attr)
                else:raise ValueError('No indirect calls')
            if isinstance(n,(ast.List,ast.Tuple)) and len(n.elts)==3 and all(
                isinstance(x,ast.Constant) and isinstance(x.value,(int,float)) for x in n.elts):
                raise ValueError('Hardcoded absolute XYZ vector forbidden')
    def visit(name,stack):
        if name in stack:raise ValueError('Recursive skill dependency cycle forbidden')
        for child in dependencies[name]:visit(child,stack|{name})
    for name in names:visit(name,set())
    return tree,dependencies,primitive_dependencies


def load_library(code):
    tree,_,_=inspect_library(code)
    namespace={'__builtins__':PURE}
    exec(compile(tree,'<frozen-library>','exec'),namespace)
    class Library(dict):pass
    library=Library();library.trace=[]
    for fn in tree.body:
        original=namespace[fn.name]
        def wrapped(*args,_fn=original,_name=fn.name,**kwargs):
            record=dict(skill=_name,args=list(args[1:]),kwargs={k:v for k,v in kwargs.items() if k!='p'},status='started')
            library.trace.append(record);start=time.monotonic()
            try:
                result=_fn(*args,**kwargs);record['status']='completed';return result
            except Exception as exc:
                record.update(status='failed',error=f'{type(exc).__name__}: {exc}');raise
            finally:record['wall_s']=time.monotonic()-start
        namespace[fn.name]=wrapped;library[fn.name]=wrapped
    return library


def execute_program(code,library,port):
    tree=ast.parse(code);calls=[]
    if not 1<=len(tree.body)<=6:raise ValueError('Task program requires 1-6 existing skill calls')
    for stmt in tree.body:
        if not isinstance(stmt,ast.Expr) or not isinstance(stmt.value,ast.Call):raise ValueError('Only skill calls')
        call=stmt.value
        if not isinstance(call.func,ast.Name) or call.func.id not in library:raise ValueError('Unknown frozen skill')
        args=[ast.literal_eval(x) for x in call.args]
        kwargs={k.arg:ast.literal_eval(k.value) for k in call.keywords if k.arg is not None}
        if len(kwargs)!=len(call.keywords):raise ValueError('No expansion')
        calls.append((call.func.id,args,kwargs))
    return [dict(skill=name,args=args,kwargs=kwargs,result=library[name](port,*args,**kwargs)) for name,args,kwargs in calls]


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify(path):
    path=Path(path);m=json.loads((path/'manifest.json').read_text())
    actual={str(p.relative_to(path)):sha(p) for p in path.rglob('*') if p.is_file() and p.name!='manifest.json'}
    if actual!=m['files']:raise ValueError('Frozen library/dependency tamper or extra file detected')
    return m


def freeze_library(root,label,code,metadata,config,deps,parent=None):
    tree,graph,primitives=inspect_library(code)
    supplied={s['name']:s for s in metadata}
    unknown=set(supplied)-set(graph)
    if unknown:raise ValueError(f'Metadata references undefined skills: {unknown}')
    registry=[]
    for fn in tree.body:
        source=ast.get_source_segment(code,fn)
        registry.append(dict(name=fn.name,id=fn.name+'@'+hashlib.sha256(source.encode()).hexdigest()[:12],
            code='library.py',description=supplied.get(fn.name,{}).get('description',ast.get_docstring(fn) or fn.name),
            inputs=supplied.get(fn.name,{}).get('inputs',[a.arg for a in fn.args.args[1:]]),
            outputs=supplied.get(fn.name,{}).get('outputs','execution summary; independently scored'),
            preconditions=supplied.get(fn.name,{}).get('preconditions',[]),
            skill_dependencies=sorted(graph[fn.name]),primitive_dependencies=sorted(primitives[fn.name]),status='candidate'))
    data={n:Path(p).read_bytes() for n,p in deps.items()}
    data.update({'library.py':code.encode(),'registry.json':json.dumps({'skills':registry},sort_keys=True,indent=2).encode(),
                 'config.json':json.dumps(config,sort_keys=True,indent=2).encode()})
    digest=hashlib.sha256(b''.join(n.encode()+b'\0'+v for n,v in sorted(data.items()))).hexdigest()
    path=Path(root)/f'{label}_{digest[:12]}';path.mkdir(parents=True,exist_ok=False)
    for n,body in data.items():
        target=path/n;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
    (path/'manifest.json').write_text(json.dumps(dict(snapshot_id=path.name,content_sha256=digest,parent_snapshot=parent,
        skill_count=len(registry),files={n:hashlib.sha256(v).hexdigest() for n,v in data.items()}),indent=2))
    for p in path.rglob('*'):
        if p.is_file():p.chmod(0o444)
    path.chmod(0o555);verify(path);return path
