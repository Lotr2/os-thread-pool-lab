# Short classroom demo

1. Build and run `python server.py` from the workspace. Open http://127.0.0.1:8765. Choose D3, N3/W8 and 0 scheduled requests. Start: the pool waits on task_available. The headless G03 measurements use independent 20-second windows; this live view is not their source.
2. Submit one read, then a burst. Point to claim, file reservation and versioned record updates. Use zero service delay first to establish real file I/O. For visibility, explicitly set synthetic delay to 100 ms; the dashboard labels it. This visualization run is separate from all retained real-only timing results.
3. To make file waiting visible, submit a write burst to File A, then readers for A. Waiting writers have priority over new readers. Submit independent work to B/C and observe whether spare workers can claim it.
4. For the exact selective-wakeup example, use the saved G12 timeline and event logs, or run the deterministic native command below into a fresh output directory. It starts actual writers on A/B/C, confirms every designated condition waiter is queued, releases only A, records what returns/reserves/re-waits, then releases the remaining staging gates. The gates are intentional staging, not a throughput measurement.

```powershell
.\build\pool_lab.exe --staged readers --granularity global --out runtime/presentation-demo-global-readers
.\build\pool_lab.exe --staged readers --granularity operation --out runtime/presentation-demo-operation-readers
.\build\pool_lab.exe --staged writer --granularity file --out runtime/presentation-demo-file-writer
.\build\pool_lab.exe --staged writer --granularity operation --out runtime/presentation-demo-operation-writer
```

The saved raw/demo-*/events.csv files include enqueue, handoff, return, reserve and re-wait events. `stage_A_before` / `stage_A_after` delimit the isolated A-release counts; raw requests confirm B/C holders span that interval. G12 counts are observed, not idealized expected values.

5. Show G12-stacked then G13/G14: selective notification saves work when many heterogeneous waiters are present, but not every workload rewards more structure. Use G15 to keep derived counts, sizeof estimates and process RSS separate.
6. Optionally show G17-timeline: paired clustered/interleaved traces have the same task/target counts and deadlines. At W2/W4 all pool workers can retain A requests while B/C work remains queued. Gray is pool queue time, gold is admission delay, and file-colored segments are reservations. The saved trace has synthetic 10 ms service delay; replay `raw/ordered-D3-4-clustered/trace.csv` with --service 10 into a fresh output directory. This is pool occupation, not a deadlock.
7. Stop & drain. Explain that G01–G03/G05–G11/G13–G15 use headless zero-synthetic-delay benchmark data; G04 uses a separate sampled observer; G12/G16/G17 are focused staged/synthetic evidence. FIFO condition selection is an explicit gate property, not an OS semaphore guarantee or starvation-freedom proof.
