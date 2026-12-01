"""Audit saved provenance, aggregates, notifications, and representative request files."""
import argparse
import csv
import hashlib
import json
import pathlib
import statistics
from collections import defaultdict
from presentation_collect import write_csv, digest

def verify(root):
    plan=json.loads((root/'plan.json').read_text());records=[];diagnostics=[];paired=defaultdict(set)
    native=json.loads((root/'machine.json').read_text())['source_sha256']
    workspace=root.parents[2]
    assert all(digest(workspace/path)==sha for path,sha in native.items()),'Native source/binary differs from retained run fingerprint'
    for case in plan['cases']:
        cfg=case['config'];index=case['case']
        for repeat in range(plan['repeats']):
            folder=root/'raw'/f'case-{index:03d}-rep-{repeat}';record=json.loads((folder/'record.json').read_text());m=record['metrics']
            assert record['status']=='valid' and m['errors']==m['rejected']==0 and m['accepted']==m['completed']==cfg['requests']
            assert digest(folder/'trace.csv')==record['trace_sha256']
            key=tuple((k,str(cfg.get(k,default))) for k,default in [('files',3),('requests',120),('read',50),('rate',80),('pattern','steady'),('concentration',0)])+(('seed',record['seed']),)
            paired[key].add(record['trace_sha256'])
            with (folder/'conditions.csv').open() as f:conditions=list(csv.DictReader(f))
            assert sum(int(c['useful']) for c in conditions)==m['useful_wakes']
            assert sum(int(c['unnecessary']) for c in conditions)==m['unnecessary_wakes']
            assert sum(int(c['returns']) for c in conditions)==m['wait_returns']
            assert m['wait_returns']>=m['useful_wakes']+m['unnecessary_wakes']
            diagnostics.append(dict(case=index,repeat=repeat,strategy=cfg['strategy'],files=cfg['files'],workers=cfg['workers'],read=cfg['read'],
                                    useful_returns=m['useful_wakes'],unnecessary_returns=m['unnecessary_wakes'],
                                    terminal_returns=m['wait_returns']-m['useful_wakes']-m['unnecessary_wakes'],
                                    signals=m['signals'],signals_without_waiters=sum(int(c['empty_signals']) for c in conditions),
                                    file_queues_used=sum(int(c['peak_waiters'])>0 for c in conditions if c['condition']!='task'),
                                    peak_waiter_nodes=m['peak_waiter_gate_semaphores'],
                                    sizeof_condition=m['condition_object_bytes'],sizeof_waiter=m['waiter_bytes']))
            records.append(dict(run_id=f'case-{index:03d}-rep-{repeat}',experiment=case['experiments'],policy='writer preference; FIFO condition recipient selection; competitive B/C reservation',cache='buffered warm OS cache; no fsync/cache eviction',**record))
    assert all(len(v)==1 for v in paired.values()),'Matched trace hashes differ'
    with (root/'runs.csv').open() as f:runs=list(csv.DictReader(f))
    with (root/'summary.csv').open() as f:summary=list(csv.DictReader(f))
    grouped=defaultdict(list)
    for row in runs:grouped[int(row['case'])].append(row)
    checked=0
    for row in summary:
        values=[float(r[row['metric']]) for r in grouped[int(row['case'])] if r.get(row['metric']) not in ('',None)]
        assert len(values)==int(row['n'])
        if values:assert abs(statistics.median(values)-float(row['median']))<1e-8
        checked+=1
    request_checks=0
    for case in plan['cases'][::10]:
        folder=root/'raw'/f'case-{case["case"]:03d}-rep-0'
        with (folder/'requests.csv').open() as f:rows=list(csv.DictReader(f))
        expected=case['config']['requests'];ids={int(r['id']) for r in rows}
        assert len(rows)==len(ids)==expected and ids==set(range(1,expected+1))
        if rows:
            latency=sorted(float(r['latency_ms']) for r in rows);native=json.loads((folder/'summary.json').read_text())
            assert abs(latency[int(.95*(len(rows)-1))]-native['latency_p95_ms'])<.01
        request_checks+=1
    extras=[]
    for pattern in ['sampled-*','fairness-*','demo-*','ordered-*','focused-*','pilot-*','warm-*']:
        for folder in sorted((root/'raw').glob(pattern)):
            metadata=folder/'record.json'
            command=folder/'command.json'
            extras.append(dict(path=str(folder.relative_to(root)),metadata=json.loads(metadata.read_text()) if metadata.exists() else None,
                               command=json.loads(command.read_text()) if command.exists() else None))
    (root/'manifest.json').write_text(json.dumps(dict(run_set_id=root.name,machine='machine.json',source='../../../tools/presentation_collect.py',measurement_runs=records,supplementary_runs=extras),indent=2))
    write_csv(root/'notification-diagnostics.csv',diagnostics)
    result=dict(valid_retained_runs=len(records),trace_hash_groups_checked=len(paired),summary_cells_checked=checked,
                representative_request_files_checked=request_checks,notification_accounting_runs_checked=len(diagnostics),status='passed')
    figures=json.loads((root/'graph-catalog.json').read_text())
    import struct,xml.etree.ElementTree as ET
    for fig in figures:
        ET.parse(root/fig['svg'])
        assert (root/fig['data']).exists()
        assert struct.unpack('>I',(root/fig['png']).read_bytes()[16:20])[0]>=1800
        assert 'No valid measurements available' not in (root/fig['svg']).read_text(encoding='utf-8')
    assert all(any(f['id']==f'G{i:02d}' for f in figures) for i in range(1,18))
    result.update(figure_pairs_checked=len(figures),all_G01_G17_present=True,native_fingerprint_matches=True)
    (root/'verification.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args();verify(pathlib.Path(a.root).resolve())
