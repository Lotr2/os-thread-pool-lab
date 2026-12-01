# Thread Pool Lab

Current classroom assets: [polished graphs and graph-by-graph guide](results/polished_graphs/README.md). The guide is available as [Word](results/polished_graphs/Graph_Guide.docx) and [HTML](results/polished_graphs/Graph_Guide.html), with clear recommendations about which results deserve presentation time.

The completed presentation study is in [results/presentation/run-20261201-174009](results/presentation/run-20261201-174009/README.md): **950 valid retained runs**, five repetitions per planned case, and G01–G17 plus companion graphs. Start with [Presentation_Findings.md](results/presentation/run-20261201-174009/Presentation_Findings.md) or [Presentation_Graphs.zip](results/presentation/run-20261201-174009/Presentation_Graphs.zip). This study uses the corrected CPU measurement boundary and preserves the earlier exploratory outputs separately.

A native C++20 operating-systems experiment connecting reusable threads and synchronization. The local dashboard observes the executing experiment; it does not simulate workers. No external services, databases, JavaScript packages, or Python packages are required.

## Run on this Windows machine

```powershell
.\build.ps1
python tools/test.py
python server.py
```

Open **http://127.0.0.1:8765**. Stop the bridge with Ctrl+C. The build uses the installed MSYS2 MinGW `g++` (tested with 15.2.0); keep its `bin` directory on PATH for runtime DLLs. Python 3.12 was tested. Build flags: C++20, `-O2`, native threading. The core also has a CMake build for other systems; Linux portability has not been run here. On Linux, the Python bridge currently needs its `EXE` path changed to `build/pool_lab`.

```powershell
# Run without the UI and save raw data.
.\build\pool_lab.exe --mode cv --granularity operation --files 3 --workers 8 --requests 400 --rate 100 --read 90 --out runtime/example

# Repeated, identical-trace comparisons; warm-up excluded from reported results.
python tools/benchmark.py --preset smoke --out results/smoke-new
python tools/benchmark.py --preset workers --out results/workers
python tools/benchmark.py --preset granularity --out results/granularity
python tools/benchmark.py --preset traffic --out results/traffic
python tools/benchmark.py --preset polling --out results/polling
python tools/benchmark.py --preset idle --out results/idle

# Separately labeled synthetic service-time experiment.
python tools/benchmark.py --preset granularity --service 5 --out results/synthetic-granularity
```

The instructor's `ch6 - Part III.pptx` was not present in the searched OS directory. Implementation follows the project brief and its supplied monitor pseudocode. No slides have been generated.

## Architecture and invariants

| File | Purpose |
| --- | --- |
| `src/monitor.hpp` | Hoare semaphore monitor and FIFO snapshot broadcasts |
| `src/main.cpp` | Native workers, admission, file operations, trace replay, metrics, CLI |
| `server.py` | Standard-library loopback HTTP bridge and native subprocess control |
| `web/` | Responsive monitoring interface; no third-party assets |
| `tools/test.py` | Monitor, workload, overlap, malformed trace, and live drain checks |
| `tools/benchmark.py` | Seeded traces, warm-up, randomized repeated comparisons |
| `tools/graphs.py` | Standalone SVG figures and CSV chart data |
| `results/smoke/` | Actual small measurements collected in this workspace |
| `REPORT.md` | Executed validation, observed results, and limits |

One binary semaphore named `mutex`, initially 1, protects the FIFO task queue and all file admission transitions. A worker dequeues the oldest request, checks file eligibility, and reserves access while owning the monitor. It releases ownership **before** opening or accessing any file. Different files can overlap. There is no global cap of N readers: all W workers can read the same file concurrently.

Each file has `readers`, `writers`, `waiting_writers`, and a committed version/write count. Writer preference is common to every implementation: readers require no active writer and no waiting writer; writers require no active readers/writer. This policy does not assume semaphore FIFO. It allows reader starvation under an unending writer stream. Finite test traces drain; this is not a proof of bounded waiting or fairness under infinite arrivals. Writers do not have a strict FIFO ordering either.

Each file is a fixed-size record, default 4096 bytes. A 32-byte header contains a magic value, version, last request ID, and 64-bit FNV-style checksum; a recognizable version-derived payload fills the remainder. Each operation opens its own independent handle. Writes overwrite at offset zero, flush, and close without truncating or replacing the file. Every read verifies magic, checksum, and expected version. The last record and version/write count are checked at drain. Files are truncated **only during initial reset**, before threads start. A failed I/O releases its reservation, increments the error count, and invalidates the run. Checksums detect accidental inconsistency, not malicious changes.

Task IDs are unique, rejected on duplication, and checked for duplication/loss at completion. Run directories are isolated under the specified output directory. Do not run two native instances with the same `--out` directory concurrently. The dashboard serializes runs and resets files on every new run.

## Four implementations

| Mode | Dispatch and waiting |
| --- | --- |
| `thread` | A new native thread per accepted request, no pool queue. Finished threads are reaped during later arrivals/producer idle intervals; the remaining threads join at final drain. Live unfinished-thread safety cap: 512. Any rejection invalidates comparisons. |
| `busy` | W reusable workers; failed queue/file checks release the monitor and repeat immediately, without explicit sleep or yield. `mutex.acquire()` itself may block: this is predicate busy waiting, not strict spinning at every lock. |
| `poll` | Same dispatch/admission as busy mode; after each failed check, releases the monitor then sleeps `--poll` ms (default 10). |
| `cv` | W reusable workers; empty queue waits on `task_available`, file admission waits on the configured file condition. No built-in condition variables or ready-made thread pool. |

Every pooled mode uses the same FIFO queue and reserves a request before file admission. A worker blocked on a hot file retains its request. Consequently all workers can be occupied by one hot file while free-file requests remain queued. The implementation deliberately preserves this effect; `tools/test.py` includes a constructed example. It does not scan ahead or redispatch to hide it.

`--service 0` is real-file-only measurement. A positive value adds a sleep **outside the monitor and inside the file reservation**, then still performs the real file operation. This is explicitly synthetic-delay-plus-real-I/O, never pure storage timing.

## Hoare monitor and broadcast discipline

```text
mutex = 1; next = 0; next_count = 0
each condition: x_sem = 0; x_count = 0

enter(): wait(mutex)
leave(): signal(next) if next_count > 0 else signal(mutex)

x.wait():
    create private gate = 0; append waiter to x.fifo
    x_count++
    leave()
    wait(private gate)         # extra FIFO recipient selection
    wait(x_sem)
    x_count--

x.signal():
    if x.fifo is nonempty:
        remove its first waiter
        next_count++
        signal(selected gate)
        signal(x_sem)
        wait(next)
        next_count--
```

The `mutex`, `next`, `x_sem`, and urgent-queue handoff are the textbook construction. **Extension:** each blocked waiter adds a private binary semaphore gate, so an arbitrary OS semaphore wake order cannot choose the wrong recipient. This selection extension is used in every blocking mode and all three granularity configurations. Ordinary semaphore primitives are unchanged. A snapshot broadcast records the initial FIFO size and signals exactly that many recipients. Wrong-predicate waiters append at the tail when re-waiting; they cannot steal another wake from the original snapshot. It never loops until `x_count == 0`.

A signal with no waiters does nothing and stores no notification. A successful signal transfers monitor ownership to the selected waiter and suspends the signaler on `next`. A waiter leaves by waking an urgent signaler before allowing an external entrant. This is logical ownership transfer, not immediate CPU scheduling. Mesa-style notifications instead allow the signaler to retain ownership; the notified thread must reacquire the monitor later. Predicates are still rechecked here for shared-condition broadcasts and graceful shutdown.

| Granularity | Condition queues including task queue | Textbook base semaphores |
| --- | --- | --- |
| `global` | 2 | 4 |
| `file` | N + 1 | N + 3 |
| `operation` | 2N + 1 | 2N + 3 |

With split operation queues, release signals one eligible writer or broadcasts to eligible readers. Shared file/global queues use snapshot wake-all when access changes, because waking an arbitrary ineligible operation alone could strand an eligible one. Task submission signals one task waiter. Shutdown broadcasts task waiters; file waiters drain through normal completion notifications. Stop cancels **future trace arrivals**, while accepted tasks finish. No accepted task is forcibly canceled mid-I/O. Workers exit only after the queue is empty and the producer has closed it.

The object counts above exclude private gates: peak gate count and `sizeof(Condition)` / `sizeof(Waiter)` are reported separately. An instance allocates the configured condition objects even in polling/busy mode; `allocated_base_semaphores` reports this actual number while `logical_conditions`/`base_semaphores` describe structures participating in that strategy. Two additional monitor semaphores protect the live manual-command bridge, outside the experimental monitor. The observer, producer, C++ runtime, HTTP server, OS, and streams may have other internal synchronization structures which are not enumerated as experimental logical conditions. RSS includes buffers, stacks, result history, queue allocations, and runtime overhead, not just these objects. Deque allocator overhead is not individually measured.

## Metrics and measurement boundaries

| Output | Definition / unit |
| --- | --- |
| Throughput | Completed requests / elapsed seconds, including scheduled idle intervals and final drain |
| Elapsed | Native experiment start through last join, excluding initial file reset and final validation |
| `scheduled_ms`, `arrival_ms` | Absolute trace deadline and observed acceptance time relative to native start |
| Arrival lateness | Observed acceptance minus scheduled arrival, ms; producer is open-loop, never completion-paced |
| `queue_ms` | Acceptance to dequeue, ms; thread-per-request measures creation/start dispatch delay here |
| `admission_ms` | Dequeue/start to file reservation, ms |
| `operation_ms` | Reservation to recorded completion, ms; includes I/O, optional synthetic delay, and monitor reacquisition |
| `latency_ms` | Acceptance to completion, ms; excludes arrival lateness, which is saved separately |
| P50/P95 | Sorted per-request latency at floor(q × (n−1)); repeated-run graph summaries show median and IQR |
| CPU seconds | Native process kernel + user time delta after file initialization |
| CPU core equivalents | CPU seconds / wall seconds, e.g. 2.0 means two occupied cores on average; divide by reported logical cores for machine-normalized utilization |
| Peak RSS bytes | Windows peak working set; process lifetime high-water mark, including initialization; separate Python bridge excluded |
| Created/peak threads | Experiment worker threads only; producer, observer, bridge and runtime threads excluded |
| Checks/failed checks | Instrumented queue-empty and file-admission predicate evaluations, not OS scheduling events |
| Condition waits/returns | Calls into a condition wait and returns from it; task shutdown returns are included |
| Useful wakes | A condition return followed by task acquisition or successful file admission |
| Unnecessary wakes | A condition return followed by a failed predicate and another wait |
| Remaining returns | Terminal shutdown returns; `returns − useful − unnecessary` at final drain |
| Signals/broadcasts | Signals that selected a waiter; snapshot broadcast calls, including zero-recipient broadcasts |
| OS context switches | Windows: unavailable (`null`). Linux resource API path exists but has not been exercised; no logical events are labeled OS switches |

The worker's `state semaphore` label instruments monitor-entry attempts; `task condition`, `file condition`, `poll sleep`, and `busy check` are logical states. Kernel semaphore queue contents and values cannot be observed portably. `next_count` is sampled while the observer owns the monitor; urgent waiters run before the observer, so this counter will usually be zero. The queue panel shows the first 128 queued requests; worker snapshots show the latest 128 worker records. All accepted requests still execute and are saved. Logs are bounded to 64 events; spin checks are aggregated. Observer JSON is serialized under monitor ownership at 10 Hz, so **live mode adds measurable overhead**. Headless benchmarks have no observer/UI/event logging; do not compare their timings with dashboard timings.

## Reproducibility and presets

Each case gets a pre-generated CSV trace with unique IDs, exact selected read/write counts, seeded targets, and absolute scheduled times. Each strategy gets identical trace contents for equivalent settings. The runner saves trace SHA-256 with every result. Native live trace generation uses `mt19937`; Python benchmark traces use `random.Random`, so the same seed alone does not imply identical traces across those two generators. Use the saved CSV when exact replay matters.

The native producer compares the clock to absolute deadlines, submits all overdue requests without waiting for completions, and records lateness. Long gaps are slept in short deadline slices for responsive manual controls. Real-time arrival precision is not guaranteed. Setup/worker startup can delay the first arrivals; no late arrivals are discarded. A run continues until all accepted work drains.

The benchmark runner resets files through a fresh native process per run, performs one excluded warm-up per configuration, then shuffles measured configuration/repetition jobs using seed 42. It defaults to three repeats. `configuration.json` records OS, logical/physical core information where obtainable, compiler, flags, file size, polling settings, and seed. Physical core discovery was denied on this machine and is explicitly unavailable. CPU model text is recorded, filesystem/storage details must be supplied on the presentation machine. Buffered I/O and warm OS cache are intentional common conditions: there is no cache eviction, `fsync`, or assertion of pure disk performance. Do not extrapolate short smoke timings to sustained load.

Presets focus on interactions: `workers` sweeps 1–64 workers × 90/50/10% reads; `granularity` sweeps 1/3/8/16/32 files × uniform/hotspot × all three conditions; `traffic` compares sparse vs heavy and steady vs burst at constant request counts/offered rates within each pair; `polling` compares 1/10/50 ms. `idle` leaves an empty-queue interval. There is a separate fully empty-queue shutdown correctness test. Full sweeps can be expensive, especially busy waiting. Avoid other CPU-heavy work while measuring; rerun with longer traces for presentation-grade performance conclusions.

Each measured run saves `command.json`, `requests.csv`, and `summary.json`. Figures are standalone SVG with units and median/IQR; `chart-data.csv` and `runs.csv` preserve data. The SVG exporter is dependency-free and editable. The worker/granularity presets also produce interaction line charts. Graphs contain measured data only. Never combine synthetic and real-only cases in the same output folder or overwrite an existing experiment if preserving its provenance matters.

## Presentation sequence

1. Start the bridge, keep N=3/W=8, choose condition variables and per-file + operation. Use zero synthetic delay first to establish that the program performs real file operations; inspect versions and checksums in saved outputs.
2. For visibility, set **synthetic delay to 100 ms**, 60 requests/s, 50% reads, and a few hundred requests. Point out the synthetic label. Observe independent files active simultaneously and readers sharing a file.
3. Submit a write burst to File A. While A is busy, submit writes to B and C. Watch workers retain hot-file requests; free-file requests can remain queued when all workers are occupied.
4. Keep conditions per operation, submit reader bursts to A/B/C, then observe one file release while others remain active. Its own eligible condition is notified. Repeat with `per file` and `global`; compare unnecessary wakes after equivalent requests. Live manual timing is a demonstration, not a controlled benchmark.
5. Compare busy waiting and polling using the same settings. Read process CPU core equivalents and failed checks. Stop & drain, then show the actual headless graphs in `results/smoke/`. Explain that offered load capped this smoke test's throughput.
6. End with the hypotheses about worker count and condition granularity. Use the supplied worker/granularity presets on the presentation machine to investigate them; the smoke test does not establish an optimal worker count or prove finer conditions always win.

For a repeatable hot-file example use the trace in `runtime/tests/head-of-line/trace.csv` after running tests. For deterministic monitor unit tests, run `build/pool_lab.exe --test-monitor` under a watchdog (`tools/test.py` already does). Windows MinGW race sanitizers were not available/exercised. A future Linux build may be compiled with ThreadSanitizer; that is an unverified follow-up, not a passed check.
