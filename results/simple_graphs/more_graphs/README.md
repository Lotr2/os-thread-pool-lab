# More plain graphs

These six additional charts use the same axes, units, legends and marker style as graphs 01–08. Existing charts are unchanged. All values come from the completed study; no benchmark was rerun.

| Chart | Finding worth discussing | Scope / caveat |
| --- | --- | --- |
| 09 — CPU cost vs workers | In the read-heavy case, busy waiting rose from 0.120 CPU seconds/1,000 tasks at W1 to 1.058 at W64; the condition-variable pool rose from 0.132 to 0.537. Compare this with throughput in graph01. | More CPU work does not necessarily mean more completed work. CPU seconds sum work across cores, not wall-clock delay. |
| 10 — Throughput vs offered rate | At 16,780 offered requests/s, thread per request completed a median 7,928/s, versus 16,773/s for the pool. At the low offered rate, both kept up. | All accepted requests completed, without cap/rejection. Offered trace deadlines can be late in practice; graph14 includes this delay. Only three offered rates were measured. |
| 11 — Hotspot throughput | Moving from roughly uniform targets to all requests on A reduced the pool's median throughput from 16,758/s to 9,586/s. Busy waiting fell from 16,769/s to 11,818/s. Polling increased from 2,018/s to 3,908/s in these runs. | This is a useful counterexample to a universal ranking. It does not prove concentrating requests helps polling generally or isolate the cause. The x axis uses the actual trace proportions, not input mixture weights. |
| 12 — Requested vs observed polling | Requested sleeps of 1, 5 and 10 ms all produced observed mean cycles around 15.7–15.8 ms; 50 ms produced about 62.8 ms. | A cycle includes sleep plus monitor reacquisition. This is not a pure timer-resolution test. The grey line is the requested-value reference, not fabricated measured data. |
| 13 — Concurrent reads vs writes | With three files and eight pool workers, pure-write runs reached three simultaneous operations; pure-read runs reached eight. | The number of files limits concurrent exclusive writers, not the total number of readers. This is observed peak concurrency; it is not average utilization. B/C diagnostic runs also reached 3 writes / 8 reads. |
| 14 — Completion delay vs load | At the highest offered rate, the median per-run P95 delay from scheduled arrival was about 1,280 ms for thread per request versus 4.77 ms for the pool. | This includes producer lateness. Measuring only from actual acceptance would hide the baseline's late submissions. It is the median of run-level P95 values, not a percentile pooled across runs. |

For a 20-minute class talk, choose two or three additions rather than showing every chart. **10** shows why reuse can help under load; **12** connects timed polling to observed waiting; **13** makes the reader/writer concurrency rules concrete. **11** is useful if you want to discuss an unexpected result. Graph09 pairs naturally with the existing graph01.

Every measured point is a median of five runs. Q1/Q3 remain in the CSVs and the full uncertainty plots remain in the original study. A line joins measured settings; intermediate values were not measured. All axes are linear and begin at zero. PNGs are 1920 × 1080; SVGs and point tables are in `svg/` and `data/`.

Source: `../../presentation/run-20261201-174009/`. To regenerate from the workspace root: `python tools/more_plain_graphs.py`. The output is also packaged as `results/simple_graphs/more_graphs.zip` and included in the updated `results/simple_graphs.zip`.
