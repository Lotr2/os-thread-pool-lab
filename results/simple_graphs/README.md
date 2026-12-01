# Plain graphs

The six main PNGs have conventional axes, units, markers and legends. No headline conclusions or speaker text are printed on the charts. They use the existing measured data; no experiments were rerun.

| File | X axis | Y axis | Lines / bars |
| --- | --- | --- | --- |
| 01 | Worker threads | Completed requests/second | Busy waiting, polling, condition variables; 90% reads |
| 02 | Worker threads | Completed requests/second | Same three modes; 90% writes |
| 03 | File count | Unnecessary condition returns/1,000 requests | Global, per-file, per-file-and-operation conditions; hotspot traffic |
| 04 | File count | CPU seconds/1,000 requests | Same three condition configurations; hotspot traffic, 32 workers |
| 05 | File count | CPU seconds/1,000 requests | Same three configurations; uniform traffic, 8 workers |
| 06 | Waiting strategy | CPU percentage of this machine | Busy waiting, polling, condition variables; idle |

`extra/` contains two optional plain charts: threads created versus requests, and useful/unnecessary condition returns for the staged File A release. SVGs for main charts are in `svg/`; editable point tables are in `data/`. PNGs are 1920 × 1080.

Six additional charts (09–14) are in [more_graphs/](more_graphs/README.md): CPU cost versus workers, thread creation versus reuse under load, hotspot throughput, observed polling cycles, read/write concurrency, and completion delay. Regenerate them with `python tools/more_plain_graphs.py`.

Graphs 03, 04 and 05 all use the condition-variable pool: their lines vary condition granularity. Graphs 03/04 use 32 workers and hotspot traffic; graph05 uses 8 workers and uniform traffic. Comparing graph04 directly with graph05 changes both worker count and target distribution.

Main line-chart points are medians of five independent runs. The original Q1/Q3 values remain in the CSVs; full uncertainty plots remain in the original study. Lines join the tested settings; there are no measured values between the markers. Axes are linear and start at zero. The 24-file tick in file-count charts is only an axis tick; measurements were at 1/3/8/16/32 files.

Hotspot traffic means 80% forced to File A plus a uniform remainder. Actual File A concentration changes with file count; within each file count the three configurations replay identical traces. CPU seconds sum processor work across cores, not elapsed waiting time. Tiny idle CPU values can be limited by counter resolution. The staged notification chart is a single observed event, kept separate from performance data.

Source: `../presentation/run-20261201-174009/`. `data/catalog.json` links each graph to its point table. To regenerate from the workspace root, run `python tools/plain_graphs.py`.
