"""Presentation chart styling applied to the existing, verified point tables."""
import csv
import hashlib
import html
import json
import math
import pathlib
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

ROOT=pathlib.Path(__file__).resolve().parents[1]
SOURCE=ROOT/'results/simple_graphs'
OUT=ROOT/'results/polished_graphs'
INK='#213440'; MUTED='#60727e'; GRID='#e3eaee'
BLUE='#5269a6'; ORANGE='#bd783e'; TEAL='#008a83'; PLUM='#925a7b'; GREY='#8b98a1'
LEFT,RIGHT,TOP,BOTTOM=180,1680,280,820

META={
1:('Throughput by worker count','90% reads · 3 files · uniform targets · 16,780 offered requests/s','Worker threads (log₂ scale)','Throughput (requests/s)'),
2:('Throughput by worker count','90% writes · 3 files · uniform targets · 16,780 offered requests/s','Worker threads (log₂ scale)','Throughput (requests/s)'),
3:('Unnecessary wake-ups by file count','Condition-variable pool · 32 workers · 50% reads · hotspot traffic','File count','Unnecessary returns / 1,000 requests'),
4:('CPU cost by file count','Condition-variable pool · 32 workers · 50% reads · hotspot traffic','File count','CPU time (s / 1,000 requests)'),
5:('CPU cost by file count','Condition-variable pool · 8 workers · 50% reads · uniform targets','File count','CPU time (s / 1,000 requests)'),
6:('CPU usage while no tasks arrive','Idle pool · 8 workers · 20-second windows · 8 logical CPUs','CPU use (% of machine capacity)',''),
7:('Threads created by workload size','3 files · 50% reads · uniform targets · matched traces','Requests submitted','Native experiment threads created'),
8:('Condition returns after File A is released','Files B and C remain busy · one waiting writer is eligible','Condition queue configuration','Condition wait returns'),
9:('CPU cost by worker count','90% reads · 3 files · uniform targets · 16,780 offered requests/s','Worker threads (log₂ scale)','CPU time (s / 1,000 requests)'),
10:('Throughput as offered load increases','3 files · 50% reads · uniform targets · 8 pooled workers','Offered request rate (requests/s)','Throughput (requests/s)'),
11:('Throughput by file-target concentration','3 files · 8 workers · 50% reads · 16,780 offered requests/s','Requests targeting File A (%)','Throughput (requests/s)'),
12:('Requested sleep and observed polling cycle','Periodic polling · 8 workers · 3 files · 50% reads','Requested polling sleep (ms)','Observed polling cycle (ms)'),
13:('Peak concurrency for reads and writes','Condition-variable pool · 3 files · 8 workers · uniform targets','Request type','Peak simultaneous file operations'),
14:('Completion delay as offered load increases','3 files · 50% reads · uniform targets · 8 pooled workers','Offered request rate (requests/s)','P95 delay from scheduled arrival (ms)'),
}

def txt(x,y,s,size=26,color=INK,weight=400,anchor='start',extra=''):
    return f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}" {extra}>{html.escape(str(s))}</text>'

def fmt(n):
    if abs(n)>=100:return f'{n:,.0f}'
    if n==int(n):return str(int(n))
    return f'{n:.3f}'.rstrip('0').rstrip('.') if abs(n)<1 else f'{n:.2f}'.rstrip('0').rstrip('.')

def marker(x,y,color,index,r=7):
    if index==1:return f'<rect x="{x-r}" y="{y-r}" width="{2*r}" height="{2*r}" fill="white" stroke="{color}" stroke-width="3"/>'
    if index==2:return f'<path d="M{x} {y-r-2}L{x+r+2} {y+r}H{x-r-2}Z" fill="white" stroke="{color}" stroke-width="3"/>'
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}" stroke="white" stroke-width="2"/>'

def style(label):
    if 'reference' in label:return GREY,1,'10 7'
    if label in ['Thread per request']:return PLUM,0,'none'
    if 'Condition' in label or 'Thread pool' in label or 'operation' in label:return TEAL,2,'3 7'
    if 'Polling' in label or 'Observed polling' in label or label=='Per file':return ORANGE,1,'12 6'
    return BLUE,0,'none'

def frame(number):
    title,subtitle,xlabel,ylabel=META[number]
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080" viewBox="0 0 1920 1080" role="img">',
         f'<title>{html.escape(title)}</title><desc>{html.escape(subtitle)}</desc>',
         '<rect width="1920" height="1080" fill="white"/>',
         f'<defs><clipPath id="plot"><rect x="{LEFT-12}" y="{TOP-10}" width="{RIGHT-LEFT+24}" height="{BOTTOM-TOP+22}"/></clipPath></defs>',
         '<g font-family="Segoe UI, Arial, sans-serif" style="font-variant-numeric:tabular-nums">',
         txt(128,96,title,45,weight=600),txt(128,145,subtitle,25,MUTED)]
    return svg

def footer(svg,number):
    svg.append(f'<path d="M128 972H1810" stroke="{GRID}" stroke-width="1.5"/>')
    note='Median of five runs · shaded range: middle 50%'
    side='Measured data · real 4 KiB file operations'
    if number==6:note='Median of five runs · thin lines: middle 50%';side='*Tiny CPU totals can round to zero'
    if number==8:note='One controlled, staged release per configuration';side='Observed condition returns, not timing results'
    if number==13:note='Median of the peak count in each of five runs';side='Peak concurrency, not average utilization'
    if number==7:note='Counts were identical across the five runs';side='Producer and runtime threads excluded'
    svg += [txt(128,1017,note,22,MUTED),txt(1810,1017,side,22,MUTED,anchor='end')]
    svg.append('</g></svg>')

def nice(maximum):
    raw=max(maximum,1e-6)*1.14/5;power=10**math.floor(math.log10(raw))
    step=next(n*power for n in [1,2,2.5,5,10] if n*power>=raw)
    return math.ceil(maximum*1.14/step)*step,step

def axes(svg,number,xmin,xmax,ymax,step,ticks,log=False):
    if log:
        lo,hi=-.08,6.08
        xp=lambda x:LEFT+(math.log2(x)-lo)/(hi-lo)*(RIGHT-LEFT)
    else:xp=lambda x:LEFT+(x-xmin)/(xmax-xmin)*(RIGHT-LEFT)
    yp=lambda y:BOTTOM-y/ymax*(BOTTOM-TOP)
    for i in range(round(ymax/step)+1):
        value=i*step;y=yp(value)
        svg.extend([f'<path d="M{LEFT} {y}H{RIGHT}" stroke="{GRID}" stroke-width="1.4"/>',txt(LEFT-25,y+9,fmt(value),25,MUTED,anchor='end')])
    svg.append(f'<path d="M{LEFT} {BOTTOM}H{RIGHT}" stroke="#9fadb5" stroke-width="1.6"/>')
    for value,label in ticks:
        x=xp(value);svg.extend([f'<path d="M{x} {BOTTOM}v7" stroke="#9fadb5" stroke-width="1.5"/>',txt(x,BOTTOM+46,label,25,MUTED,anchor='middle')])
    svg.extend([txt(LEFT,TOP-28,META[number][3],25,MUTED,500),txt((LEFT+RIGHT)/2,930,META[number][2],27,weight=500,anchor='middle')])
    return xp,yp

def legend(svg,labels):
    x=150
    for label in labels:
        color,index,dash=style(label)
        svg += [f'<path d="M{x} 205h56" stroke="{color}" stroke-width="4" stroke-linecap="round" stroke-dasharray="{dash}"/>',
                marker(x+28,205,color,index,6),txt(x+73,214,label,25)]
        x+=73+len(label)*13.0+78

def line_chart(number,rows):
    svg=frame(number);groups=defaultdict(list)
    for r in rows:
        groups[r['series']].append(dict(x=float(r['x']),y=float(r['y']),low=float(r['q1']),high=float(r['q3']),n=int(r['n'])))
    log=number in [1,2,9]
    if log:xmin,xmax,ticks=1,64,[1,2,4,8,16,32,64]
    elif number in [3,4,5]:xmin,xmax,ticks=0,33,[1,3,8,16,32]
    elif number==7:xmin,xmax,ticks=0,22000,[0,5000,10000,15000,20000]
    elif number in [10,14]:xmin,xmax,ticks=0,18000,[0,4000,8000,12000,16000]
    elif number==11:xmin,xmax,ticks=0,105,[0,20,40,60,80,100]
    else:xmin,xmax,ticks=0,55,[1,5,10,25,50]
    high=max(p['high'] for pts in groups.values() for p in pts)
    ymax,step=(20000,5000) if number in [1,2,10,11] else nice(high)
    if number==12:ymax,step=80,20
    legend(svg,groups)
    xp,yp=axes(svg,number,xmin,xmax,ymax,step,[(v,fmt(v)) for v in ticks],log)
    svg.append('<g clip-path="url(#plot)">')
    for label,points in groups.items():
        points.sort(key=lambda p:p['x']);color,index,dash=style(label)
        if all(p['n']>=5 for p in points) and any(p['low']!=p['high'] for p in points):
            outline=[(xp(p['x']),yp(p['high'])) for p in points]+[(xp(p['x']),yp(p['low'])) for p in reversed(points)]
            polygon=' '.join(f'{x},{y}' for x,y in outline)
            svg.append(f'<polygon points="{polygon}" fill="{color}" opacity="0.09"/>')
        path=' '.join(('M' if i==0 else 'L')+f'{xp(p["x"])},{yp(p["y"])}' for i,p in enumerate(points))
        svg.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="4.3" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="{dash}"/>')
        for p in points:svg.append(marker(xp(p['x']),yp(p['y']),color,index,7.5))
    svg.append('</g>')
    # End values help reading without clutter when curves finish far enough apart.
    ends=[(yp(pts[-1]['y']),pts[-1],style(label)[0]) for label,pts in groups.items()]
    separated=all(abs(a[0]-b[0])>34 for i,a in enumerate(ends) for b in ends[i+1:])
    if separated:
        for y,p,color in ends:
            svg.append(txt(xp(p['x'])+18,min(BOTTOM-4,max(TOP+5,y+9)),fmt(p['y']),24,color,600,
                           extra='paint-order="stroke" stroke="white" stroke-width="6" stroke-linejoin="round"'))
    footer(svg,number);return svg

def idle_chart(rows,summary):
    svg=frame(6)
    labels={'B':'Busy waiting','C':'Polling (10 ms)','D3':'Condition variables'}
    xs=lambda v:440+v/100*1170
    for v in [0,25,50,75,100]:
        x=xs(v);svg.extend([f'<path d="M{x} 305V815" stroke="{GRID}" stroke-width="1.4"/>',txt(x,865,f'{v}%',25,MUTED,anchor='middle')])
    for i,r in enumerate(rows):
        y=380+i*180;value=float(r['cpu_percent']);color=[BLUE,ORANGE,TEAL][i]
        s=summary[(r['case'],r['source_metric'])];factor=float(r['factor']);lo=float(s['q1'])*factor;hi=float(s['q3'])*factor
        svg.extend([txt(128,y+10,labels[r['strategy']],29,weight=500),
                    f'<rect x="440" y="{y-32}" width="{xs(value)-440}" height="64" fill="{color}"/>'])
        if hi>lo:svg.append(f'<path d="M{xs(lo)} {y}H{xs(hi)} M{xs(lo)} {y-12}V{y+12} M{xs(hi)} {y-12}V{y+12}" stroke="{INK}" stroke-width="2.4"/>')
        display='0.00%*' if value==0 else f'{value:.2f}%'
        svg.append(txt(max(xs(hi)+24,465),y+10,display,29,color,600))
    svg.append(txt(1025,930,META[6][2],27,weight=500,anchor='middle'))
    footer(svg,6);return svg

def count_chart(number,rows):
    svg=frame(number)
    ticks=[(1,'Global'),(2,'Per file'),(3,'Per file + operation')] if number==8 else [(1,'100% writes'),(2,'100% reads')]
    ymax,step=(4,1) if number==8 else (9,1)
    xp,yp=axes(svg,number,0,4 if number==8 else 3,ymax,step,ticks)
    if number==8:
        for i,(kind,label,color) in enumerate([('useful','Admitted after return',TEAL),('unnecessary','Returned to waiting',ORANGE)]):
            lx=150+i*540
            svg.extend([f'<rect x="{lx}" y="189" width="28" height="28" fill="{color}"/>',txt(lx+45,213,label,25)])
            for j,strategy in enumerate(['D1','D2','D3']):
                row=next(r for r in rows if r['strategy']==strategy and r['kind']==kind)
                value=int(row['count']);x=xp(j+1)+(i-.5)*105;top=yp(value)
                svg.extend([f'<rect x="{x-43}" y="{top}" width="86" height="{BOTTOM-top}" fill="{color}"/>',txt(x,top-17,str(value),28,color,600,'middle')])
    else:
        for x,r in enumerate(rows,1):
            value=float(r['peak_simultaneous_operations']);top=yp(value)
            svg.extend([f'<rect x="{xp(x)-107}" y="{top}" width="214" height="{BOTTOM-top}" fill="{TEAL}"/>',txt(xp(x),top-22,fmt(value),32,TEAL,600,'middle')])
    footer(svg,number);return svg

def build():
    OUT.mkdir(parents=True,exist_ok=True)
    for folder in ['svg','data']:(OUT/folder).mkdir(exist_ok=True)
    first=json.loads((SOURCE/'data/catalog.json').read_text())
    more=json.loads((SOURCE/'more_graphs/data/catalog.json').read_text())['graphs']
    entries=[(SOURCE,e) for e in first]+[(SOURCE/'more_graphs',e) for e in more]
    with (ROOT/'results/presentation/run-20261201-174009/summary.csv').open() as f:summary={(r['case'],r['metric']):r for r in csv.DictReader(f)}
    converter=shutil.which('rsvg-convert');assert converter
    catalog=[]
    for parent,entry in sorted(entries,key=lambda p:p[1]['name']):
        name=entry['name'];number=int(name[:2]);source=parent/entry['data']
        with source.open() as f:rows=list(csv.DictReader(f))
        if number==6:svg=idle_chart(rows,summary)
        elif number in [8,13]:svg=count_chart(number,rows)
        else:svg=line_chart(number,rows)
        vector=OUT/'svg'/(name+'.svg');png=OUT/(name+'.png');data=OUT/'data'/(name+'.csv')
        vector.write_text(''.join(svg),encoding='utf-8');ET.parse(vector)
        subprocess.run([converter,'-o',str(png),str(vector)],check=True,timeout=30)
        assert struct.unpack('>II',png.read_bytes()[16:24])==(1920,1080)
        shutil.copyfile(source,data)
        assert hashlib.sha256(source.read_bytes()).digest()==hashlib.sha256(data.read_bytes()).digest()
        catalog.append(dict(id=number,title=META[number][0],file=name+'.png',svg='svg/'+name+'.svg',data='data/'+name+'.csv',
                            source_table=str(source.relative_to(ROOT)).replace('\\','/'),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                            x_scale='log2' if number in [1,2,9] else 'linear'))
        print('Rendered',name,flush=True)
    (OUT/'data/catalog.json').write_text(json.dumps(catalog,indent=2))
    from graph_guide import write_guide
    write_guide(OUT,catalog,summary)
    (OUT/'README.md').write_text('''# Presentation graphs

All 14 graphs use the same restrained chart design: clear axes, readable labels, consistent series colors and markers, and measured values. Original data tables are copied without changing any values.

Start with **Graph_Guide.docx** (Word) or **Graph_Guide.html** (browser). The guide explains each graph, rates its usefulness, and recommends a short class-presentation sequence. SVGs are in `svg/`; exact point tables and source hashes are in `data/`.

Worker-count charts 01/02/09 use an explicitly labelled log₂ x axis, so doubling steps 1/2/4/8/16/32/64 are equally spaced. Other axes are linear. All y axes start at zero. Light shaded bands show the middle half of five run-level results; these are not confidence intervals or new observations. Plot 08 is a single staged event and 12 includes a labelled derived reference line. No curves are smoothed and no new experiments were run.

Regenerate from the workspace root with `python tools/polish_graphs.py`.
''',encoding='utf-8')
    verify_and_package(catalog,summary)
    print('Finished:',OUT)

def verify_and_package(catalog,summary):
    points=0
    for graph in catalog:
        data=OUT/graph['data'];original=ROOT/graph['source_table']
        assert hashlib.sha256(data.read_bytes()).hexdigest()==graph['source_sha256']
        assert data.read_bytes()==original.read_bytes()
        ET.parse(OUT/graph['svg'])
        assert struct.unpack('>II',(OUT/graph['file']).read_bytes()[16:24])==(1920,1080)
        with data.open() as f:rows=list(csv.DictReader(f))
        for r in rows:
            if 'case' not in r or not r['case']:continue
            metric=r.get('metric',r.get('source_metric'));source=summary[(r['case'],metric)]
            if 'y' in r:value=float(r['y'])
            elif 'cpu_percent' in r:value=float(r['cpu_percent'])/float(r['factor'])
            else:value=float(r['peak_simultaneous_operations'])
            assert abs(value-float(source['median']))<1e-8
            points+=1
    doc=OUT/'Graph_Guide.docx'
    with zipfile.ZipFile(doc) as z:
        assert z.testzip() is None
        for name in z.namelist():ET.fromstring(z.read(name))
        body=z.read('word/document.xml').decode('utf-8')
        assert all(g['file'] in body for g in catalog)
    guide=json.loads((OUT/'data/guide-content.json').read_text())
    assert len(guide['graphs'])==14
    (OUT/'data/verification.json').write_text(json.dumps(dict(figure_count=len(catalog),svg_xml_passed=True,
        png_size=[1920,1080],source_table_hashes_identical=True,measured_points_checked=points,
        guide_formats=['docx','html'],docx_package_xml_passed=True,all_14_graphs_discussed=True),indent=2))
    with zipfile.ZipFile(OUT.with_suffix('.zip'),'w',zipfile.ZIP_DEFLATED) as z:
        for p in sorted(OUT.rglob('*')):
            if p.is_file():z.write(p,p.relative_to(OUT))
    with zipfile.ZipFile(OUT.with_suffix('.zip')) as z:assert z.testzip() is None
    print('Verified',len(catalog),'figures,',points,'source points, Word document and ZIP.')

if __name__=='__main__':build()
