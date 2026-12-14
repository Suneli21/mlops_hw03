import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import httpx

BASE_URL = os.environ.get("APP_URL", "http://localhost:8000")
TOKEN = os.environ.get("LOAD_TOKEN")
if not TOKEN:
    raise SystemExit("Set LOAD_TOKEN env var (e.g. export LOAD_TOKEN=tok-...)")

QUERIES = [
    "Какой у меня тариф и почему не загружается большой файл?",
    "Какой сейчас статус сервиса files?",
    "Проверь моё обращение и что с ним?",
]


async def one_request(client: httpx.AsyncClient, query: str) -> dict:
    started = time.monotonic()
    ttft: float | None = None
    answer_chars = 0
    error: str | None = None
    status_code: int | None = None

    try:
        r = await client.post(f"{BASE_URL}/api/v1/conversations", headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}, json={"title": "load"}, timeout=30)
        r.raise_for_status()
        conv_id = r.json()["id"]

        async with client.stream("POST", f"{BASE_URL}/api/v1/conversations/{conv_id}/chat", headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}, json={"content": query}, timeout=300) as response:
            status_code = response.status_code
            event = None
            async for line in response.aiter_lines():
                if line.startswith("event: "):
                    event = line[7:].strip()
                elif line.startswith("data: "):
                    if event == "delta":
                        if ttft is None:
                            ttft = time.monotonic() - started
                        try:
                            payload = json.loads(line[6:])
                            answer_chars += len(payload.get("content", ""))
                        except json.JSONDecodeError:
                            pass
                    elif event == "error":
                        error = line[6:]
                        break
                    elif event == "done":
                        break
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    total = time.monotonic() - started
    return {
        "ttft_seconds": ttft,
        "total_seconds": total,
        "answer_chars": answer_chars,
        "status_code": status_code,
        "error": error,
    }


async def run_level(concurrency: int, n_requests: int, queries: list[str]) -> list[dict]:
    sem = asyncio.Semaphore(concurrency)
    results: list[dict] = []

    async def worker(i: int):
        async with sem:
            async with httpx.AsyncClient(timeout=300) as client:
                return await one_request(client, queries[i % len(queries)])

    tasks = [worker(i) for i in range(n_requests)]
    for coro in asyncio.as_completed(tasks):
        results.append(await coro)
    return results


def summarize(results: list[dict], concurrency: int) -> dict:
    ok = [r for r in results if r["error"] is None]
    errors = [r for r in results if r["error"] is not None]
    ttfts = [r["ttft_seconds"] for r in ok if r["ttft_seconds"] is not None]
    totals = [r["total_seconds"] for r in ok]
    n = len(results)

    def pct(xs: list[float], p: float) -> float | None:
        if not xs:
            return None
        s = sorted(xs)
        k = max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))
        return s[k]

    return {
        "concurrency": concurrency,
        "n_requests": n,
        "n_ok": len(ok),
        "n_error": len(errors),
        "success_rate": len(ok) / n if n else 0.0,
        "ttft_p50_seconds": pct(ttfts, 0.5),
        "ttft_p95_seconds": pct(ttfts, 0.95),
        "total_p50_seconds": pct(totals, 0.5),
        "total_p95_seconds": pct(totals, 0.95),
        "total_mean_seconds": statistics.mean(totals) if totals else None,
        "errors_sample": [r["error"] for r in errors[:5]],
    }


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default="baseline")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--warmup", type=int, default=5)
    args = p.parse_args()

    print(f"Warmup: {args.warmup} requests, concurrency=1")
    await run_level(1, args.warmup, QUERIES)

    print(f"Run: {args.n} requests, concurrency={args.concurrency}")
    started = time.monotonic()
    results = await run_level(args.concurrency, args.n, QUERIES)
    elapsed = time.monotonic() - started

    summary = summarize(results, args.concurrency)
    summary["wall_seconds"] = elapsed
    summary["throughput_rps"] = args.n / elapsed if elapsed > 0 else 0
    summary["config"] = args.config

    out = Path("artifacts") / f"load_{args.config}_c{args.concurrency}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "raw": results}, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== LOAD SUMMARY ===")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    asyncio.run(main())