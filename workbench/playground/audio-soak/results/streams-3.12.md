# streams-3.12

Python 3.12.0, 2026-12-04 05:35, 2.0 min a run unless the step says, extra flags: ``

The `ins*` rows are a rerun (05:58) after the harness chained the extra Device Ins' starts (a sequence outlet takes one edge; the first run started only the last Device In). `ch64` plays and records on one device: its input died at start (#343).

| step | lost | overflow | stalls | late | lat_p50_ms | lat_max_ms | clicks | cb_p50_us | cb_p99_us | cb_max_us | gap_max_ms | gil_max_ms | cpu_pct | rss_mb | queue_ms | period | in_block | note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ch16 | 0 | 0 | 0 | 0 | 779.6 | 795.7 | 117/121 | 44 | 279 | 1208 | 42.5 | 88.0 | 12.1 | 359.1 | 14.98 | 4096 | 256 |  |
| ch64 | 0 | 0 | 0 | 0 |  |  |  | 58 | 313 | 309 | 42.4 | 44.52 | 6.3 | 327.7 | 0.0 | 4096 | 0 |  |
| ch64-all | 0 | 0 | 0 | 0 |  |  |  | 77 | 507 | 10041 | 22.7 | 79.06 | 23.0 | 334.0 | 0.25 | 4096 | 256 |  |
| ins4-same | 0 | 0 | 0 | 0 | 780.1 | 796.2 | 117/121 | 60 | 610 | 11205 | 42.5 | 102.9 | 17.5 | 359.2 | 16.38 | 4096 | 256 |  |
| ins3-other | 0 | 0 | 0 | 0 | 779.0 | 795.4 | 117/121 | 57 | 343 | 5315 | 42.5 | 117.32 | 20.8 | 334.6 | 14.54 | 4096 | 256 |  |
| in-mic-out-bh | 0 | 0 | 0 | 0 |  |  | 0/120 | 15 | 27 | 1929 | 18.5 | 86.7 | 12.8 | 360.2 | 68.27 | 4096 | 256 |  |
