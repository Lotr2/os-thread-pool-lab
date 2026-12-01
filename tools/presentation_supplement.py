"""Small observed traces for G04 and controlled FIFO/fairness diagnostics."""
import argparse
import csv
import json
import pathlib
import subprocess
import threading
import time
from presentation_collect import trace, MODES, digest, stamp
from common import ROOT, EXE

def sampled(root):
    for strategy in ['B','C','D3']:
        folder=root/'raw'/f'sampled-{strategy}';folder.mkdir(parents=True,exist_ok=True)
        if (folder/'samples.json').exists():continue
        cfg=dict(strategy=strategy,files=3,workers=8,read=50,rate=1000,requests=2400,bytes=4096,pattern='burst',concentration=0)
        trace(folder/'trace.csv',cfg,901)
        mode,gran=MODES[strategy]
        args=[str(EXE),'--live','--mode',mode,'--granularity',gran,'--trace',str(folder/'trace.csv'),'--out',str(folder)]
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=(folder/'stderr.log').open('w'),text=True)
        watchdog=threading.Timer(30,proc.kill);watchdog.start();samples=[];stopped=False;final=None
        try:
            with (folder/'stdout.log').open('w') as log:
                for line in proc.stdout:
                    log.write(line)
                    payload=json.loads(line)
                    if 'final' in payload:final=payload['final'];continue
                    samples.append(payload)
                    if not stopped and payload['metrics']['completed']==cfg['requests']:
                        proc.stdin.write('stop\n');proc.stdin.flush();stopped=True
            code=proc.wait(timeout=5)
        finally:watchdog.cancel()
        if code or not final or final['errors'] or final['completed']!=cfg['requests']:raise RuntimeError('Sampled trace failed: '+strategy)
        (folder/'samples.json').write_text(json.dumps(samples))
        (folder/'record.json').write_text(json.dumps(dict(kind='sampled; observer overhead present',status='valid',config=cfg,command=args,trace_sha256=digest(folder/'trace.csv'),finished=stamp()),indent=2))
        print('PASS sampled',strategy,len(samples),'observations',flush=True)

def fairness(root):
    for strategy in ['B','C','D3']:
        folder=root/'raw'/f'fairness-{strategy}';folder.mkdir(parents=True,exist_ok=True)
        if (folder/'record.json').exists():continue
        # First writer holds access; six writers queue before four late readers.
        rows=[(1,0,1,0)]+[(i,0,1,2) for i in range(2,8)]+[(i,0,0,15) for i in range(8,12)]
        with (folder/'trace.csv').open('w',newline='') as f:
            w=csv.writer(f);w.writerow(['id','file','write','scheduled_ms']);w.writerows(rows)
        mode,gran=MODES[strategy]
        args=[str(EXE),'--mode',mode,'--granularity',gran,'--workers','16','--files','3','--service','100','--events','--trace',str(folder/'trace.csv'),'--out',str(folder)]
        result=subprocess.run(args,capture_output=True,text=True,timeout=20)
        (folder/'stdout.log').write_text(result.stdout);(folder/'stderr.log').write_text(result.stderr)
        summary=json.loads((folder/'summary.json').read_text()) if (folder/'summary.json').exists() else {}
        if result.returncode or summary.get('errors') or summary.get('completed')!=11:raise RuntimeError('Fairness trace failed: '+strategy)
        with (folder/'requests.csv').open() as f:data=list(csv.DictReader(f))
        writers=[r for r in data if r['write']=='1'];readers=[r for r in data if r['write']=='0']
        # Admission, not completion order. Every late reader waits behind writers.
        assert min(float(r['admitted_ms']) for r in readers)>=max(float(r['admitted_ms']) for r in writers)
        fifo=None
        if strategy=='D3':
            with (folder/'events.csv').open() as f:events=list(csv.DictReader(f))
            enqueue=[int(e['request']) for e in events if e['kind']=='enqueue' and e['condition']=='write_0']
            admitted=[int(e['request']) for e in events if e['kind']=='reserve' and int(e['request']) in enqueue]
            first_release=next(float(e['at_ms']) for e in events if e['kind']=='release' and e['request']=='1')
            assert len(enqueue)==6 and all(float(e['at_ms'])<first_release for e in events if e['kind']=='enqueue' and e['condition']=='write_0'), 'All six writers must actually queue before first release'
            assert admitted==enqueue,'Explicit FIFO condition reservation failed'
            fifo=dict(enqueue=enqueue,admitted=admitted)
        (folder/'record.json').write_text(json.dumps(dict(kind='focused synthetic100ms; combined notification/policy comparison',status='valid',command=args,trace_sha256=digest(folder/'trace.csv'),writer_preference_check=True,fifo_check=fifo,summary=summary,finished=stamp()),indent=2))
        print('PASS fairness',strategy,'late readers delayed; FIFO' if fifo else 'late readers delayed',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args();root=pathlib.Path(a.root).resolve();sampled(root);fairness(root)
