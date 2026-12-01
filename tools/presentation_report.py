"""Create the findings, methods, demo, and compact presentation package from saved data."""
import argparse
import csv
import datetime as dt
import json
import pathlib
import statistics
import zipfile
from collections import defaultdict

def read(path):
    with path.open(encoding='utf-8') as f:return list(csv.DictReader(f))
def number(value):return f'{float(value):,.3g}'
def markdown(blocks):
    result='';previous=''
    for block in blocks:
        result+=('' if not result else '\n' if block.startswith('|') and previous.startswith('|') else '\n\n')+block
        previous=block
    return result+'\n'

def report(root):
    summary=read(root/'summary.csv');runs=read(root/'runs.csv');catalog=json.loads((root/'graph-catalog.json').read_text());byid={c['id']:c for c in catalog}
    plan=json.loads((root/'plan.json').read_text());machine=json.loads((root/'machine.json').read_text());pilot=json.loads((root/'pilot.json').read_text());low,mid,high=pilot['rates']
    def select(metric,experiment=None,**kwargs):
        return [r for r in summary if r['metric']==metric and r['minimal']=='False' and (experiment is None or experiment in r['experiments'].split(';')) and all(r.get(k)==str(v) for k,v in kwargs.items())]
    def row(metric,**kw):
        rows=select(metric,**kw)
        assert len(rows)==1,(metric,kw,len(rows))
        return rows[0]
    def value(metric,**kw):
        r=row(metric,**kw);return f'{number(r["median"])} (IQR {number(r["q1"])}–{number(r["q3"])})'
    def figure(id):
        c=byid[id];return f'[{id}: {c["title"]}]({c["png"]}) · [SVG]({c["svg"]}) · [chart data]({c["data"]})'
    total=sum(int(r['completed']) for r in runs);timed=[json.loads(p.read_text()) for p in (root/'raw').glob('case-*/record.json')]
    start=min(dt.datetime.fromisoformat(r['started']) for r in timed);end=max(dt.datetime.fromisoformat(r['finished']) for r in timed)
    grand=dict(files=3,workers=32,read=50,concentration=80,rate=mid,pattern='steady')
    counts=read(root/'chart-data/G12-counts.csv');focused=read(root/'chart-data/G17-free-file-delays.csv');tails=read(root/'chart-data/G16-tails-and-overtakes.csv')
    findings=[f'# Presentation findings — {root.name}',
        f'**950/950 valid retained runs, 190 planned cases (189 distinct settings), five independent matched-seed repetitions per case; {total:,} requests completed with no detected integrity failures or rejections.** The retained run sequence took {(end-start).total_seconds()/60:.1f} minutes, including process/export gaps. Warm-ups, pilots, sampled runs, and synthetic demonstrations are excluded from these 950 runs.',
        'The plots show median and IQR of per-run metrics. `summary.csv` also contains run-level bootstrap intervals; five repetitions give limited uncertainty resolution. No request is treated as an independent benchmark repetition.',
        '## Ranked presentation subset',
        '### 1. Selective wake-up is observable',figure('G12-stacked'),figure('G12-timeline'),
        '**Question:** Which waiters return when only File A becomes free?',
        '**Observed:** With two eligible readers, D1 had 2 useful + 2 unnecessary returns; D2/D3 each had 2 useful + 0 unnecessary. With one eligible writer, D1 had 1 + 3, D2 had 1 + 1, and D3 had 1 + 0.',
        '**Mechanism:** Shared queues wake waiters with different predicates; explicit reader/writer queues target the eligible class. **Limitation:** These are six staged real events, one per configuration/variant, not timing benchmarks. B/C writers were held with explicit gates, and every designated waiter was confirmed queued before A was released.',
        '### 2. Precision matters when many workers wait',figure('G13'),figure('G14'),
        f'**Conditions:** N3, W32, 50% reads, hot-mixture targets, {mid:,} planned requests/s, 13,728 real-file requests per run, five repetitions. The 80% forced-hot mixture produces approximately 86.7% File A traffic; actual trace fractions are retained.',
        '**Observed unnecessary returns / 1,000 completions:** '+ '; '.join(s+' '+value('unnecessary_per_1000',strategy=s,**grand) for s in ['D1','D2','D3'])+'.',
        '**Observed CPU seconds / 1,000 completions:** '+ '; '.join(s+' '+value('cpu_per_1000',strategy=s,**grand) for s in ['D1','D2','D3'])+'.',
        '**Mechanism:** Counts are consistent with expensive shared-queue notification/re-wait chains under heterogeneous contention. **Limitation:** This compares complete implementations with FIFO notification selection and common writer preference; it does not isolate each instruction or prove general superiority.',
        '### 3. More conditions are not always cheaper',figure('G15'),figure('G14'),
        f'**Conditions:** N8, W8, uniform targets, 50% reads, {mid:,}/s. **Observed CPU seconds / 1,000 requests:** D1 '+value('cpu_per_1000',strategy='D1',files=8,workers=8,read=50,concentration=0,rate=mid,pattern='steady')+'; D3 '+value('cpu_per_1000',strategy='D3',files=8,workers=8,read=50,concentration=0,rate=mid,pattern='steady')+'.',
        '**Mechanism:** Extra state and notification bookkeeping can cost more when selective wake-up has little useful work to save. **Limitation:** This is a conditional observed counterexample; CPU timing and cache/runtime effects are not independently isolated. Structural counts are derived and `sizeof` estimates are not measured heap consumption.',
        '### 4. Idle spinning has a measurable cost',figure('G03'),
        '**Conditions:** N3/W8, no requests, 20 seconds per run, five repetitions. **Observed B CPU core-equivalents:** '+value('cpu_core_equivalents',strategy='B',rate=1)+'. **B failed checks/s:** '+value('failed_checks_per_second',strategy='B',rate=1)+'. **D3 CPU core-equivalents:** '+value('cpu_core_equivalents',strategy='D3',rate=1)+'.',
        '**Mechanism:** Busy workers repeatedly check the empty queue; condition waiters block. **Limitation:** Zero reported CPU means below the resolution of the process counter for that window, not zero power or zero energy. A has no request threads while idle.',
        '### 5. Polling trades queue latency against checking',figure('G06'),
        f'**Conditions:** N3/W8, 50% reads, uniform, {mid:,}/s, intervals 1/5/10/50 ms, five repetitions each. Requested delay is not the same as observed polling-cycle duration.',
        '**Observed:** 1 ms polling P95 admission wait '+value('admission_p95_ms',strategy='C',rate=mid,files=3,workers=8,read=50,concentration=0,pattern='steady',poll=1,experiment='E1-poll')+' ms; 50 ms polling P95 admission '+value('admission_p95_ms',strategy='C',rate=mid,files=3,workers=8,read=50,concentration=0,pattern='steady',poll=50,experiment='E1-poll')+' ms, but its end-to-end P95 was '+value('latency_p95_ms',strategy='C',rate=mid,files=3,workers=8,read=50,concentration=0,pattern='steady',poll=50,experiment='E1-poll')+' ms.',
        '**Mechanism:** Longer sleeps can move delay into the task queue and reduce simultaneous file contention. **Limitation:** The near-zero admission value alone is misleading; use total latency and actual elapsed polling cycles. No sub-millisecond timer behavior was measured.',
        '### 6. Extra workers help up to a point',figure('G07'),figure('G08'),
        f'**Conditions:** N3, uniform targets, {high:,}/s, W=1/2/4/8/16/32/64, B/C/D3, five repetitions each. **D3 at 90% reads:** W1 throughput '+value('throughput_rps',strategy='D3',workers=1,read=90,experiment='E2')+' req/s; W8 '+value('throughput_rps',strategy='D3',workers=8,read=90,experiment='E2')+'; W64 '+value('throughput_rps',strategy='D3',workers=64,read=90,experiment='E2')+'.',
        '**Mechanism:** More workers can expose compatible access, then add synchronization/scheduling work. **Counterexample:** The write-heavy workload also improved from W1 to W8; “more workers hurt writes” is not a universal rule. **Limitation:** The common offered rate caps achieved throughput; this is not a machine-independent optimal pool size.',
        '### 7. Reuse removes creation, not every source of delay',figure('G01'),figure('G02'),
        f'**Conditions:** N3/W8, balanced uniform steady traffic, {low:,}/s. **Created experiment threads:** A '+value('created_threads',strategy='A',files=3,workers=8,read=50,concentration=0,pattern='steady',rate=low,experiment='E0/E1')+'; D3 '+value('created_threads',strategy='D3',files=3,workers=8,read=50,concentration=0,pattern='steady',rate=low,experiment='E0/E1')+'.',
        '**Mechanism:** D3 reuses eight workers while A creates a thread for every request. **Limitation:** This does not automatically make the pool lower-latency; A startup and D3 queue delay are different timeline components. Both strategies can wait for file access and both still schedule native threads.',
        '### 8. A correct pool can leave free files idle',figure('G17-timeline'),figure('G17'),
        '**Conditions:** W2 and W4; paired 16-request clustered/interleaved all-write traces; identical target counts and all-at-once scheduled arrivals; synthetic 10 ms delay. **Observed, W4:** File B first reservation was '+number(next(r['first_reservation_ms'] for r in focused if r['workers']=='4' and r['variant']=='clustered' and r['file']=='1'))+' ms after experiment start for clustered dispatch versus '+number(next(r['first_reservation_ms'] for r in focused if r['workers']=='4' and r['variant']=='interleaved' and r['file']=='1'))+' ms for interleaving.',
        '**Mechanism:** Every worker can retain a hot-file request while useful work for B/C is still queued. **Limitation:** One focused trace per panel; actual submissions include producer lateness; this is neither a throughput sweep nor a deadlock.',
        '### 9. FIFO is a property of the explicit queue',figure('G16'),
        '**Conditions:** W16, same-file writes followed by late readers, synthetic 100 ms. **Observed:** All six designated D3 writers queued before the first writer released; reservation order matched their actual condition-enqueue order exactly. Late readers were delayed behind pending writers in B/C/D3. Exact tails and overtakes are in `chart-data/G16-tails-and-overtakes.csv`.',
        '**Mechanism:** A private gate selects the first condition waiter; competitive B/C reservations race. **Limitation:** This is a combined notification/policy comparison, not an isolated causal effect of blocking. FIFO notification is not universal request-arrival FIFO, and finite completion does not prove starvation freedom.',
        '### 10. Planned rate is not actual delivery',figure('G05-arrivals'),figure('G04'),
        '**Question:** Did monitor contention delay the producer? **Observed:** `runs.csv` records actual offered rate, producer-lateness P95, full-window throughput, completion-minus-scheduled P95, and drain duration for every retained run. G04 separately aligns actual CPU deltas, sampled queue depth, and cumulative arrivals/completions for the same burst trace.',
        '**Mechanism:** The producer follows absolute deadlines but must obtain the monitor to submit work. **Limitation:** G04 contains 24/25/24 sampled observations at approximately 100 ms and includes observer overhead; it is explanatory, not a headless performance comparison.',
        '## Additional results and scope',
        '| Evidence | Location | Interpretation |','| --- | --- | --- |',
        '| Time-weighted occupancy / write-only bound | G09 | Admission intervals include checking and monitor acquisition; residual includes task wait/startup. The N=3 writer bound is not a reader bound. |',
        '| File concentration and per-file occupied time | G10, G11 | 80% means forced-hot mixture weight; graph inputs preserve actual file fractions. Reader occupation is a union, not double-counted overlapping intervals. |',
        '| Matched steady versus burst traffic | G05-traffic | Same request count, operation sequence and mean planned rate for each seed. |',
        '| Sparse thread management | G02-sparse | Twenty requests at 5/s, five independent traces; CPU totals may be resolution-limited. |',
        '| Predicate-counter sensitivity | G00-instrumentation | The retained subset is near offered-load saturation. Similar throughput cannot establish that all instrumentation overhead is negligible. |',
        '| Complete run-level uncertainty | summary.csv, matched-deltas.csv | Median/IQR plus 2,000-resample run-level bootstrap intervals; matched deltas are absolute other-minus-D3 values, never ratios against near-zero counters. |',
        '## Best observed worker settings (descriptive)',
        '| Strategy | Reads | W at highest observed median throughput | Throughput req/s (IQR) |','| --- | ---: | ---: | --- |']
    for strategy in ['B','C','D3']:
        for mix in [90,50,10]:
            selected=select('throughput_rps',strategy=strategy,read=mix,experiment='E2');best=max(selected,key=lambda r:float(r['median']))
            findings.append(f'| {strategy} | {mix}% | {best["workers"]} | {number(best["median"])} ({number(best["q1"])}–{number(best["q3"])}) |')
    findings += ['Several configurations are offered-load limited and IQRs overlap. This table names the highest sampled median, not a statistically established unique optimum.',
        '## Unavailable or incomplete evidence',
        'No reliable Windows process/thread context-switch counts, energy measurements, measured heap allocation/stack commit, or baseline-to-steady RSS deltas were available. RSS is a process high-water mark. No affinity or power changes were made; storage hardware and filesystem type were not independently characterized. There was no cache eviction/fsync, race-sanitizer run, universal FIFO policy crossed across every waiting mechanism, or second file-size retained sweep. Pure read/write diagnostics use W8 rather than every W. Five repeats support descriptive uncertainty, not a claim of universal ordering. Longer stationary capacity trials and timer-resolution/affinity studies remain optional follow-ups.',
        'The initial `run-20261201-173813` was interrupted during warm-up after detecting CPU-export contamination. It is preserved separately and excluded entirely. The corrected retained binary freezes CPU capture at drain completion before validation/CSV export. No failed/missing retained runs remain.']
    (root/'Presentation_Findings.md').write_text(markdown(findings),encoding='utf-8')
    methods(root,plan,machine,pilot,total,start,end,catalog)
    demo(root,catalog)
    # Compact slide asset pack excludes native test files, per-request duplicates,
    # build products, and stdout JSON snapshots. Original raw runs stay alongside it.
    destination=root/'Presentation_Graphs.zip'
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as z:
        for directory in ['figures','chart-data']:
            for p in sorted((root/directory).glob('*')):z.write(p,p.relative_to(root))
        for name in ['README.md','Presentation_Findings.md','Demo_Sequence.md','Data_Dictionary.md','Graph_Catalog.md','graph-catalog.json','summary.csv','matched-deltas.csv','notification-diagnostics.csv','machine.json','plan.json','pilot.json','verification.json','failed-skipped.csv','analysis-status.json']:
            z.write(root/name,name)
    print(f'Wrote findings, methods, demo, catalog, and {destination.name}; {len(catalog)} SVG/PNG figure pairs.')

def methods(root,plan,machine,pilot,total,start,end,catalog):
    relative=str(root.relative_to(root.parents[2])).replace('\\','/')
    text=f'''# Presentation evidence — {root.name}

Status: **950/950 valid retained runs**, **190 configurations × 5 independent matched-seed repetitions**, **{total:,} completed requests**, zero detected integrity errors or rejected requests. Retained execution: {start.isoformat()} through {end.isoformat()} ({(end-start).total_seconds()/60:.1f} minutes including process/export gaps). Separate: 190 short warm-ups, 6 pilots, 6 staged selective-wakeup demos, 16 ordered focused traces, 16 additional focused traces, 3 sampled burst traces, and 3 controlled mixed fairness traces. None are pooled into retained timing summaries.

## Files to use

- `Presentation_Findings.md`: ranked ten-chart narrative with measured values and caveats.
- `figures/`: {len(catalog)} figures, each SVG plus **1800 px wide PNG**; all G01–G17 IDs are represented, with companion figures.
- `Graph_Catalog.md` / `graph-catalog.json`: figure → chart table → retained cases / focused raw sources → plotting code.
- `summary.csv`: per-configuration median, IQR and run-level bootstrap intervals. `runs.csv`: per-run metrics. `matched-deltas.csv`: seed-matched absolute differences.
- `raw/`: original traces, timestamps, final summaries, commands, stdout/stderr and condition counters. The raw folder is not duplicated inside the compact zip.
- `manifest.json`: retained and supplementary run provenance. The append-only original journal `manifest.jsonl` is retained too.
- `notification-diagnostics.csv`: useful/unnecessary/terminal returns, no-waiter signals, queues ever used, peak waiter nodes and sizeof metadata.
- `verification.json`: provenance, notification accounting, median and representative request-file checks passed. Native correctness gates also ran before the pilot; see `correctness.log`.
- `Presentation_Graphs.zip`: compact presentation assets, methods and chart data; build artifacts and large raw logs excluded.

## Reproduce from workspace root

```powershell
.\\build.ps1
python tools/test.py
# Creates a fresh unique run-set directory; do not overwrite this retained set.
python tools/presentation_collect.py --phase pilot
# Replace NEW_RUN_SET below with the printed fresh path.
python tools/presentation_collect.py --root NEW_RUN_SET --phase plan
python tools/presentation_collect.py --root NEW_RUN_SET --phase full
python tools/presentation_supplement.py NEW_RUN_SET

# Regenerate this completed set from its existing saved data:
python tools/presentation_analyze.py {relative}
python tools/presentation_verify.py {relative}
python tools/presentation_plot.py {relative}
python tools/presentation_report.py {relative}
```

Plotting uses deterministic SVG generation and `rsvg-convert` (librsvg) for PNG. No Python packages are required. Re-running analysis reads all request records and may take several minutes. Plotting and report generation take seconds. `--phase full` skips completed per-run `record.json` checkpoints and refuses a changed native source/binary fingerprint; use a new set after native changes. Do not run two collectors against one set. Resume uses stored cases, seed blocks and trace hashes. Failed native runs keep their records/logs and are excluded; missing/failed rows go to `failed-skipped.csv`.

## Machine and fixed controls

CPU: {machine.get('cpu_model',machine['cpu'])}; **{machine['physical_cores']} physical / {machine['logical_cores']} logical cores**. OS: {machine['platform']}. Compiler: {machine['compiler']}. Flags: {machine['build_flags']}. Power: {machine['power_configuration']}. Affinity inherited and unchanged. Repository commit unavailable (no Git repository); exact native source/binary SHA-256 recorded in `machine.json`. RAM capacity, P/E core topology, storage type and filesystem identity were unavailable/not characterized. No effect is attributed to core type.

Retained records: 4096 bytes, independent buffered handles, write flush/close without fsync, no truncation during execution, no atomic replacement or shared offsets, common warm-cache policy, file reset before every native invocation, zero synthetic delay, headless mode with observer/event logging disabled. Default polling 10 ms; sweep 1/5/10/50 ms. One native benchmark subprocess at a time. Worker cap 64, per-request unfinished-thread cap 512, per-run watchdog 45 s. No retained cap/rejection occurred.

Reference capacity: median **{pilot['reference_capacity_rps']:,.1f} requests/s** from three saturated finite D3/N3/W8 balanced uniform pilot runs with 4096-byte records. This is a finite-batch reference, not a stationary device capacity measurement. Common rates: **{', '.join(format(v,',') for v in pilot['rates'])}/s**. A separate 64 KiB pilot was collected but not retained as a full second file-size sweep. The pilot varied substantially; rates remained fixed across implementations rather than being retuned to each mode.

Five independent seeds (1000–1004) form matched trace blocks across compatible configurations. Exact read/write counts, request IDs and scheduled deadlines are pre-generated. Target RNG is separate from operation RNG, so changes of target distribution preserve arrivals and operation sequence. The 80% hotspot setting means 80% forced to file 0 plus a uniform remainder; **it is not an exact 80% total concentration**. Actual file-0 fractions are in `runs.csv`. Steady/burst pairs have the same request count and mean scheduled offered rate; bursts group twelve deadlines.

The 190 planned cases include two semantically identical C/10ms control cases: one in the main strategy comparison and one in the explicit polling sweep (case14 and case34). Each has five separately executed repetitions. G06 uses only the explicit sweep cases, so they are never plotted as different intervals or silently pooled. Thus there are 189 distinct settings across 190 retained case IDs.

Across the hotspot file-count curve, the forced-hot mixture weight stays fixed but actual File A probability changes from 100% at N1 toward 80% as N grows. Within each N the D1/D2/D3 traces are identical. Across-N trends therefore combine file count with this distribution change and cannot be attributed solely to allocated condition count.

The producer follows absolute monotonic deadlines but can be late while acquiring the monitor. `actual_offered_rps`, lateness and completion-minus-scheduled latency reveal that delay. No overdue work is dropped. Every accepted task drains. Full-window elapsed includes worker startup and final joins, excludes initial file reset, and ends before validation/export. CPU capture uses the same drain boundary. Startup is separately recorded. The arrival-window completion rate is also reported; it is not a claim of stationarity.

## Implementation and inventory

A: native thread per request, blocking D3 admission, no task queue. B: reusable workers busy-check predicates, no explicit sleep/yield; the state semaphore may block. C: same checks with timed sleep after failed predicates. D1/D2/D3: one Hoare semaphore monitor and global/per-file/per-file-operation conditions. All use writer preference and the same file-access rules. A queued writer blocks later readers; unending writer traffic can starve readers. FIFO condition recipient selection and competitive B/C reservation make E5 a combined policy/mechanism comparison; universal admission FIFO is not claimed.

`mutex=1`, `next=0`, `next_count` and each condition's `x_sem=0`/waiting count preserve signal-and-wait handoff. Private waiter gate semaphores select FIFO recipients without assuming FIFO OS semaphores. Snapshot broadcast wakes each original waiter once, allowing ineligible recipients to requeue. D1 base counts: 2 conditions / 4 semaphores; D2: N+1 / N+3; D3: 2N+1 / 2N+3. Counts are derived, not memory measurements. The measured C++ Condition object is 184 bytes and Waiter is 16 bytes on this binary; deque allocations are additional. Peak private gates are separately measured.

The executable also allocates two semaphores for the command-bridge monitor and one dormant staging continuation semaphore, outside the experimental textbook counts, including in headless mode. The three staged holder gates are allocated only for deterministic demos. C++ runtime, streams and Python bridge may allocate additional internal synchronization. Busy/poll modes allocate unused condition objects as recorded by `allocated_base_semaphores`; actual allocation and participating logical structures are not equated. RSS is a native process high-water mark and includes stacks, buffers, result history and runtime. It does not isolate synchronization heap cost. G15's sizeof estimate excludes deque heap/base monitor/auxiliary structures.

## Interpretation limits

All retained configurations have five valid repetitions; no failed or missing point is hidden. Uncertainty comes from repetitions, not correlated requests. The bootstrap resamples five run-level values 2000 times with fixed seed42; it is descriptive and coarse at n=5. Figures use median/IQR. Per-run request percentiles use floor(q×(n−1)); percentiles are summarized across runs, never averaged as if requests were independent. Ratios against zero CPU/wake values are avoided. `matched-deltas.csv` reports absolute other-minus-D3 differences.

The host was not performance-isolated, clocks/cache/storage were not controlled beyond the stated common policy, CPU accounting is coarse for small totals, and OS context switches/energy/heap allocations are unavailable. No sanitizer or affinity trial was performed. Main real-I/O runs are finite roughly 0.7–1.2-second offered-arrival windows, sometimes with much longer contention drain; idle windows are 20 seconds and sparse windows approximately 3.8 seconds. They characterize these finite workloads, not indefinite steady-state capacity. Sampled G04 adds a 100 ms observer, so its timings are separate. Synthetic G12/G16/G17 gates/delays expose ordering and are never mixed into main throughput plots. A finite trace does not prove starvation freedom.

State-semaphore acquire attempts, separate task/file predicate-check counts, exact simultaneous nonempty-condition count, per-thread stack commitment and stationary baseline/steady RSS were not instrumented. Per-condition wait/return/notification counts, conditions ever used, and peak total waiter nodes are available and explicitly distinguished from those missing metrics.

The graph catalog records the complete generated subset and companions. G07 covers all W=1/2/4/8/16/32/64 and 90/50/10 mixes across B/C/D3; pure read/write diagnostics are W8 only. Missing optional work: sub-ms polling (integer-ms interface), OS context switches, universal FIFO admission crossed against all waiting modes, energy, measured heap/stack commitment, long stationary trials and retained second-file-size curves.
'''
    (root/'README.md').write_text(text,encoding='utf-8')
    dictionary='''# Data dictionary

`raw/case-NNN-rep-R/record.json` is the authoritative checkpoint: configuration, seed, command, timestamps, trace hash, validity and native metrics. Run set IDs are unique. `manifest.json` consolidates those records and supplementary traces; `manifest.jsonl` is the original append-only journal.

| Field / file | Definition and unit |
| --- | --- |
| trace.csv | Unique integer id, zero-based file, write=0/1, absolute scheduled_ms from native experiment start. |
| requests.csv arrival_ms | Observed acceptance time; milliseconds from monotonic native start. |
| arrival_lateness_ms | Actual acceptance minus scheduled deadline, ms. |
| dequeued_ms | Pool task claim or A native thread start, ms. |
| admitted_ms | File access reservation, ms. |
| io_end_ms | I/O/payload/synthetic service routine returned, before monitor reacquisition, ms. |
| finished_ms | Completion path reacquired monitor, ms; reservation released immediately afterward. |
| queue_ms | Acceptance to pool claim. In A this raw column is startup delay and **not a pool queue**; derived queue_p95_ms is N/A and startup_p95_ms retains it. |
| admission_ms | Claim/thread start to file reservation; checking, blocking and scheduling included. |
| operation_ms | Reservation to recorded completion, including optional synthetic delay and monitor reacquisition; not pure device I/O time. |
| latency_ms | Actual acceptance to completion, ms. Nonoverlapping startup/queue + admission + operation components. |
| scheduled_p95_ms | Within-run P95 of completion minus scheduled arrival, ms; retains producer lateness. |
| throughput_rps | Successful completions / full workload elapsed seconds, including arrival gaps and drain. |
| sustained_rps | Completion count within first-to-last observed actual-arrival window / that window's seconds. Not a guarantee of stationary service capacity. N/A for empty or single-arrival windows. |
| actual_offered_rps | (N−1) / first-to-last observed arrival seconds. Planned rate remains separate. |
| cpu_seconds | Native process user+kernel delta through final drain, frozen before validation/export. |
| cpu_core_equivalents | CPU seconds / elapsed seconds; divide by 8 for this machine's logical-CPU fraction. Multiply by 100 for one-core percent. |
| cpu_per_1000 | CPU seconds ×1000 / successful completions; N/A for idle. |
| peak_rss_bytes | Windows native process peak working set through drain; includes initialization and worker/runtime memory. Python bridge excluded. |
| pool_startup_ms | Native start through creation of all pool thread objects; not a barrier proving every worker already scheduled. A reports 0. |
| created_threads / peak_live_threads | Experiment worker/request threads only; excludes producer/observer/runtime/bridge threads. |
| checks / failed_checks | Instrumented predicate checks; not lock acquisition attempts or OS context switches. Queue-success checks are not separately counted. |
| failed_checks_per_second | Failed checks divided by full elapsed seconds. Minimal-counter runs disable these increments. |
| poll_iterations / mean_poll_elapsed_ms | Failed-check polling cycles and observed mean sleep plus state-monitor reacquisition time; not an isolated timer calibration. |
| useful_wakes / unnecessary_wakes | Condition return followed by task claim/reservation versus another failed predicate/re-wait. |
| wait_returns − useful − unnecessary | Terminal shutdown returns; no progress is falsely attributed to them. |
| signals / broadcasts | Actual selected condition recipients / snapshot-broadcast calls, including empty broadcasts. Logical events only. |
| conditions.csv | Per-queue waits/returns/signals/empty_signals/broadcasts/useful/unnecessary/peak_waiters. task is separate. Global file_condition_0; per file index=file; per operation index=2×file+write. |
| file_queues_used | Number of file conditions with peak_waiters>0 at some point; **not simultaneous nonempty queue count**. |
| peak_waiter_nodes | Peak instrumented condition waiter nodes/private gate semaphores. |
| active_workers | Sum of per-request reservation durations / wall duration; time-weighted logical file operations. |
| admission_workers | Sum of file admission delays / wall duration; B/C checks/sleeps count as logical admission waiting even when CPU-active. |
| residual_workers | W − active − admission; includes task waiting, startup and other bookkeeping. Not a kernel thread-state measurement. |
| peak_backlog | Maximum task queue depth reconstructed from actual acceptance and claim events; A N/A. |
| per-file.csv reader_reserved_ms | Union of overlapping reader reservation intervals; does not double-count multiple readers. |
| writer_reserved_ms | Sum of exclusive writer reservation durations. |
| events.csv | Fully recorded focused enqueue/handoff/return/reserve/release events; not sampled. stage_A_before/after delimit the isolated A-release observation window. |
| sampled-*/samples.json | Approximately 100 ms live snapshots; CPU counters are cumulative, plotted utilization uses interval differences. Sampling and serialization perturb the run. |
| summary.csv | One row per config/metric: n, median, q1/q3 (rank quartiles), bootstrap median CI. |
| matched-deltas.csv | Absolute paired per-run differences, other strategy minus D3. Median and bootstrap interval; no percentage denominator ambiguity. |
| os_context_switches | null on this Windows system; no wake events relabeled as OS switches. |

Native CSV timestamps use the C++ stream's six significant digits; rounding can create equal timestamps or tiny apparent component discrepancies. Per-request IDs and aggregate arithmetic are audited without claiming nanosecond export precision. No P99 is reported in the presentation subset. Focused synthetic traces are single observations unless explicitly stated otherwise.
'''
    (root/'Data_Dictionary.md').write_text(dictionary,encoding='utf-8')
    lines=['# Graph catalog','All figures have an SVG and an 1800 px PNG. Source tables and raw run patterns below are relative to this run-set directory. Plot code: `tools/presentation_plot.py`; aggregates: `tools/presentation_analyze.py`.','| ID | Graph | Data | Evidence |','| --- | --- | --- | --- |']
    for c in catalog:lines.append(f'| {c["id"]} | [{c["title"]}]({c["png"]}) · [SVG]({c["svg"]}) | [{pathlib.Path(c["data"]).name}]({c["data"]}) | '+', '.join(c['raw_sources'])+' |')
    (root/'Graph_Catalog.md').write_text(markdown(lines),encoding='utf-8')

def demo(root,catalog):
    text='''# Short classroom demo

1. Build and run `python server.py` from the workspace. Open http://127.0.0.1:8765. Choose D3, N3/W8 and 0 scheduled requests. Start: the pool waits on task_available. The headless G03 measurements use independent 20-second windows; this live view is not their source.
2. Submit one read, then a burst. Point to claim, file reservation and versioned record updates. Use zero service delay first to establish real file I/O. For visibility, explicitly set synthetic delay to 100 ms; the dashboard labels it. This visualization run is separate from all retained real-only timing results.
3. To make file waiting visible, submit a write burst to File A, then readers for A. Waiting writers have priority over new readers. Submit independent work to B/C and observe whether spare workers can claim it.
4. For the exact selective-wakeup example, use the saved G12 timeline and event logs, or run the deterministic native command below into a fresh output directory. It starts actual writers on A/B/C, confirms every designated condition waiter is queued, releases only A, records what returns/reserves/re-waits, then releases the remaining staging gates. The gates are intentional staging, not a throughput measurement.

```powershell
.\\build\\pool_lab.exe --staged readers --granularity global --out runtime/presentation-demo-global-readers
.\\build\\pool_lab.exe --staged readers --granularity operation --out runtime/presentation-demo-operation-readers
.\\build\\pool_lab.exe --staged writer --granularity file --out runtime/presentation-demo-file-writer
.\\build\\pool_lab.exe --staged writer --granularity operation --out runtime/presentation-demo-operation-writer
```

The saved raw/demo-*/events.csv files include enqueue, handoff, return, reserve and re-wait events. `stage_A_before` / `stage_A_after` delimit the isolated A-release counts; raw requests confirm B/C holders span that interval. G12 counts are observed, not idealized expected values.

5. Show G12-stacked then G13/G14: selective notification saves work when many heterogeneous waiters are present, but not every workload rewards more structure. Use G15 to keep derived counts, sizeof estimates and process RSS separate.
6. Optionally show G17-timeline: paired clustered/interleaved traces have the same task/target counts and deadlines. At W2/W4 all pool workers can retain A requests while B/C work remains queued. Gray is pool queue time, gold is admission delay, and file-colored segments are reservations. The saved trace has synthetic 10 ms service delay; replay `raw/ordered-D3-4-clustered/trace.csv` with --service 10 into a fresh output directory. This is pool occupation, not a deadlock.
7. Stop & drain. Explain that G01–G03/G05–G11/G13–G15 use headless zero-synthetic-delay benchmark data; G04 uses a separate sampled observer; G12/G16/G17 are focused staged/synthetic evidence. FIFO condition selection is an explicit gate property, not an OS semaphore guarantee or starvation-freedom proof.
'''
    (root/'Demo_Sequence.md').write_text(text,encoding='utf-8')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');a=p.parse_args();report(pathlib.Path(a.root).resolve())
