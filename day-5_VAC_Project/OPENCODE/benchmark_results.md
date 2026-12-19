# USB Sentinel - Benchmark Results

- Date (UTC): 2026-12-19 08:13:58
- Python: 3.13.7 on nt (16 logical CPUs)
- Target: audit recording step < 50 ms mean per operation -> **MET**
- Audit log verification after benchmark: VALID - 18 record(s) verified, hash chain and sealed anchor match.

| Synthetic size | Runs | Copy mean (ms) | Throughput (MB/s) | Classification (ms) | Audit record mean (ms) | Audit record median (ms) | Audit p95 (ms) | Audit max (ms) | Anomaly eval (ms) | End-to-end mean (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 MB | 10 | 11.7 | 110 | 0.06 | 13.75 | 13.55 | 15.84 | 15.84 | 12.04 | 43.1 |
| 50 MB | 5 | 117.2 | 427 | 0.07 | 17.33 | 17.14 | 19.24 | 19.24 | 13.21 | 151.7 |
| 500 MB | 3 | 713.4 | 704 | 0.05 | 17.50 | 17.06 | 19.32 | 19.32 | 14.07 | 749.7 |

Timings are wall-clock measurements on the machine above. Copy time and throughput depend heavily on the storage device (SSD/HDD/USB flash) and operating-system caching.
