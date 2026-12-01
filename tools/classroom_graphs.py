"""A small, projector-friendly subset of the saved study. No experiments are rerun."""
import argparse
import csv
import hashlib
import html
import json
import pathlib
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
INK = '#18333d'
MUTED = '#536b75'
TEAL = '#087b78'
BLUE = '#426d98'
RUST = '#b14e32'
PALE = '#dde6e9'
QUEUE_COLORS = [BLUE, '#718892', TEAL]
escape = lambda text: html.escape(str(text))


def read_csv(path):
    with path.open(encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def text(x, y, content, size=30, color=INK, weight=400, anchor='start'):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')


class Classroom:
    def __init__(self, source, output):
        self.source, self.output = source, output
        self.rows = read_csv(source / 'summary.csv')
        self.catalog = []
        self.points = []
        for folder in [output, output/'svg', output/'data', output/'optional']:
            folder.mkdir(parents=True, exist_ok=True)
        self.converter = shutil.which('rsvg-convert')
        if not self.converter:
            raise RuntimeError('Install librsvg / rsvg-convert to export PNGs.')

    def row(self, metric, experiment=None, **filters):
        rows = [r for r in self.rows
                if r['metric'] == metric and r['minimal'] == 'False'
                and (experiment is None or experiment in r['experiments'].split(';'))
                and all(r.get(key) == str(value) for key, value in filters.items())]
        if len(rows) != 1:
            raise ValueError(f'Ambiguous source selection: {metric}, {filters}: {len(rows)} rows')
        return rows[0]

    def point(self, row, label, factor=1, unit='', display=None):
        return dict(label=label, value=float(row['median'])*factor,
                    low=float(row['q1'])*factor, high=float(row['q3'])*factor,
                    repetitions=int(row['n']), source_case=int(row['case']),
                    source_metric=row['metric'], factor=factor, unit=unit,
                    display=display)

    def frame(self, title, subtitle, takeaway, footnote):
        return [
            '<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" '
            'viewBox="0 0 1920 1080" role="img">',
            f'<title>{escape(title)}</title><desc>{escape(subtitle+". "+takeaway)}</desc>',
            '<rect width="1920" height="1080" fill="white"/>',
            '<g font-family="Arial, sans-serif">',
            text(100, 125, title, 54, weight=700),
            text(100, 185, subtitle, 28, MUTED),
            text(100, 975, takeaway, 32, TEAL, 600),
            text(100, 1030, footnote, 23, MUTED),
        ]

    def save(self, name, svg, data, optional=False, notes=''):
        svg += ['</g></svg>']
        svg_path = self.output / ('optional' if optional else 'svg') / (name+'.svg')
        png_path = self.output / ('optional' if optional else '') / (name+'.png')
        svg_path.write_text(''.join(svg), encoding='utf-8')
        ET.parse(svg_path)
        subprocess.run([self.converter, '-w', '1920', '-h', '1080', '-o',
                        str(png_path), str(svg_path)], check=True, timeout=30)
        png = png_path.read_bytes()
        assert struct.unpack('>II', png[16:24]) == (1920, 1080)
        data_path = self.output/'data'/(name+'.csv')
        keys = list(dict.fromkeys(key for row in data for key in row))
        with data_path.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=keys)
            writer.writeheader()
            writer.writerows(data)
        self.catalog.append(dict(name=name, optional=optional,
                                 png=png_path.relative_to(self.output).as_posix(),
                                 svg=svg_path.relative_to(self.output).as_posix(),
                                 data=data_path.relative_to(self.output).as_posix(),
                                 notes=notes))
        self.points.extend(data)

    def bars(self, name, title, subtitle, points, axis, maximum, ticks,
             takeaway, footnote, colors=None, spread=True, optional=False):
        svg = self.frame(title, subtitle, takeaway, footnote)
        left, right = 620, 1600
        scale = (right-left)/maximum
        for value, label in ticks:
            x = left + value*scale
            svg += [f'<path d="M{x} 290V825" stroke="{PALE}" stroke-width="2"/>',
                    text(x, 870, label, 27, MUTED, anchor='middle')]
        svg += [text((left+right)/2, 918, axis, 28, MUTED, anchor='middle')]
        ys = [425, 680] if len(points) == 2 else [360, 570, 780]
        for i, (point, y) in enumerate(zip(points, ys)):
            labels = point['label'].split('\n')
            for j, label in enumerate(labels):
                svg += [text(100, y+12+(j-(len(labels)-1)/2)*40, label, 32, weight=600)]
            color = (colors or QUEUE_COLORS)[i]
            width = point['value']*scale
            # Very small and zero values keep their actual width; labels stay legible.
            svg += [f'<rect x="{left}" y="{y-42}" width="{width}" height="84" fill="{color}"/>']
            if spread and point['low'] != point['high']:
                lo, hi = left+point['low']*scale, left+point['high']*scale
                svg += [f'<path d="M{lo} {y}H{hi} M{lo} {y-16}V{y+16} '
                        f'M{hi} {y-16}V{y+16}" stroke="{INK}" stroke-width="3"/>']
            label = point['display'] or f'{point["value"]:,.2f}'
            svg += [text(1810, y+17, label, 45, color, 700, 'end')]
        self.save(name, svg, points, optional)

    def build(self):
        common = dict(files=3, workers=8, read=50, concentration=0, pattern='steady')
        # 1. Pure counts make the purpose of reuse immediately visible.
        points = [self.point(self.row('created_threads', strategy=s, rate=3810,
                                     experiment='E0/E1', **common), label,
                             unit='threads', display=display)
                  for s, label, display in [('A', 'A new thread\nfor every request', '4,572'),
                                             ('D3', 'A reusable\nthread pool', '8')]]
        self.bars('01-thread-reuse', 'A pool reuses threads',
                  'The same 4,572 requests were processed in each run.', points,
                  'Threads created during the run', 5000,
                  [(n, f'{n:,}') for n in range(0, 5001, 1000)],
                  'The pool handled thousands of requests with eight reusable workers.',
                  'Real file operations • 3 files • 8 pooled workers • counts were identical in all five runs',
                  colors=[BLUE, TEAL], spread=False)

        # 2. Express core-equivalents as the experiment's share of this 8-core machine.
        points=[]
        for strategy, label in [('B','Busy waiting'),('C','Polling every 10 ms'),('D3','Condition variables')]:
            r=self.row('cpu_core_equivalents', strategy=strategy, rate=1)
            value=float(r['median'])*100/8
            display='0%*' if value==0 else f'{value:.2f}%' if value<1 else f'{value:.1f}%'
            points.append(self.point(r,label,100/8,'percent of total logical CPU capacity',display))
        self.bars('02-idle-cpu', 'Busy waiting keeps the CPU busy',
                  'No requests are arriving. The pool is waiting for work.', points,
                  'CPU used by the experiment (% of machine capacity)', 100,
                  [(n,f'{n}%') for n in [0,25,50,75,100]],
                  'Condition variables let idle workers block instead of repeatedly checking.',
                  '20-second windows • 8 workers • medians of five runs • *tiny CPU totals may round to zero',
                  colors=[RUST,BLUE,TEAL])

        self.workers()
        self.wakeups()

        # 5. The main granularity result, qualified by its actual workload.
        shared = dict(files=3, workers=32, read=50, concentration=80, rate=11440, pattern='steady')
        labels=['One shared queue','One queue\nfor each file','Separate read/write\nqueues for each file']
        points=[self.point(self.row('cpu_per_1000',strategy=s,**shared), label,
                           unit='CPU seconds per 1000 completed requests')
                for s,label in zip(['D1','D2','D3'],labels)]
        self.bars('05-cpu-under-contention', 'Separate queues saved CPU in this workload',
                  '3 files, 32 workers, and most requests targeting the same file.', points,
                  'CPU seconds used per 1,000 requests (lower is better)', 5.5,
                  [(n,str(n)) for n in range(6)],
                  'Waking fewer ineligible workers left less notification work to do.',
                  '50% reads • real file I/O • medians of five runs • thin lines show the middle half of runs')

        # 6. Keep the counterexample: fine-grained queues do not win everywhere.
        distributed=dict(files=8,workers=8,read=50,concentration=0,rate=11440,pattern='steady')
        points=[self.point(self.row('cpu_per_1000',strategy=s,**distributed),label,
                           unit='CPU seconds per 1000 completed requests')
                for s,label in [('D1','One shared queue'),('D3','Separate read/write\nqueues for each file')]]
        self.bars('06-the-trade-off', 'More queues do not always save CPU',
                  'A different workload: 8 files, 8 workers, and evenly distributed requests.',
                  points, 'CPU seconds used per 1,000 requests (lower is better)', .5,
                  [(n/10,f'{n/10:.1f}') for n in range(6)],
                  'In this workload, the shared queue used less CPU.',
                  '50% reads • real file I/O • medians of five runs • thin lines show the middle half of runs',
                  colors=[BLUE,TEAL])

        focused=read_csv(self.source/'chart-data/G17-free-file-delays.csv')
        points=[]
        for variant,label in [('clustered','Requests grouped\nby file'),('interleaved','Requests interleaved\nacross files')]:
            r=next(r for r in focused if r['workers']=='4' and r['file']=='1' and r['variant']==variant)
            value=float(r['first_reservation_ms'])
            points.append(dict(label=label,value=value,low=value,high=value,repetitions=1,
                               source_case='',source_metric='first_reservation_ms',factor=1,unit='milliseconds from experiment start',
                               display=f'{value:.1f} ms',source_file='chart-data/G17-free-file-delays.csv',variant=variant))
        self.bars('07-optional-pool-blocking', 'A free file can still be left waiting',
                  'Same requests, different queue order. Four workers access files A, B, and C.',
                  points,'Time until File B was first used (milliseconds)',100,
                  [(n,str(n)) for n in [0,25,50,75,100]],
                  'Workers occupied by File A requests could not claim the queued File B work.',
                  'Focused demonstration • synthetic 10 ms service delay • one observed trace per ordering',
                  colors=[RUST,TEAL],spread=False,optional=True)
        self.documentation()

    def workers(self):
        svg=self.frame('More workers are not always faster',
                       'Condition-variable pool • 3 files • two different read/write mixes',
                       'Going from 32 to 64 workers reduced throughput in both mixes here.',
                       'Real file I/O • points are medians of five runs • 16,780 requests offered per second')
        left,right,top,bottom=190,1740,340,790
        xs=[1,2,4,8,16,32,64]
        xpos=lambda n:left+xs.index(n)*(right-left)/(len(xs)-1)
        ypos=lambda n:bottom-n/20000*(bottom-top)
        for value in range(0,20001,5000):
            y=ypos(value)
            svg += [f'<path d="M{left} {y}H{right}" stroke="{PALE}" stroke-width="2"/>',
                    text(left-30,y+9,f'{value:,}',27,MUTED,anchor='end')]
        svg += [text(left,290,'Requests completed per second',28,MUTED)]
        data=[]
        for read,color,label,offset in [(90,TEAL,'90% reads',0),(10,RUST,'90% writes',750)]:
            svg += [f'<path d="M{left+offset} 245H{left+offset+60}" stroke="{color}" stroke-width="6"/>',
                    text(left+offset+80,255,label,30,color,600)]
            points=[]
            for n in xs:
                point=self.point(self.row('throughput_rps',strategy='D3',workers=n,
                                         read=read,experiment='E2'),label,unit='completed requests per second')
                point['workers']=n;data.append(point);points.append((xpos(n),ypos(point['value'])))
            path=' '.join(('M' if i==0 else 'L')+f'{x},{y}' for i,(x,y) in enumerate(points))
            dash='none' if read==90 else '14 9'
            svg += [f'<path d="{path}" fill="none" stroke="{color}" stroke-width="6" stroke-dasharray="{dash}"/>']
            for x,y in points:
                if read==90:svg += [f'<circle cx="{x}" cy="{y}" r="9" fill="{color}"/>']
                else:svg += [f'<rect x="{x-8}" y="{y-8}" width="16" height="16" fill="{color}"/>']
        # Context: points near this line cannot show capacity beyond offered load.
        y=ypos(16780)
        svg += [f'<path d="M{left} {y}H{right}" stroke="{MUTED}" stroke-width="2" stroke-dasharray="5 8"/>',
                text(right,y-24,'Offered rate: 16,780/sec',25,MUTED,anchor='end')]
        for n in xs:svg += [text(xpos(n),845,str(n),30,anchor='middle')]
        svg += [text((left+right)/2,905,'Worker threads (each step doubles)',29,MUTED,anchor='middle')]
        self.save('03-worker-count',svg,data)

    def wakeups(self):
        svg=self.frame('Wake the worker that can actually continue',
                       'File A becomes free while files B and C remain busy. One waiting writer is eligible.',
                       'Separate read/write queues woke only the worker that could proceed.',
                       'One staged, observed release per configuration • these are event counts, not performance timings')
        data=[];source=read_csv(self.source/'chart-data/G12-counts.csv')
        left,right=620,1600;scale=(right-left)/4
        svg += [f'<rect x="620" y="235" width="28" height="28" fill="{TEAL}"/>',text(665,260,'Can continue',28),
                f'<rect x="1030" y="235" width="28" height="28" fill="{RUST}"/>',text(1075,260,'Goes back to waiting',28)]
        for count in range(5):
            x=left+count*scale
            svg += [f'<path d="M{x} 300V825" stroke="{PALE}" stroke-width="2"/>',text(x,870,str(count),28,MUTED,anchor='middle')]
        for strategy,label,y in [('D1','One shared queue',360),('D2','One queue\nfor each file',570),('D3','Separate read/write\nqueues for each file',780)]:
            r=next(r for r in source if r['strategy']==strategy and r['variant']=='writer')
            good,bad=int(r['useful']),int(r['unnecessary'])
            for j,line in enumerate(label.split('\n')):svg += [text(100,y+12+(j-(len(label.split('\n'))-1)/2)*40,line,32,weight=600)]
            svg += [f'<rect x="{left}" y="{y-42}" width="{good*scale}" height="84" fill="{TEAL}"/>',
                    text(left+good*scale/2,y+13,str(good),36,'white',700,'middle')]
            if bad:svg += [f'<rect x="{left+good*scale}" y="{y-42}" width="{bad*scale}" height="84" fill="{RUST}"/>',
                           text(left+(good+bad/2)*scale,y+13,str(bad),36,'white',700,'middle')]
            svg += [text(1810,y+15,f'{good+bad} woken',40,INK,700,'end')]
            data.append(dict(label=label,strategy=strategy,useful=good,unnecessary=bad,total_returns=good+bad,
                             source_file='chart-data/G12-counts.csv',variant='writer',repetitions=1))
        svg += [text((left+right)/2,918,'Workers returning from a condition wait',28,MUTED,anchor='middle')]
        self.save('04-selective-wakeup',svg,data)

    def documentation(self):
        (self.output/'START_HERE.md').write_text('''# Graphs for a 20-minute class presentation

Use the **six numbered PNGs in this folder**, in order. Each is 1920 × 1080 (16:9), with one main point, large text, plain names, and values taken from the completed study. Editable SVGs are in `svg/`. No experiments were rerun and the original detailed graphs are unchanged.

## What to say

| Graph | One sentence to explain it | Important context |
| --- | --- | --- |
| 01 — Thread reuse | “The same 4,572 requests needed 4,572 new threads in the baseline, but only eight reusable pool workers.” | This counts thread creation; it does not prove the pool always has lower latency. |
| 02 — Idle CPU | “Busy waiting used about 77% of this machine's CPU capacity while no work arrived; condition variables let workers block.” | Percentage means the experiment's share of all eight logical CPUs. Zero is limited by CPU counter resolution. |
| 03 — Worker count | “Extra workers helped initially, but 64 workers were slower than 32 in both mixes.” | Only the condition-variable pool is shown. Points are five-run medians; the offered rate limits the plateau. Both read-heavy and write-heavy cases improved at moderate worker counts. |
| 04 — Selective wake-up | “When A became free, the shared queue woke four workers; only one could continue. Separate read/write queues woke that one worker.” | A staged real event: B/C remained busy, and all designated waiters were verified queued before releasing A. One observation per configuration. |
| 05 — CPU under contention | “With many workers waiting on a hot file, precise queues reduced notification work and CPU cost.” | Real I/O, three files, 32 workers, balanced reads/writes, approximately 87% of requests targeting one file. CPU time is processor work, not wall-clock waiting time. |
| 06 — The trade-off | “More detailed queues have bookkeeping costs. In this other workload, one shared queue used less CPU.” | Real I/O, eight files, eight workers, uniform targets. The comparison uses the same CPU-time unit as graph05. It is a conditional result, not a universal ranking. |

The small lines on CPU bars show the middle half of five runs. Graph03 omits error bars to keep the two trends readable; the ranges remain in its CSV and the original full graphs. All bar axes begin at zero. Tiny bars keep their true scale and use clear value labels. The labeled dataset and individual values are in `data/`, including original case IDs and units.

## Keep to 20 minutes

- 0–3 min: the shared-file access rules and why a pool helps.
- 3–6 min: how `wait`, `signal`, `mutex`, and the urgent handoff work.
- 6–9 min: a short live demo of idle workers, a burst, and blocked file access.
- 9–17 min: these six graphs; spend the most time on selective wake-up.
- 17–18 min: the qualified conclusion: benefits depend on contention and workload.
- 18–20 min: questions.

`optional/07-optional-pool-blocking.png` is a backup for questions. It shows a free file waiting because all workers retain requests for another file. It uses an explicitly synthetic 10 ms service delay, with one observed trace per ordering; keep it separate from real-file timing results.

## Sources and regeneration

Source: `../presentation/run-20261201-174009/`. The original full study has 950 valid retained runs, five per planned case. The small selection here is not a replacement for all of those results. Its exact filters, values, repetition counts and file hashes are in `data/manifest.json` and the seven CSVs.

From the project root:

```powershell
python tools/classroom_graphs.py
```

The renderer writes SVG and uses `rsvg-convert` for PNG. No data is fabricated or inferred to fill a missing point. This package contains graphs and brief speaker notes; it does not generate a slide deck.
''', encoding='utf-8')
        source_files=['summary.csv','chart-data/G12-counts.csv','chart-data/G17-free-file-delays.csv']
        provenance=dict(source_run_set=self.source.name,main_graphs=6,optional_graphs=1,
                        image_size=[1920,1080],reused_saved_data=True,new_experiments=False,
                        sources={name:hashlib.sha256((self.source/name).read_bytes()).hexdigest() for name in source_files},
                        graphs=self.catalog)
        (self.output/'data/manifest.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
        (self.output/'data/verification.json').write_text(json.dumps(dict(svg_xml_parsed=len(self.catalog),
                                                                          png_dimensions_checked=len(self.catalog),
                                                                          case_values_copied_from_saved_summary=True,
                                                                          original_detailed_graphs_modified=False),indent=2))
        archive=self.output.with_suffix('.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as zipped:
            for path in sorted(self.output.rglob('*')):
                if path.is_file():zipped.write(path,path.relative_to(self.output))
        with zipfile.ZipFile(archive) as zipped:
            assert zipped.testzip() is None
        print(f'Created 6 main graphs + 1 optional graph in {self.output}')
        print(f'1920x1080 PNGs, SVGs, speaker notes, CSV data, and {archive.name}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=pathlib.Path,default=ROOT/'results/presentation/run-20261201-174009')
    parser.add_argument('--out',type=pathlib.Path,default=ROOT/'results/classroom_graphs')
    args=parser.parse_args()
    Classroom(args.source.resolve(),args.out.resolve()).build()
