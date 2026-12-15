r"""100% Offline Concurrent Performance / Load Test CLI for OCR On-Premise Cluster.

Usage:
    .\.venv\Scripts\python.exe loadbalancer\perf_test.py --target http://127.0.0.1:8000 --file path\to\invoice.pdf --requests 8 --concurrency 4
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import requests

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def login_and_get_token(target: str, username: str, password: str) -> str:
    r = requests.post(
        f"{target.rstrip('/')}/api/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    r.raise_for_status()
    return str(r.json()["access_token"])


def send_one_ocr(
    idx: int,
    target: str,
    token: str,
    filename: str,
    file_bytes: bytes,
    doc_type: str,
    engine: str,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        r = requests.post(
            f"{target.rstrip('/')}/api/ocr",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": (filename, file_bytes)},
            data={
                "doc_type": doc_type,
                "engine": engine,
                "save_history": "false",
                "include_preview": "false",
            },
            timeout=300,
        )
        elapsed = time.perf_counter() - t0
        served_by = r.headers.get("X-Served-By", "single-server")
        ok = r.status_code == 200
        return {
            "req_id": idx,
            "ok": ok,
            "status_code": r.status_code,
            "elapsed_sec": round(elapsed, 3),
            "served_by": served_by,
            "error": "" if ok else r.text[:160],
        }
    except Exception as exc:
        return {
            "req_id": idx,
            "ok": False,
            "status_code": 0,
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "served_by": "error",
            "error": str(exc)[:160],
        }


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def main() -> None:
    ap = argparse.ArgumentParser(description="OCR On-Premise Cluster Performance Test")
    ap.add_argument("--target", default="http://127.0.0.1:8000", help="Target URL (Load Balancer or single server)")
    ap.add_argument("--file", required=True, help="Path to sample PDF/JPG/PNG file to benchmark")
    ap.add_argument("--requests", type=int, default=8, help="Total OCR requests to send (default: 8)")
    ap.add_argument("--concurrency", type=int, default=4, help="Concurrent parallel users (default: 4)")
    ap.add_argument("--doc-type", default="auto", help="OCR doc_type (default: auto)")
    ap.add_argument("--engine", default="paddleocr", help="OCR engine (default: paddleocr)")
    ap.add_argument("--user", default="admin", help="Login username (default: admin)")
    ap.add_argument("--password", default="admin123", help="Login password (default: admin123)")
    args = ap.parse_args()

    fpath = Path(args.file)
    if not fpath.is_file():
        raise SystemExit(f"[ERROR] File tidak ditemukan: {fpath}")
    file_bytes = fpath.read_bytes()

    print("=" * 68)
    print(f"  OCR PERFORMANCE TEST -> {args.target}")
    print(f"  File: {fpath.name} ({len(file_bytes)/1024:.1f} KB) | Total: {args.requests} req | Concurrency: {args.concurrency}")
    print("=" * 68)

    token = login_and_get_token(args.target, args.user, args.password)
    t_start = time.perf_counter()
    results: List[Dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futs = [
            pool.submit(
                send_one_ocr, i, args.target, token, fpath.name, file_bytes, args.doc_type, args.engine
            )
            for i in range(1, args.requests + 1)
        ]
        for fut in as_completed(futs):
            res = fut.result()
            results.append(res)
            tag = "OK" if res["ok"] else f"ERR({res['status_code']})"
            print(f"  [Req #{res['req_id']:02d}] {tag:<8} | {res['elapsed_sec']:6.2f}s | Worker: {res['served_by']}")

    total_wall = time.perf_counter() - t_start
    ok_res = [r for r in results if r["ok"]]
    latencies = [r["elapsed_sec"] for r in ok_res]
    worker_dist = dict(Counter(r["served_by"] for r in results))
    throughput_per_min = (len(ok_res) / max(0.001, total_wall)) * 60.0

    summary = {
        "tested_at": datetime.now().isoformat(),
        "target": args.target,
        "file": fpath.name,
        "total_requests": args.requests,
        "concurrency": args.concurrency,
        "success": len(ok_res),
        "failed": len(results) - len(ok_res),
        "total_wall_seconds": round(total_wall, 2),
        "throughput_docs_per_min": round(throughput_per_min, 2),
        "latency_sec": {
            "min": round(min(latencies), 2) if latencies else 0.0,
            "avg": round(statistics.mean(latencies), 2) if latencies else 0.0,
            "p50": round(percentile(latencies, 50), 2) if latencies else 0.0,
            "p95": round(percentile(latencies, 95), 2) if latencies else 0.0,
            "max": round(max(latencies), 2) if latencies else 0.0,
        },
        "worker_distribution": worker_dist,
        "details": sorted(results, key=lambda x: x["req_id"]),
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"perf_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n" + "=" * 68)
    print(f"  RINGKASAN PERFORMANCE TEST")
    print(f"  Sukses / Total      : {summary['success']} / {summary['total_requests']} ({summary['failed']} gagal)")
    print(f"  Total Waktu (Wall)  : {summary['total_wall_seconds']} detik")
    print(f"  Throughput          : {summary['throughput_docs_per_min']} dokumen / menit")
    print(f"  Latency (Min/Avg/P95/Max): {summary['latency_sec']['min']}s / {summary['latency_sec']['avg']}s / {summary['latency_sec']['p95']}s / {summary['latency_sec']['max']}s")
    print(f"  Distribusi Worker   : {worker_dist}")
    print(f"  Laporan JSON        : {out_file}")
    print("=" * 68)


if __name__ == "__main__":
    main()
