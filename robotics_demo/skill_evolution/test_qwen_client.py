"""Offline checks: no real credentials, network calls or provider usage."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from qwen_client import Qwen


class Response:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self):
        return json.dumps(dict(model='qwen4-max',id='offline-test',usage={'prompt_tokens':10,'completion_tokens':20},
            choices=[dict(finish_reason='stop',message={'content':'{"ok":true}',
                                                       'reasoning_content':'PRIVATE_REASONING_SHOULD_NOT_BE_SAVED'})])).encode()


class QwenClientTests(unittest.TestCase):
    def client(self,path):
        q=Qwen.__new__(Qwen);q.run=path;q.max_calls=1;q.budget=.1
        q.config={'budget_usd':1.};q.profile={'base_url':'https://dashscope-intl.aliyuncs.com/compatible-mode/v1'}
        q.ledger=path/'common.jsonl';q.ledger.write_text('')
        q.key='TEST_CREDENTIAL_NOT_REAL';return q

    def test_xhigh_requested_reasoning_and_secret_not_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);q=self.client(p)
            with patch('urllib.request.urlopen',return_value=Response()) as network:
                self.assertEqual(q.call([{'role':'user','content':'offline fixture'}],'offline',max_tokens=100),{'ok':True})
            body=json.loads(network.call_args.args[0].data)
            self.assertEqual(body['reasoning_effort'],'xhigh')
            self.assertTrue(body['enable_thinking'])
            saved=''.join(f.read_text() for f in p.iterdir())
            self.assertNotIn(q.key,saved);self.assertNotIn('PRIVATE_REASONING_SHOULD_NOT_BE_SAVED',saved)
            with patch('urllib.request.urlopen') as network:
                with self.assertRaises(RuntimeError):q.call([{'role':'user','content':'no'}],'over-budget')
                network.assert_not_called()

    def test_timeout_redacts_credential_and_preserves_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);q=self.client(p)
            with patch('urllib.request.urlopen',side_effect=TimeoutError(q.key)):
                with self.assertRaises(RuntimeError):q.call([{'role':'user','content':'offline'}],'timeout',max_tokens=100)
            record=json.loads(next(p.glob('api_*.json')).read_text())
            self.assertEqual(record['status'],'failed');self.assertGreater(record['reservation_usd'],0)
            self.assertNotIn(q.key,record['error'])


if __name__=='__main__':unittest.main()
