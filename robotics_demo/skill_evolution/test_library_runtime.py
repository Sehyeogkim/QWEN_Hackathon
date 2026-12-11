import tempfile
import unittest
from pathlib import Path
from library_runtime import inspect_library,load_library,execute_program,freeze_library,verify

CODE='''def read_pose(p):
    return p.observe()

def choose_pose(p, object_name):
    pose = read_pose(p)
    return {"object": object_name, "pose": pose}
'''


class LibraryTests(unittest.TestCase):
    def test_arbitrary_multiple_skill_names_and_dependency(self):
        _,deps,_=inspect_library(CODE)
        self.assertEqual(deps['choose_pose'],{'read_pose'})
        class Port:
            def observe(self):return {'position':[1,2,3]}
        library=load_library(CODE)
        result=execute_program('choose_pose("milk")',library,Port())
        self.assertEqual(result[0]['result']['object'],'milk')
        self.assertEqual([r['skill'] for r in library.trace],['choose_pose','read_pose'])

    def test_cycles_private_access_and_frozen_new_code_rejected(self):
        for code in ['def x(p):\n    return x(p)\n',CODE.replace('p.observe()','p._env')]:
            with self.assertRaises(ValueError):inspect_library(code)
        with self.assertRaises(ValueError):execute_program('def new_skill(p): pass',load_library(CODE),None)

    def test_entire_library_is_frozen_and_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);dep=d/'dep.py';dep.write_text('fixed=1')
            snap=freeze_library(d/'snap','v1',CODE,[],{'horizon':280},{'dep.py':dep})
            self.assertEqual(verify(snap)['skill_count'],2)
            file=snap/'library.py';file.chmod(0o644);file.write_text(CODE+'\n')
            with self.assertRaises(ValueError):verify(snap)
            snap.chmod(0o755)
            for f in snap.iterdir():f.chmod(0o644)


if __name__=='__main__':unittest.main()
