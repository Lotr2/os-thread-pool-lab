# Presentation evidence — run-20261201-174009

Status: **950/950 valid retained runs**, **190 configurations × 5 independent matched-seed repetitions**, **11,520,790 completed requests**, zero detected integrity errors or rejected requests. Retained execution: 2026-12-01T15:41:48.190398+00:00 through 2026-12-01T16:43:34.007137+00:00 (61.8 minutes including process/export gaps). Separate: 190 short warm-ups, 6 pilots, 6 staged selective-wakeup demos, 16 ordered focused traces, 16 additional focused traces, 3 sampled burst traces, and 3 controlled mixed fairness traces. None are pooled into retained timing summaries.

## Files to use

- `Presentation_Findings.md`: ranked ten-chart narrative with measured values and caveats.
- `figures/`: 27 figures, each SVG plus **1800 px wide PNG**; all G01–G17 IDs are represented, with companion figures.
- `Graph_Catalog.md` / `graph-catalog.json`: figure → chart table → retained cases / focused raw sources → plotting code.
- `summary.csv`: per-configuration median, IQR and run-level bootstrap intervals. `runs.csv`: per-run metrics. `matched-deltas.csv`: seed-matched absolute differences.
- `raw/`: original traces, timestamps, final summaries, commands, stdout/stderr and condition counters. The raw folder is not duplicated inside the compact zip.
- `manifest.json`: retained and supplementary run provenance. The append-only original journal `manifest.jsonl` is retained too.
- `notification-diagnostics.csv`: useful/unnecessary/terminal returns, no-waiter signals, queues ever used, peak waiter nodes and sizeof metadata.
- `verification.json`: provenance, notification accounting, median and representative request-file checks passed. Native correctness gates also ran before the pilot; see `correctness.log`.
- `Presentation_Graphs.zip`: compact presentation assets, methods and chart data; build artifacts and large raw logs excluded.

## Reproduce from workspace root

```powershell
.\build.ps1
python tools/test.py
# Creates a fresh unique run-set directory; do not overwrite this retained set.
python tools/presentation_collect.py --phase pilot
# Replace NEW_RUN_SET below with the printed fresh path.
python tools/presentation_collect.py --root NEW_RUN_SET --phase plan
python tools/presentation_collect.py --root NEW_RUN_SET --phase full
python tools/presentation_supplement.py NEW_RUN_SET

# Regenerate this completed set from its existing saved data:
python tools/presentation_analyze.py results/presentation/run-20261201-174009
python tools/presentation_verify.py results/presentation/run-20261201-174009
python tools/presentation_plot.py results/presentation/run-20261201-174009
python tools/presentation_report.py results/presentation/run-20261201-174009
```

Plotting uses deterministic SVG generation and `rsvg-convert` (librsvg) for PNG. No Python packages are required. Re-running analysis reads all request records and may take several minutes. Plotting and report generation take seconds. `--phase full` skips completed per-run `record.json` checkpoints and refuses a changed native source/binary fingerprint; use a new set after native changes. Do not run two collectors against one set. Resume uses stored cases, seed blocks and trace hashes. Failed native runs keep their records/logs and are excluded; missing/failed rows go to `failed-skipped.csv`.

## Machine and fixed controls

CPU: Intel(R) Core(TM) i7-6820HQ CPU @ 2.70GHz; **4 physical / 8 logical cores**. OS: Windows-10-10.0.19045-SP0. Compiler: g++ (Rev8, Built by MSYS2 project) 15.2.0. Flags: -std=c++20 -O2 -pthread. Power: Power Scheme GUID: 381b4222-f694-41f0-9685-ff5bb260df2e  (Balanced). Affinity inherited and unchanged. Repository commit unavailable (no Git repository); exact native source/binary SHA-256 recorded in `machine.json`. RAM capacity, P/E core topology, storage type and filesystem identity were unavailable/not characterized. No effect is attributed to core type.

Retained records: 4096 bytes, independent buffered handles, write flush/close without fsync, no truncation during execution, no atomic replacement or shared offsets, common warm-cache policy, file reset before every native invocation, zero synthetic delay, headless mode with observer/event logging disabled. Default polling 10 ms; sweep 1/5/10/50 ms. One native benchmark subprocess at a time. Worker cap 64, per-request unfinished-thread cap 512, per-run watchdog 45 s. No retained cap/rejection occurred.

Reference capacity: median **15,258.9 requests/s** from three saturated finite D3/N3/W8 balanced uniform pilot runs with 4096-byte records. This is a finite-batch reference, not a stationary device capacity measurement. Common rates: **3,810, 11,440, 16,780/s**. A separate 64 KiB pilot was collected but not retained as a full second file-size sweep. The pilot varied substantially; rates remained fixed across implementations rather than being retuned to each mode.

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
