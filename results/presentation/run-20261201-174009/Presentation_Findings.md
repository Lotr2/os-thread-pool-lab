# Presentation findings — run-20261201-174009

**950/950 valid retained runs, 190 planned cases (189 distinct settings), five independent matched-seed repetitions per case; 11,520,790 requests completed with no detected integrity failures or rejections.** The retained run sequence took 61.8 minutes, including process/export gaps. Warm-ups, pilots, sampled runs, and synthetic demonstrations are excluded from these 950 runs.

The plots show median and IQR of per-run metrics. `summary.csv` also contains run-level bootstrap intervals; five repetitions give limited uncertainty resolution. No request is treated as an independent benchmark repetition.

## Ranked presentation subset

### 1. Selective wake-up is observable

[G12-stacked: Observed useful and unnecessary returns](figures/G12-stacked-observed-useful-and-unnecessary-returns.png) · [SVG](figures/G12-stacked-observed-useful-and-unnecessary-returns.svg) · [chart data](chart-data/G12-counts.csv)

[G12-timeline: Actual selective signaling event timeline](figures/G12-timeline-actual-selective-signaling-event-timeline.png) · [SVG](figures/G12-timeline-actual-selective-signaling-event-timeline.svg) · [chart data](chart-data/G12-event-timeline.csv)

**Question:** Which waiters return when only File A becomes free?

**Observed:** With two eligible readers, D1 had 2 useful + 2 unnecessary returns; D2/D3 each had 2 useful + 0 unnecessary. With one eligible writer, D1 had 1 + 3, D2 had 1 + 1, and D3 had 1 + 0.

**Mechanism:** Shared queues wake waiters with different predicates; explicit reader/writer queues target the eligible class. **Limitation:** These are six staged real events, one per configuration/variant, not timing benchmarks. B/C writers were held with explicit gates, and every designated waiter was confirmed queued before A was released.

### 2. Precision matters when many workers wait

[G13: Unnecessary condition returns](figures/G13-unnecessary-condition-returns.png) · [SVG](figures/G13-unnecessary-condition-returns.svg) · [chart data](chart-data/G13.csv)

[G14: CPU cost of condition granularity](figures/G14-cpu-cost-of-condition-granularity.png) · [SVG](figures/G14-cpu-cost-of-condition-granularity.svg) · [chart data](chart-data/G14.csv)

**Conditions:** N3, W32, 50% reads, hot-mixture targets, 11,440 planned requests/s, 13,728 real-file requests per run, five repetitions. The 80% forced-hot mixture produces approximately 86.7% File A traffic; actual trace fractions are retained.

**Observed unnecessary returns / 1,000 completions:** D1 2.22e+04 (IQR 2.22e+04–2.23e+04); D2 1.84e+04 (IQR 1.83e+04–1.84e+04); D3 0 (IQR 0–0).

**Observed CPU seconds / 1,000 completions:** D1 4.32 (IQR 4.29–4.68); D2 3.3 (IQR 3.27–3.38); D3 0.547 (IQR 0.527–0.559).

**Mechanism:** Counts are consistent with expensive shared-queue notification/re-wait chains under heterogeneous contention. **Limitation:** This compares complete implementations with FIFO notification selection and common writer preference; it does not isolate each instruction or prove general superiority.

### 3. More conditions are not always cheaper

[G15: Structure cost and process memory](figures/G15-structure-cost-and-process-memory.png) · [SVG](figures/G15-structure-cost-and-process-memory.svg) · [chart data](chart-data/G15.csv)

[G14: CPU cost of condition granularity](figures/G14-cpu-cost-of-condition-granularity.png) · [SVG](figures/G14-cpu-cost-of-condition-granularity.svg) · [chart data](chart-data/G14.csv)

**Conditions:** N8, W8, uniform targets, 50% reads, 11,440/s. **Observed CPU seconds / 1,000 requests:** D1 0.323 (IQR 0.307–0.344); D3 0.404 (IQR 0.371–0.406).

**Mechanism:** Extra state and notification bookkeeping can cost more when selective wake-up has little useful work to save. **Limitation:** This is a conditional observed counterexample; CPU timing and cache/runtime effects are not independently isolated. Structural counts are derived and `sizeof` estimates are not measured heap consumption.

### 4. Idle spinning has a measurable cost

[G03: Twenty-second idle windows](figures/G03-twenty-second-idle-windows.png) · [SVG](figures/G03-twenty-second-idle-windows.svg) · [chart data](chart-data/G03.csv)

**Conditions:** N3/W8, no requests, 20 seconds per run, five repetitions. **Observed B CPU core-equivalents:** 6.13 (IQR 5.91–6.41). **B failed checks/s:** 3.31e+06 (IQR 3.19e+06–3.33e+06). **D3 CPU core-equivalents:** 0 (IQR 0–0.00391).

**Mechanism:** Busy workers repeatedly check the empty queue; condition waiters block. **Limitation:** Zero reported CPU means below the resolution of the process counter for that window, not zero power or zero energy. A has no request threads while idle.

### 5. Polling trades queue latency against checking

[G06: Polling interval trade-off](figures/G06-polling-interval-trade-off.png) · [SVG](figures/G06-polling-interval-trade-off.svg) · [chart data](chart-data/G06.csv)

**Conditions:** N3/W8, 50% reads, uniform, 11,440/s, intervals 1/5/10/50 ms, five repetitions each. Requested delay is not the same as observed polling-cycle duration.

**Observed:** 1 ms polling P95 admission wait 31.2 (IQR 31.1–31.4) ms; 50 ms polling P95 admission 0.0004 (IQR 0.0004–0.0005) ms, but its end-to-end P95 was 7.41e+03 (IQR 6.57e+03–8.53e+03) ms.

**Mechanism:** Longer sleeps can move delay into the task queue and reduce simultaneous file contention. **Limitation:** The near-zero admission value alone is misleading; use total latency and actual elapsed polling cycles. No sub-millisecond timer behavior was measured.

### 6. Extra workers help up to a point

[G07: Worker count × read/write mix](figures/G07-worker-count-read-write-mix.png) · [SVG](figures/G07-worker-count-read-write-mix.svg) · [chart data](chart-data/G07.csv)

[G08: CPU cost of more workers](figures/G08-cpu-cost-of-more-workers.png) · [SVG](figures/G08-cpu-cost-of-more-workers.svg) · [chart data](chart-data/G08.csv)

**Conditions:** N3, uniform targets, 16,780/s, W=1/2/4/8/16/32/64, B/C/D3, five repetitions each. **D3 at 90% reads:** W1 throughput 1.4e+04 (IQR 1.3e+04–1.57e+04) req/s; W8 1.68e+04 (IQR 1.68e+04–1.68e+04); W64 1.16e+04 (IQR 1.05e+04–1.22e+04).

**Mechanism:** More workers can expose compatible access, then add synchronization/scheduling work. **Counterexample:** The write-heavy workload also improved from W1 to W8; “more workers hurt writes” is not a universal rule. **Limitation:** The common offered rate caps achieved throughput; this is not a machine-independent optimal pool size.

### 7. Reuse removes creation, not every source of delay

[G01: Thread creation and reuse](figures/G01-thread-creation-and-reuse.png) · [SVG](figures/G01-thread-creation-and-reuse.svg) · [chart data](chart-data/G01.csv)

[G02: Latency and dispatch cost](figures/G02-latency-and-dispatch-cost.png) · [SVG](figures/G02-latency-and-dispatch-cost.svg) · [chart data](chart-data/G02.csv)

**Conditions:** N3/W8, balanced uniform steady traffic, 3,810/s. **Created experiment threads:** A 4.57e+03 (IQR 4.57e+03–4.57e+03); D3 8 (IQR 8–8).

**Mechanism:** D3 reuses eight workers while A creates a thread for every request. **Limitation:** This does not automatically make the pool lower-latency; A startup and D3 queue delay are different timeline components. Both strategies can wait for file access and both still schedule native threads.

### 8. A correct pool can leave free files idle

[G17-timeline: Worker pool blocking request timeline](figures/G17-timeline-worker-pool-blocking-request-timeline.png) · [SVG](figures/G17-timeline-worker-pool-blocking-request-timeline.svg) · [chart data](chart-data/G17-request-timeline.csv)

[G17: Pool occupation by hotspot requests](figures/G17-pool-occupation-by-hotspot-requests.png) · [SVG](figures/G17-pool-occupation-by-hotspot-requests.svg) · [chart data](chart-data/G17.csv)

**Conditions:** W2 and W4; paired 16-request clustered/interleaved all-write traces; identical target counts and all-at-once scheduled arrivals; synthetic 10 ms delay. **Observed, W4:** File B first reservation was 80.3 ms after experiment start for clustered dispatch versus 1.29 ms for interleaving.

**Mechanism:** Every worker can retain a hot-file request while useful work for B/C is still queued. **Limitation:** One focused trace per panel; actual submissions include producer lateness; this is neither a throughput sweep nor a deadlock.

### 9. FIFO is a property of the explicit queue

[G16: Access order under contention](figures/G16-access-order-under-contention.png) · [SVG](figures/G16-access-order-under-contention.svg) · [chart data](chart-data/G16.csv)

**Conditions:** W16, same-file writes followed by late readers, synthetic 100 ms. **Observed:** All six designated D3 writers queued before the first writer released; reservation order matched their actual condition-enqueue order exactly. Late readers were delayed behind pending writers in B/C/D3. Exact tails and overtakes are in `chart-data/G16-tails-and-overtakes.csv`.

**Mechanism:** A private gate selects the first condition waiter; competitive B/C reservations race. **Limitation:** This is a combined notification/policy comparison, not an isolated causal effect of blocking. FIFO notification is not universal request-arrival FIFO, and finite completion does not prove starvation freedom.

### 10. Planned rate is not actual delivery

[G05-arrivals: Planned load versus actual producer delivery](figures/G05-arrivals-planned-load-versus-actual-producer-delivery.png) · [SVG](figures/G05-arrivals-planned-load-versus-actual-producer-delivery.svg) · [chart data](chart-data/G05-arrivals.csv)

[G04: A burst trace through time](figures/G04-a-burst-trace-through-time.png) · [SVG](figures/G04-a-burst-trace-through-time.svg) · [chart data](chart-data/G04.csv)

**Question:** Did monitor contention delay the producer? **Observed:** `runs.csv` records actual offered rate, producer-lateness P95, full-window throughput, completion-minus-scheduled P95, and drain duration for every retained run. G04 separately aligns actual CPU deltas, sampled queue depth, and cumulative arrivals/completions for the same burst trace.

**Mechanism:** The producer follows absolute deadlines but must obtain the monitor to submit work. **Limitation:** G04 contains 24/25/24 sampled observations at approximately 100 ms and includes observer overhead; it is explanatory, not a headless performance comparison.

## Additional results and scope

| Evidence | Location | Interpretation |
| --- | --- | --- |
| Time-weighted occupancy / write-only bound | G09 | Admission intervals include checking and monitor acquisition; residual includes task wait/startup. The N=3 writer bound is not a reader bound. |
| File concentration and per-file occupied time | G10, G11 | 80% means forced-hot mixture weight; graph inputs preserve actual file fractions. Reader occupation is a union, not double-counted overlapping intervals. |
| Matched steady versus burst traffic | G05-traffic | Same request count, operation sequence and mean planned rate for each seed. |
| Sparse thread management | G02-sparse | Twenty requests at 5/s, five independent traces; CPU totals may be resolution-limited. |
| Predicate-counter sensitivity | G00-instrumentation | The retained subset is near offered-load saturation. Similar throughput cannot establish that all instrumentation overhead is negligible. |
| Complete run-level uncertainty | summary.csv, matched-deltas.csv | Median/IQR plus 2,000-resample run-level bootstrap intervals; matched deltas are absolute other-minus-D3 values, never ratios against near-zero counters. |

## Best observed worker settings (descriptive)

| Strategy | Reads | W at highest observed median throughput | Throughput req/s (IQR) |
| --- | ---: | ---: | --- |
| B | 90% | 2 | 1.68e+04 (1.68e+04–1.68e+04) |
| B | 50% | 2 | 1.68e+04 (1.68e+04–1.68e+04) |
| B | 10% | 2 | 1.68e+04 (1.66e+04–1.68e+04) |
| C | 90% | 1 | 1.58e+04 (1.56e+04–1.65e+04) |
| C | 50% | 1 | 1.52e+04 (1.35e+04–1.52e+04) |
| C | 10% | 1 | 1.07e+04 (9.91e+03–1.1e+04) |
| D3 | 90% | 2 | 1.68e+04 (1.68e+04–1.68e+04) |
| D3 | 50% | 2 | 1.68e+04 (1.68e+04–1.68e+04) |
| D3 | 10% | 16 | 1.67e+04 (1.49e+04–1.67e+04) |

Several configurations are offered-load limited and IQRs overlap. This table names the highest sampled median, not a statistically established unique optimum.

## Unavailable or incomplete evidence

No reliable Windows process/thread context-switch counts, energy measurements, measured heap allocation/stack commit, or baseline-to-steady RSS deltas were available. RSS is a process high-water mark. No affinity or power changes were made; storage hardware and filesystem type were not independently characterized. There was no cache eviction/fsync, race-sanitizer run, universal FIFO policy crossed across every waiting mechanism, or second file-size retained sweep. Pure read/write diagnostics use W8 rather than every W. Five repeats support descriptive uncertainty, not a claim of universal ordering. Longer stationary capacity trials and timer-resolution/affinity studies remain optional follow-ups.

The initial `run-20261201-173813` was interrupted during warm-up after detecting CPU-export contamination. It is preserved separately and excluded entirely. The corrected retained binary freezes CPU capture at drain completion before validation/CSV export. No failed/missing retained runs remain.
