"""Native concurrency and bridge integration tests, each with a watchdog."""
import csv
import json
import pathlib
import subprocess
import sys
from common import ROOT, EXE, make_trace, run


def main():
    subprocess.run([str(EXE), '--test-monitor'], check=True, timeout=10)
    cases = [('cv', g) for g in ['global', 'file', 'operation']]
    cases += [(m, 'operation') for m in ['busy', 'poll', 'thread']]
    tests = 0
    for mode, granularity in cases:
        for name, files, read, target, requests in [('mixed', 3, 50, 'uniform', 120), ('readers', 1, 100, 'hot', 40), ('writers', 3, 0, 'uniform', 80), ('idle', 3, 50, 'uniform', 0)]:
            out = ROOT / 'runtime' / 'tests' / f'{mode}-{granularity}-{name}'
            trace = out / 'trace.csv'
            make_trace(trace, requests=requests, files=files, read=read, rate=10000, pattern='burst', target=target)
            summary = run({'mode':mode, 'granularity':granularity, 'files':files, 'workers':8, 'service':3}, trace, out)
            assert summary['completed'] == requests
            if name == 'readers':
                assert summary['max_active_operations'] > 1, 'Compatible readers did not overlap'
            if name == 'writers':
                assert 1 < summary['max_active_operations'] <= files, 'Independent writers did not overlap or exceeded file count'
            rows = list(csv.DictReader((out / 'requests.csv').open()))
            assert len({r['id'] for r in rows}) == requests
            assert sum(int(r['write']) for r in rows) == round(requests * (100-read)/100)
            tests += 1
        print(f'PASS {mode}/{granularity}: mixed contention, concurrent readers, independent writers, idle shutdown', flush=True)
    # Explicit live stop with file waiters and queued work: accepted work must drain.
    for granularity in ['global','file','operation']:
        out = ROOT / 'runtime' / 'tests' / f'live-{granularity}'
        args=[str(EXE),'--live','--requests','0','--granularity',granularity,'--service','5','--out',str(out)]
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        first=json.loads(proc.stdout.readline())
        assert first['metrics']['errors']==0
        proc.stdin.write('add 0 1 32\n');proc.stdin.flush()
        # Wait for the native producer to accept the burst, then stop during contention.
        for _ in range(100):
            snap=json.loads(proc.stdout.readline())
            if snap['metrics']['accepted']==32:
                break
        else:
            raise AssertionError('Manual requests were not accepted')
        proc.stdin.write('stop\n');proc.stdin.flush()
        text, error=proc.communicate(timeout=15)
        assert proc.returncode==0, error
        final=json.loads(text.strip().splitlines()[-1])['final']
        assert final['completed']==final['accepted']==32
        tests+=1
    # Deliberately preserve hot-file dispatch blocking. Four workers take four
    # File A writes, leaving a File B request queued although B is free.
    out=ROOT/'runtime/tests/head-of-line';out.mkdir(parents=True,exist_ok=True)
    trace=out/'trace.csv'
    trace.write_text('id,file,write,scheduled_ms\n1,0,1,0\n2,0,1,0\n3,0,1,0\n4,0,1,0\n5,1,1,0\n')
    run({'mode':'cv','granularity':'operation','workers':4,'files':2,'service':30},trace,out)
    rows=list(csv.DictReader((out/'requests.csv').open()))
    task=next(r for r in rows if r['id']=='5')
    assert float(task['queue_ms'])>15, 'Expected free-file request to wait behind occupied workers'
    print(f'PASS hot-file dispatch effect: free-file request queued {float(task["queue_ms"]):.1f} ms')
    # Malformed traces must fail before launching workers.
    bad=ROOT/'runtime/tests/bad.csv';bad.write_text('id,file,write,scheduled_ms\n1,99,0,0\n')
    result=subprocess.run([str(EXE),'--trace',str(bad)],capture_output=True,text=True,timeout=5)
    assert result.returncode==1 and 'Invalid trace' in result.stderr
    print(f'PASS {tests} experiment cases + malformed trace + native monitor unit tests')


if __name__ == '__main__':
    main()
