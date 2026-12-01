"""Focused repeated experiments. No dashboard, observer thread, or event log."""
import argparse
import csv
import hashlib
import itertools
import json
import random
import statistics
from common import ROOT, make_trace, run, environment


def cases(preset):
    base=dict(files=3,workers=8,requests=240,read=50,rate=400,pattern='steady',target='uniform',service=0,bytes=4096,seed=42,poll=10)
    strategies=[('thread','operation'),('busy','operation'),('poll','operation')]+[('cv',g) for g in ['global','file','operation']]
    if preset in ('smoke','traffic'):
        for pattern, target, read, rate in ([('steady','uniform',50,300)] if preset=='smoke' else [('steady','uniform',90,20),('burst','uniform',90,20),('steady','hot',10,2000),('burst','hot',10,2000)]):
            for mode,granularity in strategies:
                yield dict(base,mode=mode,granularity=granularity,pattern=pattern,target=target,read=read,rate=rate)
    elif preset=='workers':
        for workers,read in itertools.product([1,2,4,8,16,32,64],[90,50,10]):
            yield dict(base,mode='cv',granularity='operation',workers=workers,read=read,rate=2000,requests=1000)
    elif preset=='granularity':
        for files,target,granularity in itertools.product([1,3,8,16,32],['uniform','hot'],['global','file','operation']):
            yield dict(base,mode='cv',granularity=granularity,files=files,target=target,workers=32,rate=2000,requests=1000)
    elif preset=='polling':
        for poll,rate in itertools.product([1,10,50],[10,2000]):
            yield dict(base,mode='poll',granularity='operation',poll=poll,rate=rate)
    elif preset=='idle':
        # Two requests 2 sec apart leave a long empty-queue interval for CPU comparison.
        for mode,granularity in strategies:
            yield dict(base,mode=mode,granularity=granularity,requests=2,rate=1)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preset',choices=['smoke','traffic','workers','granularity','polling','idle'],default='smoke');parser.add_argument('--repeats',type=int,default=3);parser.add_argument('--service',type=int,default=0);parser.add_argument('--out',default='results/smoke')
    args=parser.parse_args()
    if args.repeats<2:parser.error('Use at least two measured repeats.')
    output=ROOT/args.out;output.mkdir(parents=True,exist_ok=True)
    configs=list(cases(args.preset))
    for cfg in configs:cfg['service']=args.service
    (output/'configuration.json').write_text(json.dumps(dict(preset=args.preset,repeats=args.repeats,environment=environment(),cases=configs),indent=2))
    jobs=[];summaries=[]
    for index,cfg in enumerate(configs):
        trace=output/f'case-{index:03d}'/'trace.csv';make_trace(trace,**cfg)
        core={k:v for k,v in cfg.items() if k not in ['requests','read','rate','pattern','target','seed']}
        run(core,trace,trace.parent/'warmup')
        jobs.extend((index,r,cfg,core,trace) for r in range(args.repeats))
    random.Random(42).shuffle(jobs)
    for index,repeat,cfg,core,trace in jobs:
        summary=run(core,trace,trace.parent/f'run-{repeat}',timeout=180)
        summary.update(case=index,repeat=repeat,trace_sha256=hashlib.sha256(trace.read_bytes()).hexdigest(),**{k:v for k,v in cfg.items() if k not in ['mode','granularity']})
        summaries.append(summary)
        print(f'{len(summaries)}/{len(jobs)} case {index} {cfg["mode"]}/{cfg["granularity"]}: {summary["throughput_rps"]:.1f} req/s, p95 {summary["latency_p95_ms"]:.2f} ms',flush=True)
    with (output/'runs.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summaries[0]));writer.writeheader();writer.writerows(summaries)
    import graphs
    graphs.render(output)


if __name__=='__main__':main()
