"""Conventional labelled axes, lines and legends from the saved experiment."""
import argparse
import csv
import html
import json
import math
import pathlib
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
COLORS=['#1768ac','#c66b12','#288342']

def text(x,y,value,size=28,anchor='start',extra=''):
    return f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" {extra}>{html.escape(str(value))}</text>'

def number(x):
    return f'{x:,.0f}' if abs(x)>=10 or x==int(x) else f'{x:.2f}'.rstrip('0').rstrip('.')

class Graphs:
    def __init__(self,source,out):
        self.source,self.out=source,out
        with (source/'summary.csv').open() as f:self.rows=list(csv.DictReader(f))
        self.catalog=[]
        for sub in ['', 'svg','data','extra']:(out/sub).mkdir(parents=True,exist_ok=True)
        self.converter=shutil.which('rsvg-convert')
        if not self.converter:raise RuntimeError('rsvg-convert is required')

    def select(self,metric,experiment,**filters):
        return [r for r in self.rows if r['metric']==metric and r['minimal']=='False'
                and experiment in r['experiments'].split(';')
                and all(r[k]==str(v) for k,v in filters.items())]

    def curves(self,metric,experiment,x,strategies,names,**filters):
        result={}
        for strategy,name in zip(strategies,names):
            rows=self.select(metric,experiment,strategy=strategy,**filters)
            assert rows, (strategy,metric,filters)
            result[name]=[(float(r[x]),float(r['median']),r) for r in sorted(rows,key=lambda r:float(r[x]))]
        return result

    def frame(self,title,xlabel,ylabel,conditions,detail):
        return ['<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080" role="img">',
                f'<title>{html.escape(title)}</title><desc>{html.escape(conditions)}</desc>',
                '<rect width="1920" height="1080" fill="white"/><g font-family="Arial,sans-serif" fill="#111">',
                text(1020,70,title,42,'middle'),
                text(1020,955,xlabel,32,'middle'),
                text(55,545,ylabel,30,'middle', 'transform="rotate(-90 55 545)"'),
                text(220,1014,conditions,23),text(220,1050,detail,23)]

    def axes(self,svg,xmin,xmax,ymax,xticks,ystep):
        left,right,top,bottom=220,1800,250,860
        xp=lambda x:left+(x-xmin)/(xmax-xmin)*(right-left)
        yp=lambda y:bottom-y/ymax*(bottom-top)
        for i in range(round(ymax/ystep)+1):
            value=i*ystep;y=yp(value)
            svg += [f'<path d="M{left} {y}H{right}" stroke="#ddd" stroke-width="1.5"/>',
                    text(left-25,y+9,number(value),27,'end')]
        for value,label in xticks:
            x=xp(value)
            svg += [f'<path d="M{x} {bottom}v9" stroke="#111" stroke-width="2"/>',text(x,bottom+48,label,28,'middle')]
        svg += [f'<path d="M{left} {top}V{bottom}H{right}" fill="none" stroke="#111" stroke-width="2"/>']
        return xp,yp

    def marker(self,x,y,index,color):
        if index%3==0:return f'<circle cx="{x}" cy="{y}" r="7" fill="white" stroke="{color}" stroke-width="3"/>'
        if index%3==1:return f'<rect x="{x-6}" y="{y-6}" width="12" height="12" fill="white" stroke="{color}" stroke-width="3"/>'
        return f'<path d="M{x} {y-8}L{x+8} {y+6}H{x-8}Z" fill="white" stroke="{color}" stroke-width="3"/>'

    def save(self,name,svg,data,extra=False):
        svg+=['</g></svg>']
        png=self.out/('extra' if extra else '')/(name+'.png')
        vector=self.out/('extra' if extra else 'svg')/(name+'.svg')
        vector.write_text(''.join(svg),encoding='utf-8');ET.parse(vector)
        subprocess.run([self.converter,'-o',str(png),str(vector)],check=True,timeout=30)
        assert struct.unpack('>II',png.read_bytes()[16:24])==(1920,1080)
        table=self.out/'data'/(name+'.csv')
        keys=list(dict.fromkeys(k for row in data for k in row))
        with table.open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(data)
        self.catalog.append(dict(name=name,png=png.relative_to(self.out).as_posix(),svg=vector.relative_to(self.out).as_posix(),data=table.relative_to(self.out).as_posix()))

    def lines(self,name,title,xlabel,ylabel,curves,conditions,detail,xmax,xticks,ymax=None,ystep=None,extra=False,palette=None):
        svg=self.frame(title,xlabel,ylabel,conditions,detail)
        maximum=max(y for pts in curves.values() for _,y,_ in pts)
        if ymax is None:
            rough=max(maximum,1e-9)*1.1/5;power=10**math.floor(math.log10(rough))
            step=next(v*power for v in [1,2,2.5,5,10] if v*power>=rough)
            ymax=math.ceil(maximum*1.1/step)*step;ystep=step
        xp,yp=self.axes(svg,0,xmax,ymax,[(x,number(x)) for x in xticks],ystep)
        data=[]
        for i,(name_,points) in enumerate(curves.items()):
            assert len(points)==len({x for x,_,_ in points}),f'Duplicate points in {name_}'
            color=(palette or COLORS)[i];dash=['none','12 6','3 5'][i%3]
            lx=230+i*530
            svg += [f'<path d="M{lx} 165h75" stroke="{color}" stroke-width="4" stroke-dasharray="{dash}"/>',
                    self.marker(lx+37,165,i,color),text(lx+95,175,name_,29)]
            path=' '.join(('M' if j==0 else 'L')+f'{xp(x)},{yp(y)}' for j,(x,y,_) in enumerate(points))
            svg += [f'<path d="{path}" fill="none" stroke="{color}" stroke-width="4" stroke-dasharray="{dash}"/>']
            for x,y,row in points:
                svg += [self.marker(xp(x),yp(y),i,color)]
                data.append(dict(series=name_,x=x,y=y,case=row['case'],metric=row['metric'],n=row['n'],q1=row['q1'],q3=row['q3']))
        self.save(name,svg,data,extra)

    def build(self):
        modes=['B','C','D3'];labels=['Busy waiting','Polling (10 ms)','Condition variables']
        for read,filename,title in [(90,'01-throughput-vs-workers-read-heavy','Throughput vs worker count (90% reads)'),
                                    (10,'02-throughput-vs-workers-write-heavy','Throughput vs worker count (90% writes)')]:
            c=self.curves('throughput_rps','E2','workers',modes,labels,files=3,read=read,concentration=0,rate=16780,pattern='steady')
            self.lines(filename,title,'Worker threads','Throughput (completed requests/second)',c,
                       '3 files; uniform file targets; 16,780 offered requests/second; 11,746 requests/run.',
                       'Each point is the median of five runs. Linear axes; tested worker counts: 1, 2, 4, 8, 16, 32, 64.',
                       66,[1,2,4,8,16,32,64],20000,5000)
        variants=['D1','D2','D3'];names=['Global condition','Per file','Per file + operation']
        for metric,filename,title,ylabel,workers,concentration in [
                ('unnecessary_per_1000','03-unnecessary-wakes-vs-files','Unnecessary condition returns vs file count (hotspot)',
                 'Unnecessary returns per 1,000 completed requests',32,80),
                ('cpu_per_1000','04-cpu-vs-files-hotspot','CPU cost vs file count (hotspot)',
                 'CPU time (seconds per 1,000 completed requests)',32,80),
                ('cpu_per_1000','05-cpu-vs-files-uniform','CPU cost vs file count (uniform targets)',
                 'CPU time (seconds per 1,000 completed requests)',8,0)]:
            curves=self.curves(metric,'E4','files',variants,names,workers=workers,read=50,
                               concentration=concentration,rate=11440,pattern='steady')
            detail='Hotspot: 80% forced to File A + uniform remainder. Points are medians of five runs.' if concentration else 'Uniform targets. Each point is the median of five runs. All runs perform real file I/O.'
            self.lines(filename,title,'File count',ylabel,curves,
                       f'{workers} workers; 50% reads / 50% writes; 11,440 offered requests/second; 13,728 requests/run.',
                       detail,33,[1,3,8,16,24,32])
        self.idle()
        self.extra()
        self.finish()

    def idle(self):
        name='06-idle-cpu';svg=self.frame('Idle CPU use by waiting strategy','Waiting strategy',
                    'CPU use (% of total machine capacity)',
                    '3 files; 8 workers; no requests; 20-second measurement windows; 8 logical CPUs.',
                    'Bars are medians of five runs. *Very small CPU totals can round to zero.')
        xp,yp=self.axes(svg,0,4,100,[(1,'Busy waiting'),(2,'Polling (10 ms)'),(3,'Condition variables')],25)
        data=[]
        for i,strategy in enumerate(['B','C','D3']):
            row=self.select('cpu_core_equivalents','idle',strategy=strategy)[0]
            value=float(row['median'])*12.5;x=xp(i+1);top=yp(value)
            svg += [f'<rect x="{x-100}" y="{top}" width="200" height="{yp(0)-top}" fill="{COLORS[i]}"/>',
                    text(x,top-20,('0%*' if value==0 else f'{value:.2f}%'),30,'middle')]
            data.append(dict(strategy=strategy,cpu_percent=value,case=row['case'],source_metric='cpu_core_equivalents',factor=12.5,n=row['n']))
        self.save(name,svg,data)

    def extra(self):
        curves=self.curves('created_threads','E0/E1','rate', ['A','D3'],
                           ['Thread per request','Thread pool (8 workers)'],files=3,workers=8,read=50,concentration=0,pattern='steady')
        # Requests are fixed to rate × 1.2 seconds in this matched family.
        requests={c['case']:c['config']['requests'] for c in json.loads((self.source/'plan.json').read_text())['cases']}
        curves={name:[(requests[int(row['case'])],y,row) for _,y,row in points] for name,points in curves.items()}
        self.lines('07-threads-created','Threads created vs requests submitted','Requests submitted','Native experiment threads created',curves,
                   '3 files; 50% reads / 50% writes; uniform targets; same trace for both modes.',
                   'Counts exclude the producer and runtime threads. Each point is the median of five runs.',
                   22000,[0,5000,10000,15000,20000],25000,5000,extra=True)
        self.staged()

    def staged(self):
        svg=self.frame('Condition returns after File A is released','Condition queue configuration','Number of condition wait returns',
                       'Staged event: File A is released; B/C stay occupied; one waiting writer can proceed.',
                       'Observed counts from one controlled event per configuration; these are not timing measurements.')
        xp,yp=self.axes(svg,0,4,5,[(1,'Global'),(2,'Per file'),(3,'Per file + operation')],1)
        with (self.source/'chart-data/G12-counts.csv').open() as f:rows=list(csv.DictReader(f))
        data=[]
        for j,(key,label) in enumerate([('useful','Admitted after return'),('unnecessary','Returned to waiting')]):
            lx=300+j*800
            svg += [f'<rect x="{lx}" y="145" width="30" height="30" fill="{COLORS[j]}"/>',text(lx+50,173,label,29)]
            for i,strategy in enumerate(['D1','D2','D3']):
                row=next(r for r in rows if r['strategy']==strategy and r['variant']=='writer');value=int(row[key]);x=xp(i+1)+(j-.5)*105
                svg += [f'<rect x="{x-45}" y="{yp(value)}" width="90" height="{yp(0)-yp(value)}" fill="{COLORS[j]}"/>',
                        text(x,yp(value)-18,str(value),30,'middle')]
                data.append(dict(strategy=strategy,kind=key,count=value,source='chart-data/G12-counts.csv',variant='writer'))
        self.save('08-selective-notification',svg,data,extra=True)

    def finish(self):
        (self.out/'README.md').write_text('''# Plain graphs

The six main PNGs have conventional axes, units, markers and legends. No headline conclusions or speaker text are printed on the charts. They use the existing measured data; no experiments were rerun.

| File | X axis | Y axis | Lines / bars |
| --- | --- | --- | --- |
| 01 | Worker threads | Completed requests/second | Busy waiting, polling, condition variables; 90% reads |
| 02 | Worker threads | Completed requests/second | Same three modes; 90% writes |
| 03 | File count | Unnecessary condition returns/1,000 requests | Global, per-file, per-file-and-operation conditions; hotspot traffic |
| 04 | File count | CPU seconds/1,000 requests | Same three condition configurations; hotspot traffic, 32 workers |
| 05 | File count | CPU seconds/1,000 requests | Same three configurations; uniform traffic, 8 workers |
| 06 | Waiting strategy | CPU percentage of this machine | Busy waiting, polling, condition variables; idle |

`extra/` contains two optional plain charts: threads created versus requests, and useful/unnecessary condition returns for the staged File A release. SVGs for main charts are in `svg/`; editable point tables are in `data/`. PNGs are 1920 × 1080.

Six additional charts (09–14) are in [more_graphs/](more_graphs/README.md): CPU cost versus workers, thread creation versus reuse under load, hotspot throughput, observed polling cycles, read/write concurrency, and completion delay. Regenerate them with `python tools/more_plain_graphs.py`.

Graphs 03, 04 and 05 all use the condition-variable pool: their lines vary condition granularity. Graphs 03/04 use 32 workers and hotspot traffic; graph05 uses 8 workers and uniform traffic. Comparing graph04 directly with graph05 changes both worker count and target distribution.

Main line-chart points are medians of five independent runs. The original Q1/Q3 values remain in the CSVs; full uncertainty plots remain in the original study. Lines join the tested settings; there are no measured values between the markers. Axes are linear and start at zero. The 24-file tick in file-count charts is only an axis tick; measurements were at 1/3/8/16/32 files.

Hotspot traffic means 80% forced to File A plus a uniform remainder. Actual File A concentration changes with file count; within each file count the three configurations replay identical traces. CPU seconds sum processor work across cores, not elapsed waiting time. Tiny idle CPU values can be limited by counter resolution. The staged notification chart is a single observed event, kept separate from performance data.

Source: `../presentation/run-20261201-174009/`. `data/catalog.json` links each graph to its point table. To regenerate from the workspace root, run `python tools/plain_graphs.py`.
''',encoding='utf-8')
        (self.out/'data/catalog.json').write_text(json.dumps(self.catalog,indent=2))
        with zipfile.ZipFile(self.out.with_suffix('.zip'),'w',zipfile.ZIP_DEFLATED) as archive:
            for file in sorted(self.out.rglob('*')):
                if file.is_file():archive.write(file,file.relative_to(self.out))
        print(f'Created six main charts and two optional charts: {self.out}')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=pathlib.Path,default=ROOT/'results/presentation/run-20261201-174009');parser.add_argument('--out',type=pathlib.Path,default=ROOT/'results/simple_graphs');args=parser.parse_args()
    Graphs(args.source.resolve(),args.out.resolve()).build()
