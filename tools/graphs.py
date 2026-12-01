"""Standalone vector figures with median/IQR and exported chart data; no dependencies."""
import csv
import json
import html
import pathlib
import statistics
import sys


def quantile(values,q):
    values=sorted(values);p=(len(values)-1)*q;lo=int(p);hi=min(lo+1,len(values)-1)
    return values[lo]*(hi-p)+values[hi]*(p-lo) if hi!=lo else values[lo]


def render(folder):
    folder=pathlib.Path(folder)
    rows=list(csv.DictReader((folder/'runs.csv').open()))
    groups={}
    for row in rows:groups.setdefault(int(row['case']),[]).append(row)
    data=[]
    for index,runs in sorted(groups.items()):
        r=runs[0];label=f'{r["mode"]}/{r["granularity"]} · W{r["workers"]} N{r["files"]} · R{r["read"]} · {r["target"]} · {r["pattern"]} · {r["rate"]}/s'
        if r['mode']=='poll' and r.get('poll'):label+=' · poll '+r['poll']+'ms'
        for metric in ['throughput_rps','latency_p95_ms','cpu_core_equivalents','unnecessary_wakes']:
            values=[float(x[metric]) for x in runs]
            data.append(dict(case=index,label=label,metric=metric,median=statistics.median(values),q1=quantile(values,.25),q3=quantile(values,.75),repeats=len(values)))
    with (folder/'chart-data.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    units={'throughput_rps':'Throughput (requests / second)','latency_p95_ms':'P95 end-to-end latency (ms)','cpu_core_equivalents':'Process CPU (core equivalents)','unnecessary_wakes':'Unnecessary condition returns (count)'}
    synthetic=any(float(r['service'])>0 for r in rows)
    for metric,title in units.items():
        subset=[d for d in data if d['metric']==metric];height=160+len(subset)*44;maximum=max(1,max(d['q3'] for d in subset))*1.1
        svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="{height}" viewBox="0 0 1400 {height}"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38"><text x="28" y="34" font-size="22">{title}</text><text x="28" y="60" font-size="14">Median and interquartile range · {subset[0]["repeats"]} measured repeats · {"SYNTHETIC DELAY + REAL I/O" if synthetic else "REAL FILE I/O ONLY"}</text>']
        left,width=660,690
        for i in range(6):
            x=left+i*width/5;value=maximum*i/5
            svg.append(f'<path d="M{x} 80V{height-45}" stroke="#dce4e7"/><text x="{x}" y="{height-20}" text-anchor="middle" font-size="12">{value:.2f}</text>')
        for i,d in enumerate(subset):
            y=100+i*44;mid=left+d['median']/maximum*width;q1=left+d['q1']/maximum*width;q3=left+d['q3']/maximum*width
            svg.append(f'<text x="28" y="{y+5}" font-size="13">{html.escape(d["label"])}</text><path d="M{q1} {y}H{q3} M{q1} {y-6}V{y+6} M{q3} {y-6}V{y+6}" stroke="#056a66" stroke-width="2"/><circle cx="{mid}" cy="{y}" r="4" fill="#056a66"/>')
        svg.append('</g></svg>');(folder/(metric+'.svg')).write_text(''.join(svg),encoding='utf-8')
    config=json.loads((folder/'configuration.json').read_text())
    preset=config['preset']
    if preset in ['workers','granularity']:
        interaction(folder,groups,preset,synthetic)
    print('Wrote runs.csv, chart-data.csv, and standalone SVG figures.')


def interaction(folder,groups,preset,synthetic):
    # For full sweeps: lines preserve the experimental interaction rather than
    # treating every configuration as an unrelated category.
    xkey='workers' if preset=='workers' else 'files'
    serieskey='read' if preset=='workers' else 'granularity'
    facets=['all'] if preset=='workers' else ['uniform','hot']
    colors=['#056a66','#a74b20','#344e91']
    for metric,title in [('throughput_rps','Throughput (requests / second)'),('latency_p95_ms','P95 latency (ms)'),('unnecessary_wakes','Unnecessary wake-ups (count)')]:
        height=460*len(facets)
        svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="{height}" viewBox="0 0 1000 {height}"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" fill="#172e38">']
        for panel,facet in enumerate(facets):
            points=[]
            for runs in groups.values():
                r=runs[0]
                if facet!='all' and r['target']!=facet:continue
                values=[float(s[metric]) for s in runs]
                points.append((int(r[xkey]),r[serieskey],statistics.median(values),quantile(values,.25),quantile(values,.75)))
            xs=sorted({p[0] for p in points});series=sorted({p[1] for p in points});maximum=max(1,max(p[4] for p in points))*1.1
            top=panel*460;plot_top=top+90;bottom=top+360
            svg.append(f'<text x="55" y="{top+30}" font-size="20">{title} · {facet} targets</text><text x="55" y="{top+55}" font-size="13">Median / IQR · {"SYNTHETIC DELAY + REAL I/O" if synthetic else "REAL FILE I/O ONLY"}</text>')
            xpos=lambda x:90+xs.index(x)*720/max(1,len(xs)-1)
            ypos=lambda y:bottom-y/maximum*(bottom-plot_top)
            for tick in range(5):
                value=maximum*tick/4;y=ypos(value)
                svg.append(f'<path d="M90 {y}H810" stroke="#dce4e7"/><text x="80" y="{y+4}" text-anchor="end" font-size="12">{value:.1f}</text>')
            for x in xs:svg.append(f'<text x="{xpos(x)}" y="{bottom+24}" font-size="13" text-anchor="middle">{x}</text>')
            svg.append(f'<text x="450" y="{bottom+53}" font-size="14" text-anchor="middle">{xkey.capitalize()} (count; discrete configurations)</text>')
            for j,name in enumerate(series):
                color=colors[j%len(colors)];line=sorted(p for p in points if p[1]==name)
                path=' '.join(('M' if i==0 else 'L')+f'{xpos(p[0])},{ypos(p[2])}' for i,p in enumerate(line))
                svg.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"/>')
                for x,_,med,q1,q3 in line:svg.append(f'<path d="M{xpos(x)} {ypos(q1)}V{ypos(q3)}" stroke="{color}" stroke-width="2"/><circle cx="{xpos(x)}" cy="{ypos(med)}" r="4" fill="{color}"/>')
                label=f'{name}% reads' if serieskey=='read' else name
                svg.append(f'<text x="835" y="{plot_top+j*25}" font-size="13" fill="{color}">{html.escape(label)}</text>')
        svg.append('</g></svg>');(folder/f'interaction-{metric}.svg').write_text(''.join(svg),encoding='utf-8')


if __name__=='__main__':render(sys.argv[1])
