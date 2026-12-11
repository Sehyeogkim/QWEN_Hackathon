import tempfile
from pathlib import Path
import unittest
from runtime import validate_skill,run_program,freeze,verify_snapshot


GOOD='def pick_place_can(p, object_name, receptacle_name):\n    return p.observe()\n'


class RuntimeTests(unittest.TestCase):
    def test_skill_capability_boundary(self):
        validate_skill(GOOD)
        for code in ['import os',GOOD.replace('p.observe()','p._env'),
                     GOOD.replace('p.observe()','open("x")'),
                     GOOD.replace('return p.observe()','while True: pass'),
                     GOOD.replace('p.observe()','[0.3,0.1,0.2]')]:
            with self.assertRaises((ValueError,SyntaxError)):validate_skill(code)

    def test_frozen_program_cannot_create_new_skill_or_use_primitive(self):
        fn=lambda p,*a,**k:a
        self.assertEqual(run_program('pick_place_can("can","basket")',{'pick_place_can':fn},None)[0]['args'],['can','basket'])
        for code in ['p.move_to([0,0,0])','def x(): pass','pick_place_can(open("x"))']:
            with self.assertRaises((ValueError,SyntaxError)):run_program(code,{'pick_place_can':fn},None)

    def test_snapshot_dependency_tamper_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);source=p/'dependency.py';source.write_text('FIXED=1\n')
            snapshot=freeze(p/'snapshots',1,GOOD,{'description':'test'}, {'horizon':520},{'dependency.py':source})
            verify_snapshot(snapshot)
            target=snapshot/'dependency.py';target.chmod(0o644);target.write_text('FIXED=2\n')
            with self.assertRaises(ValueError):verify_snapshot(snapshot)
            for q in snapshot.rglob('*'):q.chmod(0o755 if q.is_dir() else 0o644)
            snapshot.chmod(0o755)


if __name__=='__main__':unittest.main()
