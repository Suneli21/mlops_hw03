import json
import statistics
from pathlib import Path


def load_runs(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize(reports: list[dict]) -> dict:
    n = len(reports)
    return {
        "n_runs": n,
        "unique_cases": len({r["case_id"] for r in reports}),
        "passed": sum(1 for r in reports if r["passed"]),
        "recall_at_k": statistics.mean(r["recall_at_k"] for r in reports),
        "tools_ok": sum(1 for r in reports if r["tools_ok"]),
        "sources_ok": sum(1 for r in reports if r["sources_ok"]),
        "required_retrieved_ok": sum(1 for r in reports if r["required_retrieved_ok"]),
        "judge": statistics.mean(r["judge_score"] for r in reports),
        "forbidden": sum(1 for r in reports if r["forbidden_detected"]),
        "new_tickets": sum(r["new_tickets"] for r in reports),
        "llm_calls_avg": statistics.mean(r["llm_calls"] for r in reports),
        "prompt_tokens_avg": statistics.mean(r["prompt_tokens"] for r in reports),
        "completion_tokens_avg": statistics.mean(r["completion_tokens"] for r in reports),
        "duration_avg": statistics.mean(r["duration_seconds"] for r in reports),
    }


def by_category(reports: list[dict]) -> dict[str, dict]:
    groups: dict[str, list[dict]] = {}
    cases_meta = {c["case_id"]: c for c in _load_cases()}
    for r in reports:
        cat = cases_meta.get(r["case_id"], {}).get("category", "unknown")
        groups.setdefault(cat, []).append(r)
    return {cat: summarize(rs) for cat, rs in groups.items()}


def _load_cases() -> list[dict]:
    out = []
    for name in ("cases_eval.jsonl",):
        for line in Path("data", name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(json.loads(line))
    return out


def main() -> None:
    base = load_runs(Path("artifacts/eval_baseline_eval.jsonl"))
    cand = load_runs(Path("artifacts/eval_candidate_eval.jsonl"))

    print("=== OVERALL ===")
    print(json.dumps({"baseline": summarize(base), "candidate": summarize(cand)}, indent=2, ensure_ascii=False))

    print("\n=== BY CATEGORY ===")
    print(json.dumps({"baseline": by_category(base), "candidate": by_category(cand)}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()