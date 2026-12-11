"""Bounded Qwen4-Max thinking-xhigh client. Never stores credentials or reasoning text."""
from __future__ import annotations
import argparse
import fcntl
import json
import os
from pathlib import Path
import time
import uuid
import urllib.error
import urllib.request

PRICE_SOURCE = "https://www.alibabacloud.com/help/en/model-studio/qwen4-max"


def json_object(text):
    text=text.strip()
    if text.startswith('```'):
        text=text.split('\n',1)[1].rsplit('```',1)[0]
    value=json.loads(text)
    if not isinstance(value,dict): raise ValueError('Expected a JSON object')
    return value


class Qwen:
    def __init__(self, run_dir, max_calls=None, budget_usd=None):
        self.run=Path(run_dir); self.run.mkdir(parents=True,exist_ok=True)
        self.root=Path.home()/"project/Qwen_hackathon/prototype"
        self.config=json.loads((self.root/'llm_config.json').read_text())
        self.profile=self.config['profiles']['orchestrator_qwen4max_think']
        if self.profile['base_url'] != 'https://dashscope-intl.aliyuncs.com/compatible-mode/v1':
            raise RuntimeError('Configured endpoint changed; inspect before sending a credential')
        self.max_calls=max_calls; self.budget=self.config['budget_usd'] if budget_usd is None else min(budget_usd,self.config['budget_usd'])
        self.ledger=self.root/'runs/cost_ledger.jsonl'
        for line in Path(self.profile['env_file']).expanduser().read_text().splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k,v=line.split('=',1)
                if k.strip().removeprefix('export ')=='QWEN_API_KEY':
                    self.key=v.strip().strip('"').strip("'")
        if not getattr(self,'key',None): raise RuntimeError('Configured QWEN_API_KEY is empty')

    def call(self, messages, tag, max_tokens=10000):
        # All Air/Mini API requests route through this canonical Mini lock/ledger.
        with (self.ledger.parent/'cost_ledger.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            return self._call_locked(messages,tag,max_tokens)

    def _call_locked(self, messages, tag, max_tokens):
        records=[json.loads(p.read_text()) for p in sorted(self.run.glob('api_*.json')) if not p.name.endswith('.prompt.json')]
        spent=sum(r.get('estimated_cost_usd',r.get('reservation_usd',0)) for r in records)
        common=sum(float(json.loads(l).get('cost_usd',0)) for l in self.ledger.read_text().splitlines() if l.strip())
        # Bound text by UTF-8 bytes, add a conservative allowance per image and protocol overhead.
        text_bytes=0; images=0
        for m in messages:
            c=m['content']
            if isinstance(c,str): text_bytes+=len(c.encode())
            else:
                for part in c:
                    if part['type']=='text': text_bytes+=len(part['text'].encode())
                    else: images+=1
        reserve=((text_bytes+4096*images+2000)*1.5+max_tokens*4.5)/1e6
        reservation_path=self.ledger.parent/'skill_evolution_reservations.json'
        reservations=json.loads(reservation_path.read_text()) if reservation_path.exists() else {}
        held=sum(r['usd'] for r in reservations.values())
        if (self.max_calls is not None and len(records)>=self.max_calls) or spent+reserve>self.budget or common+held+reserve>self.config['budget_usd']:
            raise RuntimeError('Pilot call/cost limit or common experiment budget reached')
        reservation_id=uuid.uuid4().hex
        reservations[reservation_id]={'usd':reserve,'run':str(self.run),'tag':tag,'state':'inflight'}
        reservation_path.write_text(json.dumps(reservations,indent=2))
        options=dict(model='qwen4-max',enable_thinking=True,reasoning_effort='xhigh',
                     max_completion_tokens=max_tokens,
                     response_format={'type':'json_object'})
        path=self.run/f'api_{len(records)+1:02d}_{tag}.json'
        record=dict(tag=tag,status='started',endpoint=self.profile['base_url'],request=options,
                    reservation_usd=reserve,common_spent_before=common,price_source=PRICE_SOURCE,
                    input_usd_per_million=1.5,output_usd_per_million=4.5,
                    price_basis='published Singapore International list price; billed amount/credits unknown')
        path.write_text(json.dumps(record,indent=2))
        request=urllib.request.Request(self.profile['base_url']+'/chat/completions',
            data=json.dumps(dict(messages=messages,**options)).encode(),
            headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'})
        start=time.monotonic()
        try:
            with urllib.request.urlopen(request,timeout=300) as response:
                body=json.loads(response.read())
        except Exception as exc:
            detail=str(exc)
            if isinstance(exc,urllib.error.HTTPError): detail=exc.read().decode(errors='replace')[:1000]
            detail=detail.replace(self.key,'[REDACTED]')
            record.update(status='failed',error=detail,latency_s=time.monotonic()-start)
            path.write_text(json.dumps(record,indent=2))
            reservations[reservation_id]['state']='failed_billing_unknown'
            reservation_path.write_text(json.dumps(reservations,indent=2))
            raise RuntimeError(f'Qwen request failed; see sanitized {path.name}: {detail}') from None
        choice=body['choices'][0]; message=choice['message']; usage=body.get('usage',{})
        cost=(usage.get('prompt_tokens',0)*1.5+usage.get('completion_tokens',0)*4.5)/1e6
        record.update(status='completed',response_id=body.get('id'),response_model=body.get('model'),
            usage=usage,estimated_cost_usd=cost,provider_reported_cost_usd=usage.get('cost'),
            latency_s=round(time.monotonic()-start,3),finish_reason=choice.get('finish_reason'),
            content=message.get('content',''),reasoning_text_received=bool(message.get('reasoning_content')))
        path.write_text(json.dumps(record,indent=2,ensure_ascii=False))
        # Save prompts without duplicating the encoded images; the captured images are separate artifacts.
        prompt=[]
        for m in messages:
            c=m['content']
            if isinstance(c,list):
                c=[x if x['type']=='text' else {'type':'image_url','image_url':'[captured RGB artifact]'} for x in c]
            prompt.append(dict(role=m['role'],content=c))
        path.with_suffix('.prompt.json').write_text(json.dumps(prompt,indent=2,ensure_ascii=False))
        row=dict(ts=time.strftime('%H:%M:%S'),profile='skill_evolution_qwen4max_xhigh',model=body.get('model'),
                 tag=tag,sec=record['latency_s'],prompt_tokens=usage.get('prompt_tokens'),
                 completion_tokens=usage.get('completion_tokens'),
                 reasoning_tokens=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens'),
                 cost_usd=cost,cost_basis='list-price estimate; actual billing unknown',run=str(self.run))
        with self.ledger.open('a') as f: f.write(json.dumps(row)+'\n')
        del reservations[reservation_id]
        reservation_path.write_text(json.dumps(reservations,indent=2))
        self.last_record={k:record.get(k) for k in ['response_id','response_model','request','usage','estimated_cost_usd','finish_reason']}
        self.last_record['artifact']=str(path)
        if body.get('model')!='qwen4-max' or choice.get('finish_reason')!='stop':
            raise RuntimeError(f'Unexpected model or incomplete output: {record["response_model"]}, {record["finish_reason"]}')
        print(json.dumps({k:record[k] for k in ['tag','response_model','usage','estimated_cost_usd','latency_s','finish_reason']}),flush=True)
        return json_object(message['content'])


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);a=p.parse_args()
    q=Qwen(a.run)
    print(q.call([{'role':'user','content':'Return only JSON {"api_ok":true,"purpose":"robot skill pilot"}.'}],
                 'smoke',max_tokens=1200))
