import argparse
import json
import sys
from pathlib import Path
import httpx

QUERY = """
query GetSpans($limit: Int!) {
  projects {
    edges {
      node {
        name
        spans(first: $limit, sort: {col: startTime, dir: desc}) {
          edges {
            node {
              id
              name
              context { traceId spanId }
              startTime
              endTime
              attributes
              events { name timestamp attributes }
            }
          }
        }
      }
    }
  }
}
"""


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--phoenix-url", default="http://phoenix:6006")
    p.add_argument("--limit", type=int, default=200)
    args = p.parse_args()

    out_dir = Path("artifacts/traces")
    out_dir.mkdir(parents=True, exist_ok=True)

    r = httpx.post(f"{args.phoenix_url}/graphql", json={"query": QUERY, "variables": {"limit": args.limit}}, timeout=30)
    r.raise_for_status()
    data = r.json()

    if "errors" in data:
        print("GraphQL errors:", data["errors"], file=sys.stderr)
        sys.exit(1)

    traces: dict[str, list[dict]] = {}
    for project in data["data"]["projects"]["edges"]:
        for span in project["node"]["spans"]["edges"]:
            node = span["node"]
            trace_id = node["context"]["traceId"]
            traces.setdefault(trace_id, []).append(node)

    for trace_id, spans in traces.items():
        (out_dir / f"{trace_id}.json").write_text(json.dumps({"trace_id": trace_id, "spans": spans}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Exported {len(traces)} traces to {out_dir}")


if __name__ == "__main__":
    main()