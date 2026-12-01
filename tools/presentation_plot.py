"""Reproducible dependency-free SVG figures; librsvg exports 1800px PNGs."""
import argparse
import csv
import html
import json
import pathlib
import re
import shutil
import statistics
import subprocess
from collections import defaultdict
from presentation_collect import write_csv

COLORS={'A':'#645179','B':'#b44736','C':'#a56c00','D1':'#426fa0','D2':'#387c60','D3':'#066b70'}
esc=lambda x:html.escape(str(x))

def marker(x,y,color,label):
    key=label.split()[0]
    if key in ['B','D3']:return f'<rect x="{x-4}" y="{y-4}" width="8" height="8" fill="{color}"/>'
    if key in ['C','D2']:return f'<path d="M{x} {y-6}L{x+5} {y}L{x} {y+6}L{x-5} {y}Z" fill="{color}"/>'
    if key=='A':return f'<path d="M{x} {y-6}L{x+6} {y+5}H{x-6}Z" fill="{color}"/>'
    return f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>'

def load(path):
    rows=list(csv.DictReader(path.open(encoding='utf-8')))
    for r in rows:
        for k,v in list(r.items()):
            if v=='':r[k]=None
            elif k not in ['metric','experiments','strategy','pattern','path','mode','granularity','minimal']:
                try:r[k]=float(v)
                except ValueError:pass
    return rows

class Figures:
    def __init__(self,root):
        self.root=root;self.folder=root/'figures';self.folder.mkdir(exist_ok=True)
        self.tables=root/'chart-data';self.tables.mkdir(exist_ok=True)
        self.plan=json.loads((root/'plan.json').read_text());self.s=load(root/'summary.csv');self.runs=load(root/'runs.csv');self.catalog=[]
    def select(self,metric,**kwargs):
        experiment=kwargs.pop('experiment',None)
        return [r for r in self.s if r['metric']==metric and r['median'] is not None and r['minimal']=='False' and (experiment is None or experiment in r['experiments'].split(';')) and all(r.get(k)==v for k,v in kwargs.items())]
    def curves(self,metric,group='strategy',x='rate',**kwargs):
        curves=defaultdict(list)
        for r in self.select(metric,**kwargs):curves[str(r[group])].append((r[x],r))
        return dict(curves)
    def plot(self,name,title,panels,note,experiments):
        # Each panel: title, unit, curves, xlabel, optional identity/bound.
        cols=2 if len(panels)>1 else 1;rows=(len(panels)+cols-1)//cols;width=1800;height=130+rows*440
        svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38"><text x="45" y="40" font-size="27">{esc(name+" · "+title)}</text><text x="45" y="70" font-size="16">{esc(note)}</text>']
        data=[]
        for panel_index,p in enumerate(panels):
            ox=(panel_index%cols)*900;oy=100+(panel_index//cols)*440;left=ox+100;right=ox+800;top=oy+90;bottom=oy+340
            svg.append(f'<text x="{ox+45}" y="{oy+20}" font-size="21">{esc(p["title"])}</text>')
            points=[(name,x,r) for name,pts in p['curves'].items() for x,r in pts]
            if not points:
                svg.append(f'<text x="{left}" y="{top+80}" font-size="18">No valid measurements available.</text>');continue
            xs=sorted(set(x for _,x,_ in points));xmin=min(xs) if isinstance(xs[0],(int,float)) else 0
            ymax=max([r.get('q3') or r['median'] for _,_,r in points]+[p.get('bound',0)])*1.12
            if p.get('identity'):ymax=max(ymax,max(xs)*1.12)
            ymax=max(ymax,1e-6)
            ymax=p.get('y_max',ymax)
            numeric=isinstance(xs[0],(int,float)) and 'discrete' not in p['xlabel']
            xlow=p.get('x_min',xs[0]);xhigh=p.get('x_max',xs[-1])
            xpos=lambda x:left+((x-xlow)/(xhigh-xlow) if numeric and xhigh!=xlow else xs.index(x)/(len(xs)-1) if len(xs)>1 else .5)*(right-left)
            ypos=lambda y:bottom-y/ymax*(bottom-top)
            for value in p.get('y_ticks',[ymax*i/4 for i in range(5)]):
                y=ypos(value)
                svg.append(f'<path d="M{left} {y}H{right}" stroke="#dce4e7"/><text x="{left-12}" y="{y+5}" text-anchor="end" font-size="15">{value:.3g}</text>')
            ticks=xs if len(xs)<=10 and 'x_min' not in p else [xlow+(xhigh-xlow)*i/4 for i in range(5)]
            for x in ticks:svg.append(f'<text x="{xpos(x)}" y="{bottom+25}" text-anchor="middle" font-size="15">{esc(round(x,2) if isinstance(x,float) else x)}</text>')
            svg.append(f'<text x="{left}" y="{top-15}" font-size="14">{esc(p["unit"])}</text><text x="{(left+right)/2}" y="{bottom+58}" text-anchor="middle" font-size="16">{esc(p["xlabel"])}</text>')
            if p.get('identity'):
                label='dashed: equal ranks' if 'rank' in p['xlabel'] else 'dashed: offered = achieved'
                d=' '.join(('M' if i==0 else 'L')+f'{xpos(x)},{ypos(x)}' for i,x in enumerate(xs));svg.append(f'<path d="{d}" fill="none" stroke="#63747c" stroke-dasharray="6 5"/><text x="{right-175}" y="{top+25}" font-size="13">{label}</text>')
            if p.get('bound'):
                y=ypos(p['bound']);svg.append(f'<path d="M{left} {y}H{right}" stroke="#63747c" stroke-dasharray="6 5"/>')
            for j,(label,pts) in enumerate(sorted(p['curves'].items())):
                color=COLORS.get(label.split()[0],list(COLORS.values())[j%6]);pts=sorted(pts,key=lambda p:p[0]);d=[]
                if any(r.get('case') is not None for _,r in pts):
                    assert len(pts)==len({x for x,_ in pts}),f'Duplicate configuration points in {name}/{p["title"]}/{label}'
                # Separate points sharing x (different configurations) rather than
                # manufacturing a smoothed trend. Selection should make x unique.
                for k,(x,r) in enumerate(pts):
                    med=r['median'];q1=r.get('q1') if r.get('q1') is not None else med;q3=r.get('q3') if r.get('q3') is not None else med
                    if k and r.get('metric')=='observed_wait_CDF':d.append(f'H{xpos(x)}V{ypos(med)}')
                    else:d.append(('M' if k==0 else 'L')+f'{xpos(x)},{ypos(med)}')
                    svg.append(f'<path d="M{xpos(x)} {ypos(q1)}V{ypos(q3)} M{xpos(x)-5} {ypos(q1)}H{xpos(x)+5} M{xpos(x)-5} {ypos(q3)}H{xpos(x)+5}" stroke="{color}" stroke-width="2"/>'+marker(xpos(x),ypos(med),color,label))
                    data.append(dict(panel=p['title'],series=label,x=x,case=r.get('case'),metric=r.get('metric'),n=r.get('n'),median=med,q1=q1,q3=q3))
                dash='6 4' if 'read' in label or 'arrived' in label else {'B':'8 4','C':'2 4','D2':'10 3'}.get(label,'none')
                lx=left+j*700/max(1,len(p['curves']));ly=top-35
                svg.append(f'<path d="{" ".join(d)}" fill="none" stroke="{color}" stroke-width="2" stroke-dasharray="{dash}"/>'+marker(lx+5,ly-5,color,label)+f'<text x="{lx+18}" y="{ly}" fill="{color}" font-size="15">{esc(label)}</text>')
        svg.append(f'<text x="45" y="{height-15}" font-size="14" fill="#546873">A thread/request · B busy waiting · C periodic polling · D1 global · D2 per file · D3 per file + operation</text></g></svg>');path=self.folder/(name+'.svg');path.write_text(''.join(svg),encoding='utf-8')
        self.register(name,title,path,data,experiments,note)
    def register(self,name,title,path,data,experiments,note):
        descriptive=path.with_name(name+'-'+re.sub(r'[^a-z0-9]+','-',title.lower()).strip('-')+'.svg')
        if descriptive!=path:
            path.replace(descriptive);path=descriptive
        write_csv(self.tables/(name+'.csv'),data)
        converter=shutil.which('rsvg-convert')
        png=path.with_suffix('.png')
        if converter:subprocess.run([converter,'-w','1800','-o',str(png),str(path)],check=True,timeout=30)
        inputs={'G12-stacked':'G12-counts','G12-timeline':'G12-event-timeline','G17-timeline':'G17-request-timeline'}
        cases=sorted(set(int(r['case']) for r in data if r.get('case') is not None))
        raw_sources=[f'raw/case-{i:03d}-rep-*' for i in cases]
        if 'demo' in experiments:raw_sources=['raw/demo-*']
        elif experiments=='E5':raw_sources=['raw/fairness-*']
        elif experiments=='E6':raw_sources=['raw/ordered-*']
        elif 'sampled' in experiments:raw_sources=['raw/sampled-*']
        self.catalog.append(dict(id=name,title=title,svg=path.relative_to(self.root).as_posix(),png=png.relative_to(self.root).as_posix() if png.exists() else None,data='chart-data/'+inputs.get(name,name)+'.csv',experiments=experiments,note=note,cases=cases,raw_sources=raw_sources,plotting_code='tools/presentation_plot.py'))
    def scalar(self,metric,strategies,**kw):
        result={}
        for strategy in strategies:
            pts=self.select(metric,strategy=strategy,**kw)
            if pts:result[strategy]=[(strategy,pts[0])]
        return result

def panel(title,unit,curves,xlabel,**kw):return dict(title=title,unit=unit,curves=curves,xlabel=xlabel,**kw)

def figures(root):
    f=Figures(root);pilot=json.loads((root/'pilot.json').read_text());low,mid,high=pilot['rates'];common=dict(files=3,workers=8,read=50,concentration=0,pattern='steady')
    # This selector also uses request count in the case plan to distinguish E0
    # near-load runs from E2 short-load runs when offered rates coincide.
    def curves(metric,strategies,**kw):
        out=f.curves(metric,**kw)
        return {k:v for k,v in out.items() if k in strategies}
    e0=lambda metric:curves(metric,['A','D3'],experiment='E0/E1',**common)
    f.plot('G01','Thread creation and reuse',[panel('Threads created','count',e0('created_threads'),'offered requests / second'),panel('Peak live experiment threads','count',e0('peak_live_threads'),'offered requests / second'),panel('CPU cost','CPU seconds / 1,000 successful requests',e0('cpu_per_1000'),'offered requests / second'),panel('Peak working set','bytes',e0('peak_rss_bytes'),'offered requests / second')],'Real buffered file I/O · median / IQR across valid runs · cold start measured separately','E0')
    f.plot('G02','Latency and dispatch cost',[panel('P50 end-to-end latency','ms',e0('latency_p50_ms'),'offered requests / second'),panel('P95 end-to-end latency','ms',e0('latency_p95_ms'),'offered requests / second'),panel('A: thread startup / D3: pool queue','ms',{'A':e0('startup_p95_ms').get('A',[]),'D3':e0('queue_p95_ms').get('D3',[])},'offered requests / second'),panel('Pool thread creation phase','ms',{'D3':e0('pool_startup_ms').get('D3',[])},'offered requests / second')],'A has no pool task queue. Its acceptance-to-thread-start delay is retained as startup.','E0')
    idle=lambda m:f.scalar(m,['A','B','C','D3'],requests=0) if False else {s:[(s,r)] for s in ['A','B','C','D3'] for r in f.select(m,strategy=s,rate=1)[:1]}
    f.plot('G03','Twenty-second idle windows',[panel('Process CPU','core equivalents',idle('cpu_core_equivalents'),'strategy'),panel('Failed predicate checks','checks / second',idle('failed_checks_per_second'),'strategy'),panel('Peak process working set','bytes',idle('peak_rss_bytes'),'strategy')],'Five independent 20-second windows per strategy. A has no request worker threads while idle.','E1')
    # G04 is built from separate live sampled runs, never reused as headless timing.
    timeseries(f)
    f.plot('G05','Load and waiting strategy',[panel('Full-window completion throughput','requests / second',curves('throughput_rps',['A','B','C','D3'],experiment='E0/E1',**common),'offered requests / second',identity=True),panel('CPU cost','CPU seconds / 1,000 requests',curves('cpu_per_1000',['A','B','C','D3'],experiment='E0/E1',**common),'offered requests / second'),panel('P95 latency','ms',curves('latency_p95_ms',['A','B','C','D3'],experiment='E0/E1',**common),'offered requests / second'),panel('Peak pool backlog','queued requests',curves('peak_backlog',['B','C','D3'],experiment='E0/E1',**common),'offered requests / second')],'D3 pilot capacity sets common absolute offered rates; identity line identifies load-limited results.','E1')
    poll={}
    for r in f.select('latency_p95_ms',strategy='C',rate=mid,**common):poll.setdefault('C',[]).append((r['poll'],r))
    def pollmetric(metric):
        rows=f.select(metric,strategy='C',rate=mid,experiment='E1-poll',**common);return {'C':[(r['poll'],r) for r in rows]}
    f.plot('G06','Polling interval trade-off',[panel('CPU cost','CPU seconds / 1,000 requests',pollmetric('cpu_per_1000'),'requested polling interval / ms'),panel('P95 admission delay','ms',pollmetric('admission_p95_ms'),'requested polling interval / ms'),panel('Actual polling cycle','ms; sleep plus state-semaphore reacquisition',pollmetric('mean_poll_elapsed_ms'),'requested polling interval / ms'),panel('B and D3 reference points at same offered load','P95 end-to-end / ms',f.scalar('latency_p95_ms',['B','D3'],rate=mid,**common),'reference strategy')],'Integer-ms support: 1, 5, 10, 50 ms. No fabricated sub-millisecond timer measurements.','E1')
    def workers(metric,read):return curves(metric,['B','C','D3'],group='strategy',x='workers',files=3,read=read,concentration=0,rate=high,pattern='steady',experiment='E2')
    f.plot('G07','Worker count × read/write mix',[panel('90% reads: throughput','requests / second',workers('throughput_rps',90),'workers / discrete settings'),panel('10% reads: throughput','requests / second',workers('throughput_rps',10),'workers / discrete settings'),panel('90% reads: P95 latency','ms',workers('latency_p95_ms',90),'workers / discrete settings'),panel('10% reads: P95 latency','ms',workers('latency_p95_ms',10),'workers / discrete settings')],'N=3 · common overloaded offered rate · hardware: 4 physical / 8 logical cores, not guaranteed thresholds.','E2')
    f.plot('G08','CPU cost of more workers',[panel(str(read)+'% reads','CPU seconds / 1,000 requests',workers('cpu_per_1000',read),'workers / discrete settings') for read in [90,50,10]],'OS context-switch counters unavailable on Windows; no logical wake counts are substituted.','E2')
    occupancy={}
    for metric,label in [('active_workers','file reservation'),('admission_workers','file admission'),('residual_workers','task wait / startup residual')]:
        rows=f.select(metric,strategy='D3',files=3,read=10,concentration=0,rate=high,pattern='steady');occupancy[label]=[(r['workers'],r) for r in rows]
    f.plot('G09','Time-weighted logical pool occupancy',[panel('D3, 90% writes','average workers',occupancy,'workers / discrete settings'),panel('Write-only diagnostic at W=8','maximum concurrent operations',f.scalar('max_active_operations',['B','C','D3'],files=3,workers=8,read=0,rate=high,concentration=0,pattern='steady'),'strategy',bound=3)],'Occupancy is integrated from saved request intervals. Dashed N=3 bound applies only to writers.','E2')
    def concentration(metric,read=50):return curves(metric,['B','C','D3'],group='strategy',x='concentration',files=3,workers=8,read=read,rate=high,pattern='steady',experiment='E3')
    f.plot('G10','Target concentration',[panel('Throughput','requests / second',concentration('throughput_rps'),'hot-target mixture weight / %'),panel('P95 file admission','ms',concentration('admission_p95_ms'),'hot-target mixture weight / %'),panel('CPU cost','CPU seconds / 1,000 requests',concentration('cpu_per_1000'),'hot-target mixture weight / %')],'0 = uniform; 80 = 80% forced-hot + uniform remainder; actual trace concentration is in runs.csv.','E3')
    perfile(f,high)
    selective(f)
    for metric,name,title,unit in [('unnecessary_per_1000','G13','Unnecessary condition returns','returns / 1,000 requests'),('cpu_per_1000','G14','CPU cost of condition granularity','CPU seconds / 1,000 requests'),('latency_p95_ms','G14-latency','P95 latency by condition granularity','ms')]:
        panels=[]
        for w,target in [(8,0),(8,80),(32,0),(32,80)]:
            panels.append(panel(f'W={w}, {"uniform" if target==0 else "hot mixture"}',unit,curves(metric,['D1','D2','D3'],group='strategy',x='files',workers=w,read=50,concentration=target,rate=mid,pattern='steady'),'shared files / count'))
        f.plot(name,title,panels,'Single monitor, common writer preference, same paired trace seed · median / IQR.','E4')
    structural(f,mid)
    fairness(f)
    head_of_line(f)
    extras(f,curves,common,mid)
    detailed_timelines(f)
    (root/'graph-catalog.json').write_text(json.dumps(f.catalog,indent=2))
    return f

def extras(f,curves,common,mid):
    comparison_common={k:v for k,v in common.items() if k!='pattern'}
    f.plot('G05-traffic','Matched steady and burst arrivals',[panel('Completion throughput','requests / second',curves('throughput_rps',['A','B','C','D3'],x='pattern',rate=mid,experiment='E0/E1',**comparison_common),'arrival pattern'),panel('CPU cost','CPU seconds / 1,000 requests',curves('cpu_per_1000',['A','B','C','D3'],x='pattern',rate=mid,experiment='E0/E1',**comparison_common),'arrival pattern'),panel('P95 end-to-end latency','ms',curves('latency_p95_ms',['A','B','C','D3'],x='pattern',rate=mid,experiment='E0/E1',**comparison_common),'arrival pattern')],'Matched request count and mean scheduled rate; same operations and targets within each seed.','E0/E1')
    f.plot('G02-sparse','Sparse arrivals and dispatch',[panel('P95 end-to-end latency','ms',f.scalar('latency_p95_ms',['A','D3'],rate=5),'strategy'),panel('Created native experiment threads','count',f.scalar('created_threads',['A','D3'],rate=5),'strategy'),panel('Peak live experiment threads','count',f.scalar('peak_live_threads',['A','D3'],rate=5),'strategy')],'Twenty isolated requests at 5/s, five matched repetitions. Small CPU totals are resolution-limited.','E0/E1-sparse')
    f.plot('G05-arrivals','Planned load versus actual producer delivery',[panel('Actual observed submission rate','requests / second',curves('actual_offered_rps',['A','B','C','D3'],experiment='E0/E1',**common),'planned requests / second',identity=True),panel('P95 producer lateness','ms',curves('arrival_lateness_p95_ms',['A','B','C','D3'],experiment='E0/E1',**common),'planned requests / second'),panel('P95 completion minus scheduled arrival','ms',curves('scheduled_p95_ms',['A','B','C','D3'],experiment='E0/E1',**common),'planned requests / second')],'Open-loop producer uses absolute deadlines but can be delayed by monitor contention; lateness is not erased.','E0/E1')
    comparison={}
    for strategy in ['B','D3']:
        points=[]
        for flag in ['False','True']:
            rows=[r for r in f.s if r['strategy']==strategy and r['metric']=='throughput_rps' and 'instrumentation' in r['experiments'].split(';') and r['minimal']==flag]
            for r in rows:points.append(('minimal checks' if flag=='True' else 'normal checks',r))
        comparison[strategy]=points
    f.plot('G00-instrumentation','Counter overhead sensitivity',[panel('Same paired traces with predicate counters enabled/disabled','requests / second',comparison,'instrumentation')],'Only predicate check counters are disabled; correctness, result timestamps, and condition counters remain.','instrumentation')
    for metric,name,title,unit in [('signals_per_1000','G13-notifications','Notification work','signals / 1,000 completed requests'),('throughput_rps','G14-throughput','Completion throughput by granularity','requests / second')]:
        panels=[]
        for w,target in [(8,0),(8,80),(32,0),(32,80)]:
            panels.append(panel(f'W={w}, {"uniform" if target==0 else "hot mixture"}',unit,curves(metric,['D1','D2','D3'],group='strategy',x='files',workers=w,read=50,concentration=target,rate=mid,pattern='steady'),'shared files / count'))
        f.plot(name,title,panels,'Median / IQR; notification signals are logical monitor events, not OS context switches.','E4')

def detailed_timelines(f):
    # Useful/unnecessary counts are derived exclusively from the isolated A-release window.
    staged=load(f.tables/'G12-event-timeline.csv');counts=[]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="650"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38"><text x="45" y="42" font-size="28">G12 · Observed returns on File A release</text><text x="45" y="76" font-size="18">Staged gates hold B/C busy; all designated waiters confirmed queued. Counts are not benchmark timings.</text>']
    for i,(variant,strategy) in enumerate((v,s) for v in ['readers','writer'] for s in ['D1','D2','D3']):
        rows=[r for r in staged if r['variant']==variant and r['strategy']==strategy];useful=sum(r['kind']=='reserve' for r in rows);returns=sum(r['kind']=='return' for r in rows);wrong=returns-useful
        x=150+i*260;baseline=510;scale=80
        svg.append(f'<rect x="{x}" y="{baseline-useful*scale}" width="120" height="{useful*scale}" fill="#066b70"/><rect x="{x}" y="{baseline-returns*scale}" width="120" height="{wrong*scale}" fill="#b44736"/><text x="{x+60}" y="{baseline-returns*scale-15}" text-anchor="middle" font-size="22">{useful} useful + {wrong} unnecessary</text><text x="{x+60}" y="550" text-anchor="middle" font-size="20">{strategy}</text><text x="{x+60}" y="579" text-anchor="middle" font-size="18">{variant}</text>')
        counts.append(dict(strategy=strategy,variant=variant,useful=useful,unnecessary=wrong,returns=returns))
    svg.append('<text x="60" y="625" font-size="18">Teal: return followed by reservation · Red: return followed by re-wait without progress</text></g></svg>')
    path=f.folder/'G12-stacked.svg';path.write_text(''.join(svg),encoding='utf-8');f.register('G12-stacked','Observed useful and unnecessary returns',path,[], 'E4-demo','Single deterministic real event per configuration; extra gates are explicit staging, not timed work.')
    write_csv(f.tables/'G12-counts.csv',counts)
    # One row per waiter, plotted at actual observed event times relative to first A release.
    events_svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1500"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38"><text x="40" y="40" font-size="27">G12 · Actual handoff, return, reservation and re-wait events</text><text x="40" y="72" font-size="17">Time zero = stage_A_before; dashed vertical line = actual File A release; each panel has its own millisecond scale.</text>']
    symbols={'handoff':('#426fa0','H'),'return':('#645179','R'),'reserve':('#066b70','A'),'enqueue':('#b44736','W')}
    for index,(variant,strategy) in enumerate((v,s) for v in ['readers','writer'] for s in ['D1','D2','D3']):
        ox=30+(index%2)*900;oy=110+(index//2)*450;rows=[r for r in staged if r['variant']==variant and r['strategy']==strategy];ids=sorted(set(r['request'] for r in rows if r['kind'] in symbols));maximum=max((r['relative_ms'] for r in rows),default=1)*1.06
        events_svg.append(f'<text x="{ox}" y="{oy}" font-size="22">{strategy}, {variant}</text>')
        released=next(r['relative_ms'] for r in rows if r['kind']=='release' and r['request']==1)
        rx=ox+120+released/maximum*670
        events_svg.append(f'<path d="M{rx} {oy+30}V{oy+310}" stroke="#546873" stroke-dasharray="5 4"/><text x="{ox+250}" y="{oy}" font-size="14">A released at {released:.3f} ms</text>')
        for j,request in enumerate(ids):
            condition=next((r['condition'] for r in rows if r['request']==request and r['kind']=='handoff'),'')
            y=oy+60+j*65;events_svg.append(f'<text x="{ox}" y="{y-6}" font-size="16">request {int(request)}</text><text x="{ox}" y="{y+14}" font-size="13">{esc(condition)}</text><path d="M{ox+120} {y}H{ox+790}" stroke="#dce4e7"/>')
            for r in rows:
                if r['request']!=request or r['kind'] not in symbols:continue
                color,label=symbols[r['kind']];x=ox+120+r['relative_ms']/maximum*670
                offset={'handoff':-12,'return':0,'reserve':12,'enqueue':12}[r['kind']];label_offset={'handoff':-22,'return':4,'reserve':30,'enqueue':30}[r['kind']]
                events_svg.append(f'<circle cx="{x}" cy="{y+offset}" r="5" fill="{color}"/><text x="{x+10 if label=="R" else x}" y="{y+label_offset}" text-anchor="middle" fill="{color}" font-size="15">{label}</text>')
        events_svg.append(f'<text x="{ox+120}" y="{oy+340}" font-size="16">0</text><text x="{ox+650}" y="{oy+340}" font-size="16">{maximum:.3f} ms</text>')
    events_svg.append('<text x="40" y="1480" font-size="17">H = signal-and-wait handoff; R = condition return; A = file reservation; W = re-wait. Exact timestamps and queue names: G12-event-timeline.csv.</text></g></svg>')
    path=f.folder/'G12-timeline.svg';path.write_text(''.join(events_svg),encoding='utf-8');f.register('G12-timeline','Actual selective signaling event timeline',path,[],'E4-demo','Actual event times; B/C remain held throughout each shown A-release window.')
    # Pool request timelines: queue, admission, and reservation are nonoverlapping.
    requests=load(f.tables/'G17-request-timeline.csv')
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1800" height="1200"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38"><text x="40" y="40" font-size="27">G17 · A free file can wait behind occupied workers</text><text x="40" y="75" font-size="17">D3 actual request timestamps; synthetic 10ms operation delay for visibility; same target counts and scheduled arrivals.</text>'];stats=[]
    colors=['#066b70','#a56c00','#645179']
    for index,(workers,variant) in enumerate((w,v) for w in [2,4] for v in ['clustered','interleaved']):
        ox=30+(index%2)*900;oy=120+(index//2)*520;rows=[r for r in requests if r['strategy']=='D3' and r['workers']==workers and r['variant']==variant];maximum=max((r['finished_ms'] for r in rows),default=1)*1.04
        svg.append(f'<text x="{ox}" y="{oy}" font-size="22">W={workers}, {variant}</text>')
        for j,r in enumerate(sorted(rows,key=lambda r:r['id'])):
            y=oy+35+j*24;scale=690/maximum;x=lambda t:ox+100+t*scale
            svg.append(f'<text x="{ox}" y="{y+10}" font-size="14">#{int(r["id"])} F{int(r["file"])}</text><rect x="{x(r["arrival_ms"])}" y="{y}" width="{max(.1,(r["dequeued_ms"]-r["arrival_ms"])*scale)}" height="12" fill="#dce4e7"/><rect x="{x(r["dequeued_ms"])}" y="{y}" width="{max(.1,(r["admitted_ms"]-r["dequeued_ms"])*scale)}" height="12" fill="#d4b65e"/><rect x="{x(r["admitted_ms"])}" y="{y}" width="{max(.1,r["operation_ms"]*scale)}" height="12" fill="{colors[int(r["file"])]}"/>')
        for file in [1,2]:
            file_rows=[r for r in rows if r['file']==file]
            stats.append(dict(workers=workers,variant=variant,file=file,first_reservation_ms=min(r['admitted_ms'] for r in file_rows),median_latency_ms=statistics.median(r['latency_ms'] for r in file_rows)))
        svg.append(f'<text x="{ox+100}" y="{oy+450}" font-size="16">0</text><text x="{ox+630}" y="{oy+450}" font-size="16">{maximum:.1f} ms</text>')
    svg.append('<text x="40" y="1170" font-size="17">Gray: task queue · Gold: file admission · Teal / ochre / violet: file A / B / C reservation. Reservations are not completion order.</text></g></svg>')
    path=f.folder/'G17-timeline.svg';path.write_text(''.join(svg),encoding='utf-8');f.register('G17-timeline','Worker pool blocking request timeline',path,[],'E6','Single focused trace per panel, separately labeled synthetic; exact request timestamps saved.')
    write_csv(f.tables/'G17-free-file-delays.csv',stats)

def perfile(f,high):
    data=load(f.root/'per-file.csv');cases={c['case']:c for c in f.plan['cases']};curves=defaultdict(list)
    for file in [0,1,2]:
        selected=[r for r in data if r['file']==file and cases[int(r['case'])]['config'].get('strategy')=='D3' and cases[int(r['case'])]['config'].get('concentration')==80 and cases[int(r['case'])]['config']['read']==50 and cases[int(r['case'])]['config']['workers']==8 and cases[int(r['case'])]['config']['rate']==high]
        if selected:
            for metric in ['completed','writer_reserved_ms','reader_reserved_ms','admission_p95_ms']:
                values=sorted(r[metric] for r in selected if r[metric] is not None)
                if values:curves[metric].append((file,dict(median=statistics.median(values),q1=values[len(values)//4],q3=values[3*len(values)//4],n=len(values),metric=metric,case=selected[0]['case'])))
    f.plot('G11','Per-file load and reservations',[panel('Completed requests','count',{'D3':curves['completed']},'file ID'),panel('Writer reservation time','ms',{'D3':curves['writer_reserved_ms']},'file ID'),panel('Reader occupied time (union, no double count)','ms',{'D3':curves['reader_reserved_ms']},'file ID'),panel('P95 admission delay','ms',{'D3':curves['admission_p95_ms']},'file ID')],'D3, N3 W8, balanced hot mixture. Reader time is union of overlapping reader reservations.','E3')

def selective(f):
    panels=[];data=[]
    for variant in ['readers','writer']:
        series={'useful':[],'unnecessary':[]}
        for gran,strategy in [('global','D1'),('file','D2'),('operation','D3')]:
            path=f.root/'raw'/f'demo-{gran}-{variant}'/'events.csv'
            if not path.exists():continue
            events=load(path);begin=next(e['at_ms'] for e in events if e['kind']=='stage_A_before');end=next(e['at_ms'] for e in events if e['kind']=='stage_A_after')
            window=[e for e in events if begin<e['at_ms']<end and e['request']>0]
            useful=sum(e['kind']=='reserve' for e in window);returns=sum(e['kind']=='return' for e in window)
            for label,value in [('useful',useful),('unnecessary',returns-useful)]:series[label].append((strategy,dict(median=value,q1=value,q3=value,n=1,metric='staged_'+label)))
            for e in window:data.append(dict(strategy=strategy,variant=variant,relative_ms=e['at_ms']-begin,kind=e['kind'],condition=e['condition'],worker=e['worker'],request=e['request']))
        panels.append(panel(variant+' admitted on File A release','observed condition returns',series,'configuration'))
    f.plot('G12','Selective signaling: staged real event',[*panels],'Staged gate holds B/C busy; every designated waiter verified queued before releasing A. Counts, not timing benchmarks.','E4-demo')
    write_csv(f.tables/'G12-event-timeline.csv',data)

def structural(f,mid):
    curves=defaultdict(list);sems=defaultdict(list)
    for strategy in ['D1','D2','D3']:
        for n in [1,3,8,16,32]:
            count=2 if strategy=='D1' else n+1 if strategy=='D2' else 2*n+1
            curves[strategy].append((n,dict(median=count,q1=count,q3=count,n=0,metric='DERIVED logical conditions')))
            sems[strategy].append((n,dict(median=count+2,q1=count+2,q3=count+2,n=0,metric='DERIVED base semaphores')))
    rss=f.curves('peak_rss_bytes',x='files',workers=32,read=50,concentration=0,rate=mid,pattern='steady')
    estimate=defaultdict(list)
    for strategy in ['D1','D2','D3']:
        for n in [1,3,8,16,32]:
            selected=[r for r in f.runs if r['strategy']==strategy and r['files']==n and r['workers']==32 and r['concentration']==0 and r['read']==50 and r['rate']==mid]
            values=sorted(r['logical_conditions']*r['condition_object_bytes']+r['peak_waiter_gate_semaphores']*r['waiter_bytes'] for r in selected)
            if values:estimate[strategy].append((n,dict(median=statistics.median(values),q1=values[len(values)//4],q3=values[3*len(values)//4],n=len(values),case=selected[0]['case'],metric='ESTIMATED sizeof metadata')))
    f.plot('G15','Structure cost and process memory',[panel('Derived logical condition queues','count',curves,'files'),panel('Derived textbook base semaphores','count; private gates additional',sems,'files'),panel('Measured process peak working set','bytes',rss,'files'),panel('Estimated condition + peak waiter objects','bytes; sizeof, excludes deque heap and base monitor',dict(estimate),'files')],'Derived counts / sizeof estimates are distinct from measured process RSS; auxiliary semaphores documented separately.','E4')

def fairness(f):
    curves={};data=[];cdf={};tails=[];fifo={}
    for strategy in ['B','C','D3']:
        folder=f.root/'raw'/f'fairness-{strategy}'
        if not (folder/'requests.csv').exists():continue
        allrows=load(folder/'requests.csv');rows=[r for r in allrows if r['write']==1];arrival=sorted(rows,key=lambda r:r['arrival_ms']);admission=sorted(rows,key=lambda r:r['admitted_ms']);ranks={r['id']:i+1 for i,r in enumerate(admission)}
        curves[strategy]=[(i+1,dict(median=ranks[r['id']],q1=ranks[r['id']],q3=ranks[r['id']],n=1,metric='admission_rank')) for i,r in enumerate(arrival)]
        for i,r in enumerate(arrival):data.append(dict(strategy=strategy,id=r['id'],arrival_rank=i+1,admission_rank=ranks[r['id']],admission_ms=r['admission_ms'],scope='same-file writes; writer preference; synthetic 100ms'))
        inversions=sum(ranks[a['id']]>ranks[b['id']] for i,a in enumerate(arrival) for b in arrival[i+1:])
        for write,label in [(0,'read'),(1,'write')]:
            values=sorted(r['admission_ms'] for r in allrows if r['write']==write)
            cdf[strategy+' '+label]=[(value,dict(median=(i+1)/len(values),q1=(i+1)/len(values),q3=(i+1)/len(values),n=1,metric='observed_wait_CDF')) for i,value in enumerate(values)]
            tails.append(dict(strategy=strategy,operation=label,n_requests=len(values),p50_ms=statistics.median(values),p95_ms=values[int(.95*(len(values)-1))],max_ms=max(values),write_order_inversions=inversions))
        if strategy=='D3':
            record=json.loads((folder/'record.json').read_text());q=record['fifo_check']['enqueue'];admitted=record['fifo_check']['admitted']
            fifo['D3']=[(i+1,dict(median=admitted.index(request)+1,q1=admitted.index(request)+1,q3=admitted.index(request)+1,n=1,metric='condition_FIFO_rank')) for i,request in enumerate(q)]
    f.plot('G16','Access order under contention',[panel('Accepted-arrival rank versus reservation rank','writer admission rank',curves,'actual arrival rank',identity=True,y_max=7,y_ticks=list(range(8))),panel('D3: verified six queued writers before release','reservation rank within original waiter set',fifo,'condition enqueue rank',identity=True,y_max=6,y_ticks=list(range(7))),panel('Mixed trace admission-wait CDF','fraction of requests; dashed = readers',cdf,'admission wait / ms',y_max=1)],'Focused synthetic 100ms, W16. Notification FIFO versus competition is a combined mechanism/policy contrast.','E5')
    write_csv(f.tables/'G16-ranks.csv',data)
    write_csv(f.tables/'G16-tails-and-overtakes.csv',tails)

def head_of_line(f):
    panels=[];data=[]
    for workers in [2,4]:
        curves=defaultdict(list)
        for variant in ['clustered','interleaved']:
            for strategy in ['A','D3']:
                path=f.root/'raw'/f'ordered-{strategy}-{workers}-{variant}'/'requests.csv'
                if not path.exists():continue
                rows=load(path);free=[r for r in rows if r['file']>0];value=statistics.median(r['latency_ms'] for r in free)
                curves[strategy].append((variant,dict(median=value,q1=value,q3=value,n=1,metric='free_file_latency_ms')))
                for r in rows:data.append(dict(strategy=strategy,workers=workers,variant=variant,**r))
        panels.append(panel(f'W={workers}: requests targeting B/C','median latency within one trace / ms',curves,'trace order'))
    f.plot('G17','Pool occupation by hotspot requests',panels,'Paired target counts and all-at-once arrivals; synthetic 10ms for visibility; no uncertainty claim for single staged trace.','E6')
    write_csv(f.tables/'G17-request-timeline.csv',data)

def timeseries(f):
    curves=defaultdict(list);queue=defaultdict(list);cumulative=defaultdict(list);data=[]
    for strategy in ['B','C','D3']:
        path=f.root/'raw'/f'sampled-{strategy}'/'samples.json'
        if not path.exists():continue
        samples=json.loads(path.read_text());last=None
        for sample in samples:
            m=sample['metrics'];t=m['elapsed_ms']/1000
            if last:
                cpu=(m['cpu_seconds']-last['cpu_seconds'])/max(.001,(m['elapsed_ms']-last['elapsed_ms'])/1000)
                curves[strategy].append((t,dict(median=cpu,q1=cpu,q3=cpu,n=1,metric='sampled_core_equivalents')))
            q=sample.get('queue_total',0);queue[strategy].append((t,dict(median=q,q1=q,q3=q,n=1,metric='sampled_queue_depth')))
            for key,label in [('accepted','arrived'),('completed','complete')]:cumulative[strategy+' '+label].append((t,dict(median=m[key],q1=m[key],q3=m[key],n=1,metric='sampled_'+key)))
            data.append(dict(strategy=strategy,elapsed_seconds=t,cpu_seconds=m['cpu_seconds'],queue_depth=q,accepted=m['accepted'],completed=m['completed']));last=m
    end=max((d['elapsed_seconds'] for d in data),default=3)
    f.plot('G04','A burst trace through time',[panel('Process CPU deltas / sampled intervals','core equivalents',dict(curves),'elapsed seconds',x_min=0,x_max=end),panel('Observed pool queue depth','requests',dict(queue),'elapsed seconds',x_min=0,x_max=end),panel('Actual arrivals/completions; schedule ends 2.388s','cumulative requests',dict(cumulative),'elapsed seconds',x_min=0,x_max=end)],'Identical 2400-request burst traces, 1000/s. Separate 100ms observer runs; overhead present; headless results unchanged.','E1-sampled')
    write_csv(f.tables/'G04-timeline.csv',data)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args();figures(pathlib.Path(a.root).resolve())
