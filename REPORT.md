# Executed experiment report

**Historical exploratory report.** The later presentation study fixes a CPU measurement boundary that included validation/export work in these earlier CPU totals. Use [the completed presentation findings](results/presentation/run-20261201-174009/Presentation_Findings.md) for presentation comparisons and current G01–G17 evidence. Original outputs remain preserved here for provenance.

Collected in this workspace on 1 December 2026. These are real native-thread/file measurements. Synthetic delay was used for concurrency demonstrations and correctness tests only; both recorded benchmark suites use **zero synthetic delay**.

## What ran

- Optimized C++20 build with MSYS2 MinGW g++ 15.2.0, Windows 10 build 19045, eight logical processors. Physical core enumeration was denied and is recorded as unavailable. The compiler/runtime and OS cache affect the measurements.
- Native monitor unit tests: signal-and-wait ordering, signal with no waiter, FIFO snapshot broadcast, re-waiting after a wrong-predicate wake, and complete shutdown of waiters.
- 24 finite workload cases: six strategy/configuration combinations × mixed traffic, all readers, all writers, and empty-queue shutdown. Checks included every accepted ID completing exactly once, record consistency, writer exclusion, overlapping compatible readers, independent-file writers, and final write versions. Every case passed.
- Three live stop tests during hot-file contention, one per granularity: all 32 accepted writes drained. One additional deliberate dispatch-blocking trace and one malformed-trace rejection test passed. In the final verification run, the free-file request in the dispatch test spent **38.6 ms** in the task queue while four workers were occupied by File A requests. Its file was initially free. This demonstrates the dispatch effect without changing FIFO scheduling. See `runtime/tests/head-of-line/requests.csv` after running the tests.
- Chrome dashboard checks through the DevTools protocol: connection to the real engine, rendered workers, manual burst, stop/drain, reset, explanation dialog and Escape, reduced-motion preference, widths 1440/900/390/320 CSS px, and a 720 px viewport at device scale 2 as a 200% equivalent layout check. No page overflow or JavaScript exceptions were observed. Screenshots are in `runtime/dashboard-*.png`. This was not a screen-reader audit or full browser-zoom test.
- JavaScript syntax checks and Python compilation passed. Race sanitizers and a Linux build were not run.

The snapshot broadcaster retains the textbook `x_sem` signal/urgent wait and adds per-waiter FIFO gate semaphores. This deliberate extension is the same across the three configurations. Its extra memory/objects must be included when discussing synchronization cost; this is not a claim that a plain OS semaphore has FIFO wake ordering.

## Smoke comparison

Command: `python tools/benchmark.py --preset smoke --out results/smoke`

Each case used a common seeded trace: 240 requests, 50% reads, three files, uniform targets, 300 requests/s, 4096-byte buffered records, eight pooled workers (native per-request threads in the baseline), and a 10 ms polling interval. One excluded warm-up per case preceded three measured repeats. Runs were shuffled deterministically. Initial files reset on every process invocation. No UI/observer/event logging was enabled. All 18 measured runs accepted and completed every request without detected errors or rejections. Six excluded warm-ups also completed successfully.

Median across the three runs:

| Strategy | Throughput (req/s) | Per-run P95 latency (ms) | Process CPU (core equivalents) |
| --- | ---: | ---: | ---: |
| Thread per request | 298.00 | 0.98 | 0.019 |
| Busy waiting pool | 296.64 | 0.67 | 5.934 |
| Polling pool, 10 ms | 289.33 | 47.40 | 0.019 |
| CV, global | 298.21 | 0.96 | 0.019 |
| CV, per file | 297.29 | 0.81 | 0.019 |
| CV, per file + operation | 296.38 | 0.94 | 0.251 |

Throughput is largely constrained by the 300 requests/s offered load. Busy waiting consumed substantially more CPU in this sample without improving completion throughput. Polling's P95 exceeded its requested 10 ms sleep; OS sleep/scheduling and queued admissions are included in end-to-end latency. The experiment does not isolate their individual contributions.

The busy-wait P95 ranged from about 0.51 to 27.97 ms across repeats; this is why the figures retain IQR. Windows process CPU time also has coarse resolution for these short runs: some CPU totals were zero, and one per-operation run had substantially more CPU time. These small timings do not support precise CPU ratios between the non-spinning strategies. They do support investigating busy waiting's cost in longer runs.

Data: `results/smoke/configuration.json`, `runs.csv`, `chart-data.csv`, and each `case-*/run-*/requests.csv`. Four standalone SVG figures show median/IQR with units. P95 entries above are the median of per-run P95 values, not a pooled percentile.

## Condition granularity investigation

Command: `python tools/benchmark.py --preset granularity --repeats 2 --out results/granularity`

Thirty cases covered N=1/3/8/16/32, uniform/hot-file targets, and global/per-file/per-operation conditions. Each case used 32 workers, 1000 requests, 50% reads, 2000 offered requests/s, 4096-byte records, and no synthetic delay. One excluded warm-up plus two measured repeats per case produced 60 measured runs and 30 warm-ups. Every run completed without detected errors or rejections. Traces match within each file-count/target comparison. Two repeats are a small exploratory sample; the IQR for two observations is descriptive, not a confidence interval.

Selected median results:

| Files / target | Condition layout | Throughput (req/s) | P95 (ms) | Unnecessary wakes |
| --- | --- | ---: | ---: | ---: |
| 3 / uniform | Global | 1992.44 | 0.40 | 24.0 |
| 3 / uniform | Per file | 1993.73 | 0.33 | 6.5 |
| 3 / uniform | Per file + operation | 1994.88 | 0.32 | 0 |
| 3 / hot | Global | 1802.54 | 64.67 | 10766.5 |
| 3 / hot | Per file | 1328.42 | 249.68 | 19949.5 |
| 3 / hot | Per file + operation | 1994.28 | 0.31 | 0 |
| 32 / uniform | Global | 1994.92 | 0.32 | 0 |
| 32 / uniform | Per file | 1993.80 | 0.36 | 0.5 |
| 32 / uniform | Per file + operation | 1993.22 | 0.44 | 0 |

The operation-specific predicate queues had zero unnecessary condition returns in this sweep. Shared queues sometimes incurred many wrong-predicate returns under hot-file contention, but other hot-file repeats stayed near the offered load with far fewer unnecessary wakes. This variability is visible in the raw runs and IQR. Global and per-file conditions are effectively the same admission/wake design when there is only one active file, so timing differences between those cases are evidence of run sensitivity, not a distinct theoretical advantage of either layout.

At N=32 with distributed traffic, the finer structures provided little throughput benefit in this sample, even though their logical structure count increased from 2 conditions / 4 base semaphores (global) to 65 / 67 (per operation). All variants also reached 32 private waiter-gate semaphores. The measured condition object was 120 bytes and waiter object 16 bytes on this build; allocator storage and runtime synchronization are additional. Peak RSS varied at roughly a few megabytes, so it does not isolate the few-kilobyte cost of condition objects. Report logical object cost and process memory separately.

Standalone interaction figures: `results/granularity/interaction-throughput_rps.svg`, `interaction-latency_p95_ms.svg`, and `interaction-unnecessary_wakes.svg`. The same data and median/IQR are saved in `chart-data.csv`; per-run/request records are retained.

## Limits and next measurements

No worker-count sweep, sustained long-duration performance test, full traffic preset, or polling-interval sweep has been run yet. The corresponding commands are ready in README. The supplied presets include heavy offered-load scenarios, but the completed subsecond real-I/O runs are an exploratory validation of the harness, not a sustained throughput capacity study. No evidence yet establishes the worker-count × read/write interaction.

Buffered warm-cache I/O is common across comparisons. The filesystem/cache was not flushed, storage hardware was not characterized, the host was not performance-isolated, and no claim is made about pure disk performance. Synthetic sleeps may last longer than requested. Windows OS context switches are unavailable and recorded as null. Internal semaphore queues are instrumented logical queues only. Live sampling serializes state while holding the monitor, which can perturb live execution; headless runs remove that observer. There was no screen-reader, contrast-tool, full keyboard-path, race-sanitizer, cross-browser, or physical-projector validation. These remain explicit gaps rather than passed checks.
