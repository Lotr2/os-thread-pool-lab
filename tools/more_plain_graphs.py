"""Additional simple charts using the same renderer and saved benchmark data."""
import argparse
import csv
import hashlib
import json
import pathlib
import statistics
import zipfile
from plain_graphs import Graphs, ROOT, COLORS, text


class MoreGraphs(Graphs):
    def build(self):
        modes=['B','C','D3'];labels=['Busy waiting','Polling (10 ms)','Condition variables']
        c=self.curves('cpu_per_1000','E2','workers',modes,labels,files=3,read=90,concentration=0,rate=16780,pattern='steady')
        self.lines('09-cpu-vs-workers-read-heavy','CPU cost vs worker count (90% reads)',
                   'Worker threads','CPU time (seconds per 1,000 completed requests)',c,
                   '3 files; uniform targets; 16,780 offered requests/second; 11,746 requests/run.',
                   'Same workload as graph 01. Each point is the median of five runs.',
                   66,[1,2,4,8,16,32,64])

        common=dict(files=3,workers=8,read=50,concentration=0,pattern='steady')
        compare=['A','D3'];names=['Thread per request','Condition-variable pool']
        colors=['#a53b55',COLORS[2]]
        c=self.curves('throughput_rps','E0/E1','rate',compare,names,**common)
        self.lines('10-throughput-vs-offered-rate','Throughput vs offered request rate',
                   'Offered request rate (requests/second)','Throughput (completed requests/second)',c,
                   '3 files; 50% reads / 50% writes; uniform targets; the pool has 8 workers.',
                   'Matched offered traces; all requests completed. Each point is the median of five runs.',
                   18000,[0,4000,8000,12000,16000],20000,5000,palette=colors)

        # Use measured File A proportions, rather than treating the hotspot
        # mixture's input weight as the actual concentration.
        with (self.source/'runs.csv').open() as handle:runs=list(csv.DictReader(handle))
        grouped={}
        for row in runs:grouped.setdefault(row['case'],[]).append(row)
        curves=self.curves('throughput_rps','E3','concentration',modes,labels,
                           files=3,workers=8,read=50,rate=16780,pattern='steady')
        self.hotspot_x={}
        for name,points in curves.items():
            updated=[]
            for _,y,row in points:
                fraction=statistics.median(float(r['actual_hot_fraction']) for r in grouped[row['case']])*100
                updated.append((fraction,y,row));self.hotspot_x[row['case']]=fraction
            curves[name]=updated
        self.lines('11-throughput-vs-hotspot','Throughput vs requests targeting File A',
                   'Requests targeting File A (%)','Throughput (completed requests/second)',curves,
                   '3 files; 8 workers; 50% reads / 50% writes; 16,780 offered requests/second.',
                   'X values are observed trace proportions, approximately 33%, 87%, and 100%. Medians of five runs.',
                   105,[0,20,40,60,80,100],20000,5000)

        c=self.curves('mean_poll_elapsed_ms','E1-poll','poll',['C'],['Observed polling cycle'],**common,rate=11440)
        points=c['Observed polling cycle']
        # An explicitly labelled y=x reference, never presented as a measurement.
        c['Requested sleep (reference)']=[(x,x,dict(case='',metric='requested_sleep_reference',n=0,q1=x,q3=x)) for x,_,_ in points]
        self.lines('12-requested-vs-observed-polling','Observed polling cycle vs requested sleep interval',
                   'Requested polling sleep interval (ms)','Mean observed polling cycle (ms)',c,
                   '3 files; 8 workers; 50% reads / 50% writes; 11,440 offered requests/second.',
                   'Observed cycle includes sleep and monitor reacquisition. Five-run medians; reference line is y = x.',
                   55,[1,5,10,20,30,40,50],80,20,palette=[COLORS[1],'#666666'])

        self.concurrency()

        c=self.curves('scheduled_p95_ms','E0/E1','rate',compare,names,**common)
        self.lines('14-completion-delay-vs-offered-rate','Completion delay vs offered request rate',
                   'Offered request rate (requests/second)','P95 delay from scheduled arrival (ms)',c,
                   '3 files; 50% reads / 50% writes; uniform targets; the pool has 8 workers.',
                   'Delay includes producer lateness. P95 is calculated per run, then summarized by the median of five runs.',
                   18000,[0,4000,8000,12000,16000],palette=colors)
        self.finish()

    def concurrency(self):
        svg=self.frame('Peak concurrent file operations: reads vs writes',
                       'Request type','Peak simultaneous file operations',
                       'Condition-variable pool; 3 files; 8 workers; uniform file targets; real file operations.',
                       'Bars show the median of per-run peaks across five runs; no synthetic service delay.')
        xp,yp=self.axes(svg,0,3,9,[(1,'100% writes'),(2,'100% reads')],1)
        data=[]
        for x,read in [(1,0),(2,100)]:
            rows=self.select('max_active_operations','E2-diagnostic',strategy='D3',read=read,files=3,workers=8,rate=16780)
            assert len(rows)==1
            row=rows[0];value=float(row['median']);y=yp(value)
            svg += [f'<rect x="{xp(x)-120}" y="{y}" width="240" height="{yp(0)-y}" fill="{COLORS[2]}"/>',
                    text(xp(x),y-20,f'{value:.0f}',32,'middle')]
            data.append(dict(read_percent=read,peak_simultaneous_operations=value,case=row['case'],
                             metric=row['metric'],n=row['n'],q1=row['q1'],q3=row['q3']))
        self.save('13-concurrent-reads-vs-writes',svg,data)

    def finish(self):
        (self.out/'README.md').write_text('''# More plain graphs

These six additional charts use the same axes, units, legends and marker style as graphs 01–08. Existing charts are unchanged. All values come from the completed study; no benchmark was rerun.

| Chart | Finding worth discussing | Scope / caveat |
| --- | --- | --- |
| 09 — CPU cost vs workers | In the read-heavy case, busy waiting rose from 0.120 CPU seconds/1,000 tasks at W1 to 1.058 at W64; the condition-variable pool rose from 0.132 to 0.537. Compare this with throughput in graph01. | More CPU work does not necessarily mean more completed work. CPU seconds sum work across cores, not wall-clock delay. |
| 10 — Throughput vs offered rate | At 16,780 offered requests/s, thread per request completed a median 7,928/s, versus 16,773/s for the pool. At the low offered rate, both kept up. | All accepted requests completed, without cap/rejection. Offered trace deadlines can be late in practice; graph14 includes this delay. Only three offered rates were measured. |
| 11 — Hotspot throughput | Moving from roughly uniform targets to all requests on A reduced the pool's median throughput from 16,758/s to 9,586/s. Busy waiting fell from 16,769/s to 11,818/s. Polling increased from 2,018/s to 3,908/s in these runs. | This is a useful counterexample to a universal ranking. It does not prove concentrating requests helps polling generally or isolate the cause. The x axis uses the actual trace proportions, not input mixture weights. |
| 12 — Requested vs observed polling | Requested sleeps of 1, 5 and 10 ms all produced observed mean cycles around 15.7–15.8 ms; 50 ms produced about 62.8 ms. | A cycle includes sleep plus monitor reacquisition. This is not a pure timer-resolution test. The grey line is the requested-value reference, not fabricated measured data. |
| 13 — Concurrent reads vs writes | With three files and eight pool workers, pure-write runs reached three simultaneous operations; pure-read runs reached eight. | The number of files limits concurrent exclusive writers, not the total number of readers. This is observed peak concurrency; it is not average utilization. B/C diagnostic runs also reached 3 writes / 8 reads. |
| 14 — Completion delay vs load | At the highest offered rate, the median per-run P95 delay from scheduled arrival was about 1,280 ms for thread per request versus 4.77 ms for the pool. | This includes producer lateness. Measuring only from actual acceptance would hide the baseline's late submissions. It is the median of run-level P95 values, not a percentile pooled across runs. |

For a 20-minute class talk, choose two or three additions rather than showing every chart. **10** shows why reuse can help under load; **12** connects timed polling to observed waiting; **13** makes the reader/writer concurrency rules concrete. **11** is useful if you want to discuss an unexpected result. Graph09 pairs naturally with the existing graph01.

Every measured point is a median of five runs. Q1/Q3 remain in the CSVs and the full uncertainty plots remain in the original study. A line joins measured settings; intermediate values were not measured. All axes are linear and begin at zero. PNGs are 1920 × 1080; SVGs and point tables are in `svg/` and `data/`.

Source: `../../presentation/run-20261201-174009/`. To regenerate from the workspace root: `python tools/more_plain_graphs.py`. The output is also packaged as `results/simple_graphs/more_graphs.zip` and included in the updated `results/simple_graphs.zip`.
''',encoding='utf-8')
        # Independently compare exported values to the saved summary.
        source={(r['case'],r['metric']):r for r in self.rows}
        checked=0
        for graph in self.catalog:
            with (self.out/graph['data']).open() as f:rows=list(csv.DictReader(f))
            for row in rows:
                if row['metric']=='requested_sleep_reference':
                    assert float(row['x'])==float(row['y']) and row['n']=='0'
                    continue
                original=source[(row['case'],row['metric'])]
                actual=float(row['y'] if 'y' in row else row['peak_simultaneous_operations'])
                assert abs(actual-float(original['median']))<1e-8
                assert int(row['n'])==5
                if graph['name'].startswith('11-'):
                    assert abs(float(row['x'])-self.hotspot_x[row['case']])<1e-8
                checked+=1
        provenance=dict(source_run_set=self.source.name,graphs=self.catalog,measured_values_checked=checked,
                        source_sha256=hashlib.sha256((self.source/'summary.csv').read_bytes()).hexdigest(),
                        observed_concentration_source='runs.csv: median of actual_hot_fraction within case',
                        requested_sleep_line='Derived reference y=x; no measured repetition count')
        (self.out/'data/catalog.json').write_text(json.dumps(provenance,indent=2))
        archive=self.out.with_suffix('.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for path in sorted(self.out.rglob('*')):
                if path.is_file():z.write(path,path.relative_to(self.out))
        with zipfile.ZipFile(archive) as z:assert z.testzip() is None
        # Preserve the original six main charts and two extras in the combined pack.
        parent=self.out.parent
        if parent.name=='simple_graphs':
            with zipfile.ZipFile(parent.with_suffix('.zip'),'w',zipfile.ZIP_DEFLATED) as z:
                for path in sorted(parent.rglob('*')):
                    if path.is_file() and path!=archive:z.write(path,path.relative_to(parent))
        print(f'Created 6 additional charts; verified {checked} measured values: {self.out}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=pathlib.Path,default=ROOT/'results/presentation/run-20261201-174009')
    parser.add_argument('--out',type=pathlib.Path,default=ROOT/'results/simple_graphs/more_graphs')
    a=parser.parse_args();MoreGraphs(a.source.resolve(),a.out.resolve()).build()
