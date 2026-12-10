import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lite
import make_probe

QUERIES = [
    ("cream cheese slipped out of gripper", "FAKE-002"),
    ("gripper closed but can did not lift", "FAKE-001"),
    ("버터 상자를 밀어냄", "FAKE-004"),
]


def summarize(result):
    meta = result.get("metadata", {})
    return {
        "source": Path(result.get("source", "")).name,
        "score": round(result.get("score", 0), 3),
        "lines": f"{meta.get('lineNumber')}-{meta.get('lineEnd')}",
        "chunks_in_source": meta.get("sourceChunkCount"),
        "content_head": result.get("content", "")[:160].replace("\n", " | "),
    }


def main():
    probe_root = lite.REPO / "stores" / "_probe"
    make_probe.main(probe_root)
    report = {}
    for form in ["F1", "F2", "F3", "F4"]:
        home = lite.fresh_home(f"_probe-{form}", probe_root / form)
        ok, dt, log = lite.refresh(home)
        entry = {"refresh_ok": ok, "refresh_s": round(dt, 2), "refresh_log": log.strip()[-400:], "queries": []}
        for q, expect in QUERIES:
            data, qdt = lite.retrieve(home, q)
            results = data.get("results", [])
            entry["queries"].append({
                "query": q, "expect": expect, "latency_s": round(qdt, 2),
                "n_results": len(results),
                "distinct_sources": len({r.get("source") for r in results}),
                "top1_has_expect": bool(results) and expect in results[0].get("content", ""),
                "results": [summarize(r) for r in results],
            })
        report[form] = entry
    out = lite.REPO / "bench" / "probe_formats.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for form, e in report.items():
        print(form, "refresh", e["refresh_ok"], e["refresh_s"], "s")
        for q in e["queries"]:
            print("  ", q["query"], "| n", q["n_results"], "| sources", q["distinct_sources"], "| top1 ok", q["top1_has_expect"], "|", q["latency_s"], "s")
            for r in q["results"]:
                print("      ", r)


if __name__ == "__main__":
    main()
