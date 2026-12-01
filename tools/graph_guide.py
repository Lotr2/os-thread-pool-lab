"""Word and browser guides generated from the same fourteen chart descriptions."""
import csv
import datetime as dt
import html
import json
import zipfile
from xml.sax.saxutils import escape


def write_guide(out,catalog,summary):
    lookup={g['id']:g for g in catalog}
    tables={i:list(csv.DictReader((out/g['data']).open())) for i,g in lookup.items()}
    def p(i,series,x):
        matches=[r for r in tables[i] if r.get('series')==series and abs(float(r['x'])-x)<1e-7]
        assert len(matches)==1,(i,series,x)
        return float(matches[0]['y'])
    def ends(i,series):
        r=sorted((r for r in tables[i] if r.get('series')==series),key=lambda r:float(r['x']))
        return float(r[0]['y']),float(r[-1]['y'])
    f=lambda n:f'{n:,.0f}' if abs(n)>=100 else f'{n:.3f}'.rstrip('0').rstrip('.')
    descriptions=[
        dict(id=1,rating='Supporting',decision='Use one worker-count chart; avoid spending long on both 01 and 02.',
             axes='Worker threads versus completed requests per second. Lines compare busy waiting, polling, and the condition-variable pool. The mix is 90% reads.',
             finding=f'The condition-variable pool reaches {f(p(1,"Condition variables",8))} requests/s at eight workers, then drops to {f(p(1,"Condition variables",64))} at 64. Polling becomes slower as worker count grows in this workload.',
             meaning='More available worker threads do not guarantee more useful parallel work. This is useful evidence against choosing a large pool simply because more threads are available.',
             caution='The offered rate is 16,780 requests/s, so the plateau does not establish the maximum service capacity. Some early IQR bands are wide. The worker-count axis is log₂, with one doubling per tick.'),
        dict(id=2,rating='Supporting',decision='Use with 01 only if the read/write interaction is an important part of your explanation.',
             axes='The same worker-count comparison, now with 90% writes and 10% reads.',
             finding=f'The condition-variable pool rises from {f(p(2,"Condition variables",1))} requests/s at one worker to {f(p(2,"Condition variables",8))} at eight, then falls to {f(p(2,"Condition variables",64))} at 64.',
             meaning='Write-heavy traffic can also benefit from a moderate pool: writes to different files can overlap. Very large pools can still add overhead. This contradicts a blanket claim that adding workers must hurt write-heavy traffic.',
             caution='Compare with 01 at the same worker count, not by assuming every difference comes from the number of readers. Both are finite offered-load tests, and throughput can be limited by that offered load.'),
        dict(id=3,rating='Core',decision='A strong main-result graph: it measures the notification work the experiment is about.',
             axes='File count versus unnecessary condition returns per 1,000 completed requests. Every line is a condition-variable pool; only condition grouping changes. There are 32 workers and hotspot traffic.',
             finding=f'At three files, the global condition produces about {f(p(3,"Global condition",3))} unnecessary returns per 1,000 requests. Per-file/per-operation conditions produce {f(p(3,"Per file + operation",3))}.',
             meaning='A shared condition can notify workers whose own predicates remain false. Splitting conditions can reduce that repeated return-and-wait cycle. A value above 1,000 is possible because one task can re-wait multiple times.',
             caution='These are instrumented logical condition returns, not OS context switches. At one file, global and per-file grouping are equivalent. Hotspot probability changes somewhat with file count because the generator uses a fixed forced-hot mixture weight; compare configurations within each file count.'),
        dict(id=4,rating='Core',decision='Show after 03: it connects unnecessary notifications to an actual CPU cost.',
             axes='File count versus process CPU seconds per 1,000 completed requests. The three lines use condition variables with different grouping, at 32 workers and hotspot traffic.',
             finding=f'At three files, CPU cost is {f(p(4,"Global condition",3))} seconds/1,000 requests for global grouping, versus {f(p(4,"Per file + operation",3))} for per-file/per-operation grouping.',
             meaning='In this contested workload, precise notification has a substantial practical benefit, alongside the reduction in unnecessary returns in graph03.',
             caution='CPU seconds sum processor work across cores. They are not wall-clock request latency or energy. This compares complete implementations with common writer preference; it does not isolate each individual bookkeeping instruction.'),
        dict(id=5,rating='Qualification',decision='Show briefly to keep the conclusion honest. It is not a strong universal ranking.',
             axes='CPU cost versus file count, with uniform targets and eight workers. All lines still use condition variables.',
             finding=f'At eight files, global grouping uses {f(p(5,"Global condition",8))} CPU seconds/1,000 requests, while per-file/per-operation grouping uses {f(p(5,"Per file + operation",8))}. Several other points are close or have overlapping ranges.',
             meaning='More conditions do not automatically minimize CPU cost. When there is less useful selective-wakeup work to save, the extra structures and bookkeeping need not pay off.',
             caution='This graph changes both worker count and target distribution relative to 04. The 04-to-05 difference is not a controlled test of target distribution alone. Treat close or overlapping points as inconclusive rather than declaring a unique winner.'),
        dict(id=6,rating='Core',decision='One of the clearest classroom comparisons; the practical difference is immediately visible.',
             axes='Waiting strategy versus the experiment process’s share of the machine’s total logical CPU capacity. No requests arrive during each 20-second window.',
             finding='Busy waiting used a median 76.59% of the eight-logical-CPU machine. Polling used about 0.039%; the condition-variable median was recorded as zero at the available counter resolution.',
             meaning='Repeatedly checking an empty queue consumes CPU even when no tasks can be completed. Blocking workers avoids that busy-check loop.',
             caution='A displayed zero does not mean literally zero instructions or zero electricity. These are native-process CPU measurements, not whole-machine power or energy measurements. This graph describes idle traffic, not every loaded workload.'),
        dict(id=7,rating='Skip main talk',decision='Mostly illustrative. Explain the count verbally, or use as backup if somebody asks how the modes differ.',
             axes='Submitted requests versus native experiment threads created. A new thread per request is compared with a fixed eight-worker pool.',
             finding='The baseline creates one thread for every request; the pool creates eight across all three workload sizes. This is what those modes are configured to do.',
             meaning='It makes thread reuse concrete, but does not establish that the reduction improves performance. Graph10 measures an actual throughput consequence and is usually more useful.',
             caution='Do not present this as an unexpected discovery or proof that a pool always uses less CPU or memory. Runtime and producer threads are excluded from the counts.'),
        dict(id=8,rating='Core',decision='The best graph for explaining the condition-queue mechanism before showing larger benchmark sweeps.',
             axes='Condition grouping versus the number of returns from a condition wait after only File A is released. Bars separate workers admitted from workers that return to waiting.',
             finding='One writer can proceed. Global grouping causes four returns: one admitted and three re-waits. Per-file grouping causes two: one admitted and one re-wait. Per-file/per-operation grouping causes one admitted return.',
             meaning='The notification should reach a worker whose own eligibility predicate can become true. A more specific condition avoids waking unrelated operations in this staged case.',
             caution='This is one real, controlled event per configuration. Gates deliberately keep B/C busy and all designated waiters are verified queued first. It is a mechanism demonstration, not a statistically repeated performance or immediate-CPU-scheduling claim.'),
        dict(id=9,rating='Supporting',decision='Useful beside 01 when explaining CPU efficiency. Otherwise keep it as backup.',
             axes='Worker count versus CPU seconds per 1,000 requests for the same 90%-read workload as graph01.',
             finding=f'Busy waiting rises from {f(p(9,"Busy waiting",1))} CPU seconds/1,000 requests at one worker to {f(p(9,"Busy waiting",64))} at 64. The condition-variable pool changes from {f(p(9,"Condition variables",1))} to {f(p(9,"Condition variables",64))}.',
             meaning='A larger pool can spend more CPU without completing more work. Read together with throughput, this distinguishes resource cost from speed.',
             caution='Polling can use less CPU per task while delivering poor throughput or long waits. Do not pick a winner from this one metric. Points are run-level medians with visible middle-half ranges, not proofs of universal superiority.'),
        dict(id=10,rating='Core',decision='A clear performance reason for studying reuse; use instead of the largely predictable count graph07.',
             axes='Planned offered requests per second versus achieved throughput. A native thread per request is compared with an eight-worker condition-variable pool, using the same blocking admission rules.',
             finding=f'At an offered rate of 16,780/s, the baseline completes a median {f(p(10,"Thread per request",16780))}/s; the pool completes {f(p(10,"Condition-variable pool",16780))}/s. Both keep up at the lowest offered rate.',
             meaning='The implementations respond differently as demand increases. Reuse sustains the higher tested offered load in these finite runs.',
             caution='Only three offered rates were tested, so this is not a finely located saturation threshold. All requests eventually completed without cap/rejection. The producer can be late, especially in the baseline; graph14 exposes that delay. This does not isolate thread-creation instructions as the only cause.'),
        dict(id=11,rating='Optional',decision='Interesting but harder to interpret cleanly. Use only if you have time to discuss an unexpected result.',
             axes='The actual percentage of requests targeting File A versus throughput, with three files, eight workers and balanced reads/writes. The three input distributions yield approximately 33%, 87% and 100% File A traffic.',
             finding=f'The condition-variable pool drops from {f(ends(11,"Condition variables")[0])}/s to {f(ends(11,"Condition variables")[1])}/s as traffic concentrates. Polling instead rises from {f(ends(11,"Polling (10 ms)")[0])}/s to {f(ends(11,"Polling (10 ms)")[1])}/s in these runs.',
             meaning='Target concentration changes the bottleneck and can change a mode’s relative behavior. It is a useful counterexample to claiming that condition variables always win or hotspots always affect every strategy in the same direction.',
             caution='The experiment does not isolate why polling improves here. Batching, monitor contention and dispatch interactions are possible explanations, not measured causal conclusions. Avoid inventing a mechanism from the shape of three points.'),
        dict(id=12,rating='Supporting',decision='A clear additional OS observation, but secondary to the central condition-variable comparison.',
             axes='Requested polling sleep interval versus the observed mean cycle duration. The grey diagonal is the requested value, a reference rather than measured data.',
             finding=f'Requesting 1 ms gives an observed mean cycle of {f(p(12,"Observed polling cycle",1))} ms. Requests of 5 and 10 ms also give approximately 15.7–15.8 ms; the 50 ms setting gives {f(p(12,"Observed polling cycle",50))} ms.',
             meaning='A configured wait interval and observed progress interval need not match. This helps explain why changing a polling parameter may have less effect than expected.',
             caution='The cycle includes sleep plus monitor reacquisition. This is not an isolated measurement of operating-system timer resolution or sleep accuracy. It is specific to the measured platform and workload.'),
        dict(id=13,rating='Core teaching',decision='Use early to establish the access rules. Clear evidence, though not a novel performance discovery.',
             axes='Pure-write versus pure-read workload, showing median peak simultaneous operations in an eight-worker condition-variable pool with three files.',
             finding='The write-only runs reached three simultaneous operations; the read-only runs reached eight. The busy/polling diagnostic runs also reached these same peaks.',
             meaning='Multiple readers may share a file, so file count is not a global reader limit. Writers are exclusive per file; three simultaneous writers require useful work on three distinct files.',
             caution='These are observed peak counts, not time-averaged utilization. Concentrating every write on one file would reduce the possible writer overlap to one. This graph explains the rules rather than ranking waiting mechanisms.'),
        dict(id=14,rating='Backup',decision='Use with 10 if you need to explain producer delay; otherwise it repeats part of the load story with a harder metric.',
             axes='Offered request rate versus P95 completion delay measured from scheduled arrival. The plotted P95 values are calculated per run, then summarized by the median of five runs.',
             finding=f'At 16,780 offered requests/s, the baseline’s scheduled-arrival-relative P95 is {f(p(14,"Thread per request",16780))} ms, versus {f(p(14,"Condition-variable pool",16780))} ms for the pool.',
             meaning='Late submission is part of what a request experiences relative to the intended arrival schedule. Measuring only from actual acceptance would hide much of the baseline’s delay.',
             caution='This is not just file-admission delay, nor a percentile of all requests pooled across the five runs. It combines producer lateness, startup/queueing, admission and operation time. Introduce that definition before showing it.'),
    ]
    for d in descriptions:
        d.update(file=lookup[d['id']]['file'],title=lookup[d['id']]['title'])
    intro='This guide evaluates the fourteen graphs for a 20-minute operating-systems class presentation. A visually clean graph is not automatically strong evidence: the recommendations distinguish a clear measured result, an illustrative access rule, a useful qualification, and a graph that takes more explanation than it earns.'
    rules=[
        'Graphs 03–05 all use the semaphore-based condition-variable pool. Their lines change condition grouping. Graphs 03/04 use 32 workers with hotspot traffic; graph05 uses eight workers with uniform traffic. The 04-to-05 contrast changes both settings.',
        'Throughput is completed work per elapsed second. CPU seconds are processor work summed across cores. Unnecessary returns are logical condition events, not OS context switches. Peak concurrency is not average utilization.',
        'Most plots show medians of five independent runs. Shaded bands are the middle half of those run-level values, not confidence intervals. Close or overlapping bands weaken a ranking claim. Graph08 is a single staged observation.',
        'Worker-count plots 01/02/09 use a labelled log₂ x axis to keep 1/2/4/8/16/32/64 readable. Each tick doubles the count. Other axes are linear; every y axis begins at zero. Straight segments join tested settings; no intermediate values were measured.',
        'The tests use finite traces and buffered real file operations, not pure physical-storage measurements or proofs of indefinite steady-state capacity. Every retained task completed, but finite completion does not prove starvation freedom.',
    ]
    sequence='A focused order is 13 → 10 → 06 → 08 → 03 → 04. That moves from access rules, to reuse, to waiting cost, to selective notification, to its CPU consequence. Briefly mention graph05 as the qualification: more conditions do not always pay off. If seven charts are too many, use 08 to explain the mechanism and keep 03 as backup.'
    timing='Allow about 3 minutes for the file-access problem, 4 for the monitor/condition-variable mechanism, 3 for a live demo, 7–8 for the selected charts, and 2–3 for conclusions/questions. Do not try to show all fourteen. Graph07 is the easiest cut; 11 and 14 usually belong in backup.'
    content=dict(title='Graph guide: what the results do and do not show',intro=intro,rules=rules,sequence=sequence,timing=timing,graphs=descriptions)
    (out/'data/guide-content.json').write_text(json.dumps(content,indent=2),encoding='utf-8')
    write_html(out,content)
    write_docx(out,content)


def write_html(out,c):
    e=html.escape
    parts=['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Graph guide</title><style>',
           'body{margin:0;background:#f3f6f7;color:#213440;font:17px/1.65 "Segoe UI",Arial,sans-serif}main{max-width:1040px;margin:40px auto;padding:48px 60px;background:white}h1{font-size:34px;line-height:1.25;margin:0 0 20px}h2{font-size:25px;line-height:1.35;margin:34px 0 12px}h3{font-size:20px}p{margin:12px 0}a{color:#007d77}table{width:100%;border-collapse:collapse;font-size:15px}th,td{padding:11px 12px;text-align:left;border-bottom:1px solid #dfe7eb;vertical-align:top}th{background:#f3f6f7}section{border-top:1px solid #dfe7eb;margin-top:35px;padding-top:8px}.rating{color:#007d77;font-weight:650}.label{font-weight:650}img{width:100%;height:auto;display:block;margin:16px 0}summary{cursor:pointer;color:#007d77}li{margin:10px 0}.links{font-size:15px}nav{border-left:3px solid #008a83;padding-left:20px;margin:25px 0}@media(max-width:700px){main{padding:25px 20px;margin:0}table{font-size:13px}th,td{padding:8px}}@media print{body{background:white}main{margin:0;padding:0}details{display:none}section{break-inside:avoid}a{color:inherit}}',
           '</style></head><body><main>',f'<h1>{e(c["title"])}</h1><p>{e(c["intro"])}</p>',
           '<h2>What is worth showing?</h2><table><thead><tr><th>Graph</th><th>Assessment</th><th>Use in class</th></tr></thead><tbody>']
    for d in c['graphs']:parts.append(f'<tr><td><a href="#g{d["id"]:02d}">{d["id"]:02d} — {e(d["title"])}</a></td><td>{e(d["rating"])}</td><td>{e(d["decision"])}</td></tr>')
    parts.extend(['</tbody></table>','<h2>Suggested selection</h2>',f'<nav><p>{e(c["sequence"])}</p><p>{e(c["timing"])}</p></nav>',
                  '<h2>Read the graphs correctly</h2><ul>'])
    parts.extend(f'<li>{e(rule)}</li>' for rule in c['rules']);parts.append('</ul>')
    for d in c['graphs']:
        parts.extend([f'<section id="g{d["id"]:02d}"><h2>{d["id"]:02d}. {e(d["title"])}</h2>',
                      f'<p class="rating">{e(d["rating"])} — {e(d["decision"])}</p>',
                      f'<p class="links"><a href="{e(d["file"])}">Open PNG</a> · <a href="svg/{e(d["file"][:-4])}.svg">Open SVG</a></p>',
                      f'<details><summary>Show this graph</summary><img src="{e(d["file"])}" alt="{e(d["axes"])}"></details>'])
        for key,label in [('axes','What is compared'),('finding','Measured result'),('meaning','What it supports'),('caution','What to avoid claiming')]:
            parts.append(f'<p><span class="label">{label}.</span> {e(d[key])}</p>')
        parts.append('</section>')
    parts.extend(['<p>Source: completed run set run-20261201-174009. Exact points, source paths and hashes are in data/catalog.json.</p>','</main></body></html>'])
    (out/'Graph_Guide.html').write_text(''.join(parts),encoding='utf-8')


def write_docx(out,c):
    W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    def run(s,bold=False):return '<w:r>'+('<w:rPr><w:b/></w:rPr>' if bold else '')+'<w:t xml:space="preserve">'+escape(s)+'</w:t></w:r>'
    def para(s='',style=None):return '<w:p>'+('<w:pPr><w:pStyle w:val="'+style+'"/></w:pPr>' if style else '')+run(s)+'</w:p>'
    def labelled(label,s):return '<w:p>'+run(label+' ',True)+run(s)+'</w:p>'
    body=[para(c['title'],'Title'),para(c['intro']),para('Recommended selection','Heading1'),para(c['sequence']),para(c['timing']),para('All graphs at a glance','Heading1')]
    table=['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders><w:bottom w:val="single" w:sz="4" w:color="DCE5EA"/><w:insideH w:val="single" w:sz="4" w:color="DCE5EA"/></w:tblBorders><w:tblCellMar><w:top w:w="90" w:type="dxa"/><w:left w:w="100" w:type="dxa"/><w:bottom w:w="90" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr>']
    for i,row in enumerate([['Graph','Assessment','Use in class']]+[[f'{d["id"]:02d} — {d["title"]}',d['rating'],d['decision']] for d in c['graphs']]):
        table.append('<w:tr>'+('<w:trPr><w:tblHeader/></w:trPr>' if i==0 else ''))
        for value in row:
            table.append('<w:tc><w:tcPr>'+('<w:shd w:fill="EDF3F5"/>' if i==0 else '')+'</w:tcPr>'+para(value)+'</w:tc>')
        table.append('</w:tr>')
    table.append('</w:tbl>');body+=table
    body.append(para('Definitions and limits','Heading1'))
    body.extend(para(rule) for rule in c['rules'])
    body.append(para('Graph-by-graph notes','Heading1'))
    for d in c['graphs']:
        body.extend([para(f'{d["id"]:02d}. {d["title"]}','Heading2'),labelled('Assessment:',d['rating']+'. '+d['decision']),para(d['file'],'Caption')])
        body.extend(labelled(label,d[key]) for key,label in [('axes','What is compared:'),('finding','Measured result:'),('meaning','What it supports:'),('caution','What to avoid claiming:')])
    body.append(para('Source: run-20261201-174009. Point tables and hashes are preserved in data/. No benchmark data was changed by this visual revision.','Caption'))
    body.append('<w:sectPr><w:footerReference w:type="default" r:id="footer"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:footer="500"/></w:sectPr>')
    document=f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>'+''.join(body)+'</w:body></w:document>'
    styles=f'''<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/><w:color w:val="213440"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="280" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style><w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:pPr><w:spacing w:after="220"/><w:keepNext/></w:pPr><w:rPr><w:sz w:val="40"/><w:b/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:keepNext/><w:spacing w:before="260" w:after="140"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="31"/><w:color w:val="007D77"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="27"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:rPr><w:sz w:val="19"/><w:color w:val="60727E"/></w:rPr></w:style></w:styles>'''
    package_rels='<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="document" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    document_rels='<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="styles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/><Relationship Id="footer" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/></Relationships>'
    types='<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>'
    footer=f'<w:ftr xmlns:w="{W}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr>'+run('Graph guide · ')+ '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> PAGE </w:instrText></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>'
    parts={'[Content_Types].xml':types,'_rels/.rels':package_rels,'word/document.xml':document,'word/styles.xml':styles,'word/_rels/document.xml.rels':document_rels,'word/footer1.xml':footer}
    import xml.etree.ElementTree as ET
    for value in parts.values():ET.fromstring(value)
    with zipfile.ZipFile(out/'Graph_Guide.docx','w',zipfile.ZIP_DEFLATED) as z:
        for name,value in parts.items():z.writestr(name,value.encode('utf-8'))
