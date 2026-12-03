# churn-3.12

Python 3.12.0, 2026-12-03 23:31, 1.0 min a run unless the step says, extra flags: ``

| step | lost | overflow | stalls | late | lat_p50_ms | lat_max_ms | clicks | cb_p50_us | cb_p99_us | cb_max_us | gap_max_ms | gil_max_ms | cpu_pct | rss_mb | queue_ms | period | in_block | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cycles50 | 0 | 0 | 0 | 0 |  |  |  | 61 | 285 | 4386 | 1383.9 | 77.94 | 9.5 | 321.8 | 1.69 | 4096 | 256 | cycles 50, hangs 0, silent starts 0, dead inputs 0, stop max 1.09 s |
| cycles50-fast | 0 | 0 | 0 | 0 |  |  |  | 65 | 285 | 903 | 1128.9 | 61.82 | 9.9 | 314.4 | 21.75 | 4096 | 256 | cycles 50, hangs 0, silent starts 0, dead inputs 0, stop max 0.99 s |
| cycles20-samedevice | 0 | 0 | -1 | 0 | 738.2 | 771.7 | 101/134 | 30 | 176 | 617 | 1461.6 | 99.0 | 9.3 | 324.3 | 3.33 | 4096 | 256 | cycles 20, hangs 0, silent starts 0, dead inputs 0, stop max 1.03 s |
| edits | 0 | 0 | 0 | 0 |  |  |  | 58 | 266 | 2899 | 14.6 | 52.46 | 9.7 | 359.4 | 22.29 | 4096 | 256 | edits 102, errors 0 |
| edits-fast | 0 | 0 | 0 | 0 |  |  |  | 64 | 299 | 9110 | 21.9 | 108.05 | 13.1 | 397.7 | 23.75 | 4096 | 256 | edits 864, errors 0 |
