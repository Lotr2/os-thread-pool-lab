# Data dictionary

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
