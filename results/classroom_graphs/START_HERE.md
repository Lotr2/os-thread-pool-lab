# Graphs for a 20-minute class presentation

Use the **six numbered PNGs in this folder**, in order. Each is 1920 × 1080 (16:9), with one main point, large text, plain names, and values taken from the completed study. Editable SVGs are in `svg/`. No experiments were rerun and the original detailed graphs are unchanged.

## What to say

| Graph | One sentence to explain it | Important context |
| --- | --- | --- |
| 01 — Thread reuse | “The same 4,572 requests needed 4,572 new threads in the baseline, but only eight reusable pool workers.” | This counts thread creation; it does not prove the pool always has lower latency. |
| 02 — Idle CPU | “Busy waiting used about 77% of this machine's CPU capacity while no work arrived; condition variables let workers block.” | Percentage means the experiment's share of all eight logical CPUs. Zero is limited by CPU counter resolution. |
| 03 — Worker count | “Extra workers helped initially, but 64 workers were slower than 32 in both mixes.” | Only the condition-variable pool is shown. Points are five-run medians; the offered rate limits the plateau. Both read-heavy and write-heavy cases improved at moderate worker counts. |
| 04 — Selective wake-up | “When A became free, the shared queue woke four workers; only one could continue. Separate read/write queues woke that one worker.” | A staged real event: B/C remained busy, and all designated waiters were verified queued before releasing A. One observation per configuration. |
| 05 — CPU under contention | “With many workers waiting on a hot file, precise queues reduced notification work and CPU cost.” | Real I/O, three files, 32 workers, balanced reads/writes, approximately 87% of requests targeting one file. CPU time is processor work, not wall-clock waiting time. |
| 06 — The trade-off | “More detailed queues have bookkeeping costs. In this other workload, one shared queue used less CPU.” | Real I/O, eight files, eight workers, uniform targets. The comparison uses the same CPU-time unit as graph05. It is a conditional result, not a universal ranking. |

The small lines on CPU bars show the middle half of five runs. Graph03 omits error bars to keep the two trends readable; the ranges remain in its CSV and the original full graphs. All bar axes begin at zero. Tiny bars keep their true scale and use clear value labels. The labeled dataset and individual values are in `data/`, including original case IDs and units.

## Keep to 20 minutes

- 0–3 min: the shared-file access rules and why a pool helps.
- 3–6 min: how `wait`, `signal`, `mutex`, and the urgent handoff work.
- 6–9 min: a short live demo of idle workers, a burst, and blocked file access.
- 9–17 min: these six graphs; spend the most time on selective wake-up.
- 17–18 min: the qualified conclusion: benefits depend on contention and workload.
- 18–20 min: questions.

`optional/07-optional-pool-blocking.png` is a backup for questions. It shows a free file waiting because all workers retain requests for another file. It uses an explicitly synthetic 10 ms service delay, with one observed trace per ordering; keep it separate from real-file timing results.

## Sources and regeneration

Source: `../presentation/run-20261201-174009/`. The original full study has 950 valid retained runs, five per planned case. The small selection here is not a replacement for all of those results. Its exact filters, values, repetition counts and file hashes are in `data/manifest.json` and the seven CSVs.

From the project root:

```powershell
python tools/classroom_graphs.py
```

The renderer writes SVG and uses `rsvg-convert` for PNG. No data is fabricated or inferred to fill a missing point. This package contains graphs and brief speaker notes; it does not generate a slide deck.
