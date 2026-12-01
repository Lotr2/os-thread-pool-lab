"""Checkpointed presentation study. One subprocess at a time; retained failures."""
import argparse
import csv
import datetime as dt
import hashlib
import itertools
import json
import math
import os
import pathlib
import random
import statistics
import subprocess
import time
from common import ROOT, EXE, environment

MODES={'A':('thread','operation'),'B':('busy','operation'),'C':('poll','operation'),
       'D1':('cv','global'),'D2':('cv','file'),'D3':('cv','operation')}

def stamp():return dt.datetime.now(dt.timezone.utc).isoformat()
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write_csv(path,rows):
    if not rows:return
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def trace(path,cfg,seed):
    rng=random.Random(seed);n=cfg['requests'];ops=[0]*round(n*cfg['read']/100);ops += [1]*(n-len(ops));rng.shuffle(ops)
    # Independent target stream preserves operations/arrival times across target variants.
    targets=random.Random(seed+90000);rows=[]
    for i,op in enumerate(ops):
        concentration=cfg.get('concentration',0)
        target=0 if concentration==100 or (concentration and targets.random()<concentration/100) else targets.randrange(cfg['files'])
        at=(i//12*12 if cfg.get('pattern','steady')=='burst' else i)*1000/cfg['rate']
        rows.append(dict(id=i+1,file=target,write=op,scheduled_ms=round(at,6)))
    write_csv(path,rows or [dict(id='',file='',write='',scheduled_ms='')])
    if not n:path.write_text('id,file,write,scheduled_ms\n')
    return rows

def execute(folder,cfg,seed,kind='measured',repeat=0):
    folder.mkdir(parents=True,exist_ok=True);done=folder/'record.json'
    if done.exists():return json.loads(done.read_text())
    requests=trace(folder/'trace.csv',cfg,seed)
    mode,gran=MODES[cfg['strategy']]
    args=[str(EXE),'--mode',mode,'--granularity',gran,'--trace',str(folder/'trace.csv'),'--out',str(folder),
          '--files',str(cfg['files']),'--workers',str(cfg['workers']),'--bytes',str(cfg['bytes']),
          '--poll',str(cfg.get('poll',10)),'--duration',str(cfg.get('duration',0))]
    if cfg.get('events'):args+=['--events']
    if cfg.get('minimal'):args+=['--minimal']
    if cfg.get('service'):args+=['--service',str(cfg['service'])]
    record=dict(started=stamp(),kind=kind,repeat=repeat,seed=seed,config=cfg,command=args,
                trace_sha256=digest(folder/'trace.csv'),status='running',path=str(folder.relative_to(ROOT)))
    (folder/'command.json').write_text(json.dumps(record,indent=2))
    try:
        result=subprocess.run(args,capture_output=True,text=True,timeout=45)
        (folder/'stdout.log').write_text(result.stdout);(folder/'stderr.log').write_text(result.stderr)
        record['exit_code']=result.returncode
        if result.returncode:raise RuntimeError('Nonzero native exit; see logs')
        metrics=json.loads((folder/'summary.json').read_text())
        if metrics['errors'] or metrics['rejected'] or metrics['completed']!=cfg['requests']:raise RuntimeError('Invalid native result')
        record.update(metrics=metrics,status='valid')
    except (subprocess.TimeoutExpired,RuntimeError) as exc:
        record.update(status='failed',reason=str(exc))
    record['finished']=stamp();done.write_text(json.dumps(record,indent=2));return record

def extended_environment():
    info=environment();info['captured_at']=stamp();info['repository_commit']=None
    git=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True)
    if git.returncode==0:info['repository_commit']=git.stdout.strip()
    info['source_sha256']={str(p.relative_to(ROOT)):digest(p) for p in [ROOT/'src/main.cpp',ROOT/'src/monitor.hpp',EXE]}
    info['affinity']='Inherited; unchanged';info['power_configuration']='Unchanged; unavailable';info['RAM_bytes']=None
    info['P_E_core_topology']='Unavailable; no topology attribution'
    if os.name=='nt':
        import ctypes,struct
        size=ctypes.c_ulong(0);kernel=ctypes.windll.kernel32
        kernel.GetLogicalProcessorInformationEx(0,None,ctypes.byref(size))
        buf=ctypes.create_string_buffer(size.value)
        if kernel.GetLogicalProcessorInformationEx(0,buf,ctypes.byref(size)):
            count=0;pos=0
            while pos<size.value:
                relation,length=struct.unpack_from('II',buf.raw,pos)
                if not length:break
                count+=relation==0;pos+=length
            info['physical_cores']=count;info['physical_core_source']='GetLogicalProcessorInformationEx(RelationProcessorCore)'
        try:
            cpu=subprocess.check_output(['reg','query',r'HKLM\HARDWARE\DESCRIPTION\System\CentralProcessor\0','/v','ProcessorNameString'],text=True)
            info['cpu_model']=cpu.strip().split('REG_SZ')[-1].strip()
        except subprocess.SubprocessError:pass
        power=subprocess.run(['powercfg','/getactivescheme'],capture_output=True,text=True)
        if power.returncode==0:info['power_configuration']=power.stdout.strip()
        fs=subprocess.run(['fsutil','fsinfo','volumeinfo','D:'],capture_output=True,text=True)
        if fs.returncode==0:info['filesystem_query']=fs.stdout.strip()
    return info

def pilot(root):
    raw=root/'raw';raw.mkdir(parents=True,exist_ok=True)
    subprocess.run(['python',str(ROOT/'tools/test.py')],stdout=(root/'correctness.log').open('w'),stderr=subprocess.STDOUT,check=True,timeout=120)
    (root/'machine.json').write_text(json.dumps(extended_environment(),indent=2))
    data=[]
    for size in [4096,65536]:
        for repeat in range(3):
            cfg=dict(strategy='D3',files=3,workers=8,requests=2400,read=50,rate=100000,bytes=size)
            record=execute(raw/f'pilot-{size}-{repeat}',cfg,100+repeat,'pilot',repeat);data.append(record)
            print('Pilot',size,repeat,record['status'],record.get('metrics',{}).get('throughput_rps'),flush=True)
    valid=[r for r in data if r['status']=='valid' and r['config']['bytes']==4096]
    if len(valid)!=3:raise RuntimeError('Pilot failed; inspect saved logs')
    capacity=statistics.median(r['metrics']['throughput_rps'] for r in valid)
    rates=[max(50,round(capacity*f/10)*10) for f in [.25,.75,1.10]]
    result=dict(reference_capacity_rps=capacity,rates=rates,reference='D3, W8 N3, balanced uniform, 4096 bytes; saturated finite drain; 3 pilot repetitions',records=data)
    (root/'pilot.json').write_text(json.dumps(result,indent=2));return result

def matrix(p):
    rates=p['rates'];high=rates[-1]
    base=dict(files=3,workers=8,read=50,rate=rates[1],bytes=4096,requests=max(1000,round(rates[1]*1.2)),pattern='steady',concentration=0)
    configs={}
    def add(experiment,**changes):
        cfg=dict(base,**changes);key=json.dumps(cfg,sort_keys=True)
        if key not in configs:configs[key]=dict(config=cfg,experiments=[])
        if experiment not in configs[key]['experiments']:configs[key]['experiments'].append(experiment)
    # E0/E1 matched rates/patterns. Same finite request count within steady/burst pair.
    for strategy,rate,pattern in itertools.product(['A','B','C','D3'],rates,['steady','burst']):
        add('E0/E1',strategy=strategy,rate=rate,pattern=pattern,requests=max(1000,round(rate*1.2)))
    for strategy in ['A','B','C','D3']:
        add('idle',strategy=strategy,requests=0,rate=1,duration=20000)
        add('sparse',strategy=strategy,requests=20,rate=5)
    for interval in [1,5,10,50]:add('E1-poll',strategy='C',poll=interval)
    # All required W values; main 90/10/50 mix interaction, pure diagnostics at W8.
    for strategy,workers,read in itertools.product(['B','C','D3'],[1,2,4,8,16,32,64],[90,50,10]):
        add('E2',strategy=strategy,workers=workers,read=read,rate=high,requests=max(1000,round(high*.7)))
    for strategy,read in itertools.product(['B','C','D3'],[0,100]):add('E2-diagnostic',strategy=strategy,read=read,rate=high,requests=max(1000,round(high*.7)))
    for strategy,concentration,read in itertools.product(['B','C','D3'],[0,80,100],[90,50,10]):
        add('E3',strategy=strategy,concentration=concentration,read=read,rate=high,requests=max(1000,round(high*.7)))
    for strategy,files,workers,concentration in itertools.product(['D1','D2','D3'],[1,3,8,16,32],[8,32],[0,80]):
        add('E4',strategy=strategy,files=files,workers=workers,concentration=concentration,rate=rates[1],requests=max(1000,round(rates[1]*1.2)))
    for strategy,workers in itertools.product(['D1','D2','D3'],[8,32]):add('E4-write',strategy=strategy,workers=workers,read=10,concentration=80)
    for strategy in ['B','D3']:
        add('instrumentation',strategy=strategy,requests=max(1000,round(rates[1]*1.2)),minimal=True)
        add('instrumentation',strategy=strategy)
    return list(configs.values())

def full(root,p,repeats=5):
    identity=json.loads((root/'machine.json').read_text())['source_sha256']
    if any(digest(ROOT/path)!=sha for path,sha in identity.items()):raise RuntimeError('Source/binary changed since pilot; use a new run set')
    cases=matrix(p);jobs=[]
    for index,case in enumerate(cases):
        case['case']=index
        jobs += [(index,repeat) for repeat in range(repeats)]
    plan=dict(created=stamp(),cases=cases,repeats=repeats,measured_runs=len(jobs),warmups=len(cases),timeout_seconds=45,
              estimated_minutes=round((sum(max(c['config'].get('duration',0)/1000,c['config']['requests']/c['config']['rate']) for c in cases)*repeats+len(cases)*.4)/60,1),
              safety='One native subprocess at a time; max 64 pooled workers; native cap512; 45s/run; at most100000 requests/run; no power/affinity changes')
    (root/'plan.json').write_text(json.dumps(plan,indent=2))
    print('PLAN',len(cases),'cases,',len(jobs),'measured runs,',len(cases),'short warmups, estimated',plan['estimated_minutes'],'minutes plus drain',flush=True)
    if os.environ.get('POOL_LAB_PLAN_ONLY'):return
    # Warm-ups use the same operations but fewer arrivals, and are excluded.
    for i,case in enumerate(cases):
        cfg=case['config'];warm=dict(cfg,requests=min(cfg['requests'],200),duration=0)
        execute(root/'raw'/f'warm-{i:03d}',warm,700,'warmup')
    random.Random(20261201).shuffle(jobs)
    for count,(i,repeat) in enumerate(jobs,1):
        cfg=cases[i]['config'];record=execute(root/'raw'/f'case-{i:03d}-rep-{repeat}',cfg,1000+repeat,repeat=repeat)
        record.update(case=i,experiments=cases[i]['experiments'])
        # Atomic-ish complete manifest rewrite is unnecessary; each per-run record
        # is authoritative and the append-only journal makes failures inspectable.
        with (root/'manifest.jsonl').open('a') as f:f.write(json.dumps(record)+'\n')
        metrics=record.get('metrics',{})
        print(f'{count}/{len(jobs)} case{i} rep{repeat} {cfg["strategy"]} {record["status"]} {metrics.get("throughput_rps",0):.0f}/s p95={metrics.get("latency_p95_ms",0):.2f}ms',flush=True)
        (root/'status.json').write_text(json.dumps(dict(completed=count,total=len(jobs),last=record['path'],updated=stamp())))
    demos(root)

def demos(root):
    for gran in ['global','file','operation']:
        for variant in ['readers','writer']:
            out=root/'raw'/f'demo-{gran}-{variant}';out.mkdir(parents=True,exist_ok=True)
            args=[str(EXE),'--staged',variant,'--granularity',gran,'--out',str(out)]
            result=subprocess.run(args,capture_output=True,text=True,timeout=20)
            (out/'command.json').write_text(json.dumps(args));(out/'stdout.log').write_text(result.stdout);(out/'stderr.log').write_text(result.stderr)
            if result.returncode:raise RuntimeError('Staged demo failed: '+str(out))
    # Focused fairness and head-of-line traces are recorded separately; synthetic
    # delay is deliberately used for visibility, never mixed into main timing.
    for strategy,workers,variant in itertools.product(['A','B','C','D3'],[2,4],['clustered','interleaved']):
        cfg=dict(strategy=strategy,files=3,workers=workers,read=0,requests=16,rate=100000,bytes=4096,service=10,events=True)
        out=root/'raw'/f'focused-{strategy}-{workers}-{variant}'
        record=execute(out,cfg,123,'focused')
        # Save a second paired trace with the deliberate sequence; this replaces
        # neither measured runs nor their original records.
        ordered=root/'raw'/f'ordered-{strategy}-{workers}-{variant}';ordered.mkdir(parents=True,exist_ok=True)
        targets=[0]*8+[1,2]*4 if variant=='clustered' else [0,1,0,2]*4
        with (ordered/'trace.csv').open('w',newline='') as f:
            w=csv.writer(f);w.writerow(['id','file','write','scheduled_ms']);w.writerows((i+1,target,1,0) for i,target in enumerate(targets))
        mode,gran=MODES[strategy];args=[str(EXE),'--mode',mode,'--granularity',gran,'--workers',str(workers),'--files','3','--service','10','--events','--trace',str(ordered/'trace.csv'),'--out',str(ordered)]
        result=subprocess.run(args,capture_output=True,text=True,timeout=20)
        (ordered/'command.json').write_text(json.dumps(args));(ordered/'stdout.log').write_text(result.stdout);(ordered/'stderr.log').write_text(result.stderr)
        if result.returncode:raise RuntimeError('Focused trace failed')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root');parser.add_argument('--phase',choices=['pilot','plan','full','demos'],default='pilot');parser.add_argument('--repeats',type=int,default=5);a=parser.parse_args()
    root=pathlib.Path(a.root).resolve() if a.root else ROOT/'results/presentation'/dt.datetime.now().strftime('run-%Y%m%d-%H%M%S')
    root.mkdir(parents=True,exist_ok=True);print('RUN SET',root,flush=True)
    if a.phase=='pilot':pilot(root)
    elif a.phase=='demos':demos(root)
    else:
        p=json.loads((root/'pilot.json').read_text())
        if a.phase=='plan':os.environ['POOL_LAB_PLAN_ONLY']='1'
        full(root,p,a.repeats)
