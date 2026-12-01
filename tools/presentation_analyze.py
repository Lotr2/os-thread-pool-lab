"""Aggregate only valid native runs; preserve request-level data and run-level uncertainty."""
import argparse
import csv
import json
import math
import pathlib
import random
import statistics
from collections import defaultdict
from presentation_collect import write_csv, MODES

METRICS=['throughput_rps','sustained_rps','latency_p50_ms','latency_p95_ms','scheduled_p95_ms',
         'admission_p95_ms','admission_max_ms','queue_p95_ms','startup_p95_ms','cpu_per_1000',
         'cpu_core_equivalents','peak_rss_bytes','created_threads','peak_live_threads','pool_startup_ms',
         'failed_checks_per_second','unnecessary_per_1000','signals_per_1000','active_workers',
         'admission_workers','residual_workers','peak_backlog','actual_offered_rps',
         'arrival_lateness_p95_ms','drain_ms','max_active_operations','mean_poll_elapsed_ms']

def percentile(v,q):
    v=sorted(v)
    return v[int(q*(len(v)-1))] if v else None

def union_length(intervals):
    intervals=sorted(intervals);total=0;end=-1
    for a,b in intervals:
        if b<=end:continue
        total+=b-max(a,end);end=b
    return total

def derive(folder,record):
    cfg=record['config'];m=dict(record['metrics']);rows=[]
    with (folder/'requests.csv').open() as f:
        for row in csv.DictReader(f):rows.append({k:float(v) for k,v in row.items()})
    n=len(rows);wall=m['elapsed_ms'];timeline=[];perfile=[]
    for r in rows:timeline.extend([(r['arrival_ms'],1),(r['dequeued_ms'],-1)])
    depth=peak=0
    for _,delta in sorted(timeline,key=lambda x:(x[0],-x[1])):depth+=delta;peak=max(peak,depth)
    arrival_start=min((r['arrival_ms'] for r in rows),default=0);arrival_end=max((r['arrival_ms'] for r in rows),default=0)
    window=arrival_end-arrival_start
    m.update(sustained_rps=sum(arrival_start<=r['finished_ms']<=arrival_end for r in rows)*1000/window if window>0 else None,
             actual_offered_rps=(n-1)*1000/window if n>1 and window>0 else None,
             scheduled_p95_ms=percentile([r['finished_ms']-r['scheduled_ms'] for r in rows],.95),
             admission_p95_ms=percentile([r['admission_ms'] for r in rows],.95),admission_max_ms=max((r['admission_ms'] for r in rows),default=None),
             queue_p95_ms=percentile([r['queue_ms'] for r in rows],.95) if cfg['strategy']!='A' else None,
             startup_p95_ms=percentile([r['queue_ms'] for r in rows],.95) if cfg['strategy']=='A' else None,
             cpu_per_1000=m['cpu_seconds']*1000/n if n else None,
             failed_checks_per_second=m['failed_checks']*1000/wall,
             unnecessary_per_1000=m['unnecessary_wakes']*1000/n if n else None,
             signals_per_1000=m['signals']*1000/n if n else None,
             active_workers=sum(r['operation_ms'] for r in rows)/wall,
             admission_workers=sum(r['admission_ms'] for r in rows)/wall,
             peak_backlog=peak if cfg['strategy']!='A' else None,
             arrival_lateness_p95_ms=percentile([r['arrival_lateness_ms'] for r in rows],.95),
             drain_ms=max((r['finished_ms'] for r in rows),default=0)-arrival_end if n else 0,
             actual_hot_fraction=sum(r['file']==0 for r in rows)/n if n else None)
    m['residual_workers']=max(0,cfg['workers']-m['active_workers']-m['admission_workers']) if cfg['strategy']!='A' else None
    for file in range(cfg['files']):
        selected=[r for r in rows if r['file']==file]
        perfile.append(dict(file=file,completed=len(selected),reads=sum(not r['write'] for r in selected),writes=sum(bool(r['write']) for r in selected),
                            reader_reserved_ms=union_length([(r['admitted_ms'],r['finished_ms']) for r in selected if not r['write']]),
                            writer_reserved_ms=sum(r['operation_ms'] for r in selected if r['write']),
                            admission_p95_ms=percentile([r['admission_ms'] for r in selected],.95),
                            admission_max_ms=max((r['admission_ms'] for r in selected),default=0)))
    return m,perfile

def bootstrap(values):
    if len(values)<5:return None,None
    rng=random.Random(42);n=len(values)
    samples=sorted(statistics.median(rng.choices(values,k=n)) for _ in range(2000))
    return percentile(samples,.025),percentile(samples,.975)

def analyze(root):
    plan=json.loads((root/'plan.json').read_text());runrows=[];failures=[];perfiles=[];groups=defaultdict(list)
    for case in plan['cases']:
        index=case['case']
        for repeat in range(plan['repeats']):
            folder=root/'raw'/f'case-{index:03d}-rep-{repeat}';path=folder/'record.json'
            if not path.exists():failures.append(dict(case=index,repeat=repeat,status='missing',reason='Not completed'));continue
            record=json.loads(path.read_text())
            if record['status']!='valid':failures.append(dict(case=index,repeat=repeat,status='failed',reason=record.get('reason','native failure')));continue
            m,files=derive(folder,record);groups[index].append(m)
            cfg=record['config']
            runrows.append(dict(case=index,repeat=repeat,seed=record['seed'],strategy=cfg['strategy'],experiments=';'.join(case['experiments']),
                                files=cfg['files'],workers=cfg['workers'],read=cfg['read'],concentration=cfg.get('concentration',0),rate=cfg['rate'],
                                pattern=cfg.get('pattern','steady'),requests=cfg['requests'],poll=cfg.get('poll',10),minimal=cfg.get('minimal',False),
                                path=record['path'],**m))
            for file in files:perfiles.append(dict(case=index,repeat=repeat,strategy=cfg['strategy'],**file))
    # DictWriter requires a common schema even when optional native fields evolve.
    keys=list(dict.fromkeys(k for r in runrows for k in r))
    write_csv(root/'runs.csv',[{k:r.get(k) for k in keys} for r in runrows]);write_csv(root/'per-file.csv',perfiles)
    summary=[]
    for case in plan['cases']:
        i=case['case'];cfg=case['config']
        for metric in METRICS:
            values=[m[metric] for m in groups[i] if m.get(metric) is not None]
            low,high=bootstrap(values)
            summary.append(dict(case=i,experiments=';'.join(case['experiments']),strategy=cfg['strategy'],files=cfg['files'],workers=cfg['workers'],read=cfg['read'],
                                concentration=cfg.get('concentration',0),rate=cfg['rate'],pattern=cfg.get('pattern','steady'),poll=cfg.get('poll',10),minimal=cfg.get('minimal',False),
                                metric=metric,n=len(values),median=statistics.median(values) if values else None,q1=percentile(values,.25),q3=percentile(values,.75),ci95_low=low,ci95_high=high))
    write_csv(root/'summary.csv',summary)
    if failures:write_csv(root/'failed-skipped.csv',failures)
    else:(root/'failed-skipped.csv').write_text('case,repeat,status,reason\n')
    # Matched absolute deltas: D1 and D2 minus D3, fixed seed/configuration.
    lookup={json.dumps({k:v for k,v in c['config'].items() if k!='strategy'},sort_keys=True):{} for c in plan['cases']}
    for c in plan['cases']:lookup[json.dumps({k:v for k,v in c['config'].items() if k!='strategy'},sort_keys=True)][c['config']['strategy']]=c['case']
    byrun={(r['case'],r['repeat']):r for r in runrows};deltas=[]
    for matching in lookup.values():
        if 'D3' not in matching:continue
        for other in ['D1','D2','B','C','A']:
            if other not in matching:continue
            for metric in ['throughput_rps','latency_p95_ms','cpu_per_1000','unnecessary_per_1000']:
                values=[]
                for repeat in range(plan['repeats']):
                    a=byrun.get((matching[other],repeat));b=byrun.get((matching['D3'],repeat))
                    if a and b and a.get(metric) is not None and b.get(metric) is not None:values.append(a[metric]-b[metric])
                if values:
                    lo,hi=bootstrap(values);deltas.append(dict(case=matching[other],reference_case=matching['D3'],contrast=other+' minus D3',metric=metric,n=len(values),median_delta=statistics.median(values),ci95_low=lo,ci95_high=hi))
    write_csv(root/'matched-deltas.csv',deltas)
    (root/'analysis-status.json').write_text(json.dumps(dict(valid=len(runrows),failed_or_missing=len(failures),configurations=len(groups),complete_five_repetition_configurations=sum(len(v)==5 for v in groups.values())),indent=2))
    print('ANALYSIS',len(runrows),'valid runs;',len(failures),'failed/missing;',len(groups),'configurations')
    return plan,runrows,summary

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args();analyze(pathlib.Path(a.root).resolve())
