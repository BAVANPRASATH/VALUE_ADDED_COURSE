"""Benchmark synthetic transfers of 1 MB, 50 MB and 500 MB.

Measures, per file size:
  - controlled copy wall time and throughput
  - classification time
  - audit recording time (the "recording step"; target < 50 ms per operation)
  - anomaly evaluation time
  - end-to-end workflow time

All data is synthetic, written into a temporary directory and removed again.
The audit log is verified at the end.

Usage:
    python scripts/benchmark.py [--quick] [--out benchmark_results.md]
"""

from __future__ import annotations

import argparse
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import make_synthetic_file  # noqa: E402

from usb_sentinel.config import Settings  # noqa: E402
from usb_sentinel.harness import AgentHarness, TransferRequest  # noqa: E402

SIZES_MB = (1, 50, 500)
TARGET_MS = 50.0


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark USB Sentinel synthetic transfers.")
    parser.add_argument("--quick", action="store_true", help="Fewer iterations (1 MB x5, 50 MB x3, 500 MB x1).")
    parser.add_argument("--out", help="Write a Markdown results table to this path.")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary benchmark directory.")
    args = parser.parse_args(argv)

    iterations = {1: 5, 50: 3, 500: 1} if args.quick else {1: 10, 50: 5, 500: 3}

    temp_dir = Path(tempfile.mkdtemp(prefix="usb-sentinel-bench-")).resolve()
    try:
        settings = Settings.load(temp_dir)
        settings.anomaly.off_hours_enabled = False
        harness = AgentHarness(settings, username="benchmark.user")
        device = harness.device_agent.mock_device()
        synthetic_dir = temp_dir / "synthetic"
        synthetic_dir.mkdir(parents=True, exist_ok=True)

        print("USB Sentinel - synthetic transfer benchmark")
        print(f"Machine: {os.cpu_count()} logical CPU(s), Python {sys.version.split()[0]}, temp dir: {temp_dir}")
        print(f"Target: audit recording step < {TARGET_MS:.0f} ms per operation\n")

        rows: list[dict[str, float | int | str]] = []
        for size_mb in SIZES_MB:
            size_bytes = size_mb * 1024 * 1024
            runs = iterations[size_mb]
            free = shutil.disk_usage(temp_dir).free
            if free < size_bytes * 2 + 200 * 1024 * 1024:
                print(f"[skip] {size_mb} MB: not enough free disk space ({free / (1024 ** 3):.2f} GiB free).")
                continue
            # Unique names per size avoid artificial repeat alerts across sizes.
            name = f"Synthetic_{size_mb}MB_File.pdf"
            source = make_synthetic_file(synthetic_dir / name, size_bytes)

            copy_ms: list[float] = []
            classify_ms: list[float] = []
            audit_ms: list[float] = []
            anomaly_ms: list[float] = []
            total_ms: list[float] = []
            throughput_mbps: list[float] = []
            total_alerts = 0

            for run_index in range(runs):
                marks: dict[str, float] = {}
                stage_ms: dict[str, float] = {}

                def progress(stage: str, state: str, _detail: str = "") -> None:
                    now = time.perf_counter()
                    if state == "running":
                        marks[stage] = now
                    elif state in ("done", "failed") and stage in marks:
                        stage_ms[stage] = (now - marks[stage]) * 1000.0

                t0 = time.perf_counter()
                result = harness.execute_transfer(
                    TransferRequest(source_path=str(source), device=device, reason="Academic Work"),
                    progress=progress,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if not result.ok:
                    print(f"  [error] {size_mb} MB run {run_index + 1}: {result.message}")
                    continue
                total_alerts += len(result.alerts)
                copy = stage_ms.get("transfer", 0.0)
                copy_ms.append(copy)
                classify_ms.append(stage_ms.get("classify", 0.0))
                audit_ms.append(stage_ms.get("audit", 0.0))
                anomaly_ms.append(stage_ms.get("anomaly", 0.0))
                total_ms.append(elapsed_ms)
                throughput_mbps.append((size_bytes / (1024 * 1024)) / (copy / 1000.0) if copy > 0 else 0.0)

                # Remove the copied file to keep disk usage bounded; metadata remains in the log.
                try:
                    Path(result.destination_path).unlink()
                except OSError:
                    pass

            report = harness.audit_agent.verify_chain()
            rows.append(
                {
                    "size_mb": size_mb,
                    "runs": runs,
                    "copy_mean": statistics.mean(copy_ms),
                    "throughput": statistics.mean(throughput_mbps),
                    "classify_mean": statistics.mean(classify_ms),
                    "audit_mean": statistics.mean(audit_ms),
                    "audit_median": statistics.median(audit_ms),
                    "audit_p95": percentile(audit_ms, 0.95),
                    "audit_max": max(audit_ms),
                    "anomaly_mean": statistics.mean(anomaly_ms),
                    "total_mean": statistics.mean(total_ms),
                    "alerts": total_alerts,
                }
            )
            print(
                f"{size_mb:>4} MB x{runs:<2} | copy {statistics.mean(copy_ms):8.1f} ms ({statistics.mean(throughput_mbps):6.0f} MB/s) "
                f"| classify {statistics.mean(classify_ms):.2f} ms "
                f"| audit record {statistics.mean(audit_ms):6.2f} ms mean / {statistics.median(audit_ms):6.2f} ms median "
                f"| anomaly {statistics.mean(anomaly_ms):5.2f} ms | total {statistics.mean(total_ms):8.1f} ms"
            )
            # Delete source before the next size to bound disk usage.
            try:
                source.unlink()
            except OSError:
                pass

        print("\nSummary")
        print("| Synthetic size | Runs | Copy mean (ms) | Throughput (MB/s) | Classification (ms) | Audit record mean (ms) | Audit record median (ms) | Audit p95 (ms) | Audit max (ms) | Anomaly eval (ms) | End-to-end mean (ms) |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for row in rows:
            print(
                f"| {row['size_mb']} MB | {row['runs']} | {row['copy_mean']:.1f} | {row['throughput']:.0f} | "
                f"{row['classify_mean']:.2f} | {row['audit_mean']:.2f} | {row['audit_median']:.2f} | {row['audit_p95']:.2f} | "
                f"{row['audit_max']:.2f} | {row['anomaly_mean']:.2f} | {row['total_mean']:.1f} |"
            )

        all_audit = [row["audit_mean"] for row in rows]
        final_report = harness.audit_agent.verify_chain()
        print(f"\nAudit log verification: {final_report.summary()}")
        if all_audit:
            worst = max(all_audit)
            verdict = "MET" if worst < TARGET_MS and final_report.valid else "NOT MET"
            print(f"Recording step target (< {TARGET_MS:.0f} ms mean per operation): {verdict}  (worst size mean: {worst:.2f} ms)")
        else:
            verdict = "NOT MEASURED"

        if args.out:
            out = Path(args.out)
            lines = [
                "# USB Sentinel - Benchmark Results",
                "",
                f"- Date (UTC): {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())}",
                f"- Python: {sys.version.split()[0]} on {os.name} ({os.cpu_count()} logical CPUs)",
                f"- Target: audit recording step < {TARGET_MS:.0f} ms mean per operation -> **{verdict}**",
                f"- Audit log verification after benchmark: {final_report.summary()}",
                "",
                "| Synthetic size | Runs | Copy mean (ms) | Throughput (MB/s) | Classification (ms) | Audit record mean (ms) | Audit record median (ms) | Audit p95 (ms) | Audit max (ms) | Anomaly eval (ms) | End-to-end mean (ms) |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
            ]
            for row in rows:
                lines.append(
                    f"| {row['size_mb']} MB | {row['runs']} | {row['copy_mean']:.1f} | {row['throughput']:.0f} | "
                    f"{row['classify_mean']:.2f} | {row['audit_mean']:.2f} | {row['audit_median']:.2f} | {row['audit_p95']:.2f} | "
                    f"{row['audit_max']:.2f} | {row['anomaly_mean']:.2f} | {row['total_mean']:.1f} |"
                )
            lines.append("")
            lines.append(
                "Timings are wall-clock measurements on the machine above. Copy time and throughput depend heavily "
                "on the storage device (SSD/HDD/USB flash) and operating-system caching."
            )
            out.write_text("\n".join(lines) + "\n", encoding="utf-8")
            print(f"Wrote {out}")
        return 0
    finally:
        if not args.keep:
            shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
