"""Offline cache/provenance checks; no provider or SSH traffic."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
import vision_box as V


class FakeQwen:
    count=0
    def __init__(self,*args):pass
    def call(self,*args,**kwargs):
        FakeQwen.count+=1
        self.last_record={'response_id':'fixture-provider-request','response_model':'qwen4-max',
            'request':{'reasoning_effort':'xhigh'},'usage':{'prompt_tokens':1,'completion_tokens':2}}
        return {'found':True,'box_px':[0,0,1,1],'confidence':.9}


class VisionCacheTests(unittest.TestCase):
    def test_cache_key_tracks_model_prompt_effort_and_output_budget(self):
        rgb=np.zeros((2,2,3),np.uint8);original=V.key_for('milk',rgb)
        for name,value in [('MODEL','different-model'),('EFFORT','high'),('MAX_TOKENS',999),('PROMPT','changed prompt')]:
            with patch.object(V,name,value):self.assertNotEqual(V.key_for('milk',rgb),original)
        self.assertNotEqual(V.key_for('butter',rgb),original)
        rgb[0,0,0]=1;self.assertNotEqual(V.key_for('milk',rgb),original)

    def test_hit_preserves_original_provider_and_attests_current_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);image=root/'rgb.png';rgb=np.zeros((2,2,3),np.uint8);Image.fromarray(rgb).save(image)
            FakeQwen.count=0
            with patch.object(V,'RUN',root),patch.object(V,'Qwen',FakeQwen),\
                 patch.object(V,'verify_local',return_value={'snapshot_id':'first','manifest_sha256':'aaa'}):
                first=V.local_box('milk',image,V.key_for('milk',rgb))
            with patch.object(V,'RUN',root),patch.object(V,'Qwen',FakeQwen),\
                 patch.object(V,'verify_local',return_value={'snapshot_id':'second','manifest_sha256':'bbb'}):
                second=V.local_box('milk',image,V.key_for('milk',rgb))
            self.assertFalse(first['cache_hit']);self.assertTrue(second['cache_hit'])
            self.assertEqual(FakeQwen.count,1)
            self.assertEqual(second['original_provider']['response_id'],'fixture-provider-request')
            self.assertEqual(second['origin_snapshot']['snapshot_id'],'first')
            self.assertEqual(second['execution']['snapshot_id'],'second')


if __name__=='__main__':unittest.main()
