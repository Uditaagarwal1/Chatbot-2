"""
Simple concurrent load test for /chat endpoint.

Usage:
  python load_test.py --url http://localhost:5000/chat --users 120 --message "What is climate change?"
"""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests


def run_one(url: str, payload: dict, timeout_sec: int):
    t0 = time.perf_counter()
    try:
        with requests.post(url, json=payload, stream=True, timeout=timeout_sec) as r:
            status = r.status_code
            body = ""
            if status == 200:
                for line in r.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    if line.startswith("data: "):
                        body += line[6:]
            else:
                try:
                    body = json.dumps(r.json())
                except Exception:
                    body = r.text[:300]
            dt = time.perf_counter() - t0
            return {"status": status, "seconds": dt, "body": body[:300]}
    except Exception as e:
        dt = time.perf_counter() - t0
        return {"status": 0, "seconds": dt, "body": str(e)}


def pct(values, p):
    if not values:
        return 0.0
    values = sorted(values)
    idx = int((p / 100.0) * (len(values) - 1))
    return values[idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:5000/chat")
    ap.add_argument("--users", type=int, default=120)
    ap.add_argument("--message", default="What is climate change?")
    ap.add_argument("--language", default="English")
    ap.add_argument("--timeout", type=int, default=90)
    args = ap.parse_args()

    payload = {"query": args.message, "language": args.language}
    start = time.perf_counter()
    results = []

    with ThreadPoolExecutor(max_workers=args.users) as ex:
        futures = [ex.submit(run_one, args.url, payload, args.timeout) for _ in range(args.users)]
        for fut in as_completed(futures):
            results.append(fut.result())

    elapsed = time.perf_counter() - start
    by_status = {}
    latencies = []
    for r in results:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        latencies.append(r["seconds"])

    print("=== Load Test Summary ===")
    print(f"Target: {args.url}")
    print(f"Concurrent users: {args.users}")
    print(f"Total elapsed: {elapsed:.2f}s")
    print("Status counts:")
    for code, count in sorted(by_status.items(), key=lambda x: str(x[0])):
        print(f"  {code}: {count}")
    print("Latency:")
    print(f"  min: {min(latencies):.2f}s")
    print(f"  p50: {pct(latencies, 50):.2f}s")
    print(f"  p95: {pct(latencies, 95):.2f}s")
    print(f"  max: {max(latencies):.2f}s")

    failures = [r for r in results if r["status"] not in (200,)]
    if failures:
        print("Sample non-200 responses:")
        for item in failures[:5]:
            print(f"  status={item['status']} body={item['body']}")


if __name__ == "__main__":
    main()
