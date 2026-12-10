import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dblookup
import lite
import textclean

REPO = lite.REPO
STORES = REPO / "stores"
BENCH = REPO / "bench"
ID_PATTERN = re.compile(r"[A-Za-z0-9]+(?:_s\d+)?_t\d{2}_i\d+(?:_e\d+|_success)?")
FAILURE_TYPES = ["grasp_miss", "drop", "stall", "timeout", "collision"]
ALL_COMBOS = [f"{s}-{f}" for s in ["S1", "S2", "S3", "S4"] for f in ["F1", "F2", "F3", "F4"]]
RETRIEVE_K = 20
LATENCY_QUERIES = 5
WARM_RUNS = 20


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def rank_key(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def pick_queries(events, per_type):
    chosen = []
    for ft in FAILURE_TYPES:
        pool = sorted((e for e in events if e["split"] == "eval" and e["failure_type"] == ft), key=lambda e: rank_key(e["event_id"]))
        chosen.extend(pool[:per_type])
    queries = []
    for e in chosen:
        base = {"event_id": e["event_id"], "failure_type": e["failure_type"], "target_object": e["target_object"],
                "vec": [*e["rel_pos_obj_minus_eef"], e["gripper_width"]]}
        queries.append({**base, "qtype": "situation", "lang": "en", "text": e["situation_en"]})
        queries.append({**base, "qtype": "situation", "lang": "ko", "text": e["situation_ko"]})
    return queries


def pick_extra_queries(events, episodes, per_type):
    extra = [{**q, "qtype": "recovery", "text": "how did the robot recover after: " + q["text"]}
             for q in pick_queries(events, per_type) if q["lang"] == "en"]
    by_stratum = {}
    for ep in sorted((e for e in episodes if e["split"] == "eval"), key=lambda e: rank_key(e["rollout_id"])):
        outcome = "success" if ep.get("final_success", ep["success"]) else "failure"
        bucket = by_stratum.setdefault((ep["task_id"], outcome), [])
        if len(bucket) < 2:
            bucket.append({"event_id": ep["rollout_id"], "failure_type": "", "target_object": "", "vec": None,
                           "qtype": "outcome", "lang": "en", "task_id": ep["task_id"], "outcome": outcome,
                           "text": f"{ep['task_language']}. final outcome: {outcome}"})
    for bucket in by_stratum.values():
        extra.extend(bucket)
    return extra


def load_keys(schema):
    return {k["memory_id"]: k for k in load_jsonl(STORES / "_keys" / f"{schema}.jsonl")}


def load_sidecar(combo):
    path = STORES / combo / "sidecar.jsonl"
    if not path.exists():
        return {}
    return {r["memory_id"]: [r["rel_x"], r["rel_y"], r["rel_z"], r["gripper_width"]] for r in load_jsonl(path)}


def records_from_results(results, known_ids):
    ordered = []
    seen = set()
    for r in results:
        stem = Path(r.get("source", "")).stem
        ids = [stem] if stem in known_ids else [m for m in ID_PATTERN.findall(r.get("content", "")) if m in known_ids]
        for mid in ids:
            if mid not in seen:
                seen.add(mid)
                ordered.append(mid)
    return ordered


def is_hit(mid, query, keys):
    return [query["failure_type"], query["target_object"]] in keys[mid]["pairs"]


def euclid(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def is_recipe_hit(mid, query, keys):
    return query["failure_type"] in keys[mid].get("recovered_types", [])


def is_outcome_hit(mid, query, keys):
    return keys[mid].get("task_id") == query["task_id"] and keys[mid].get("outcome") == query["outcome"]


def evaluate(query, records, keys, vecs):
    top5 = records[:5]
    if any("utility" in keys[m] for m in records[:RETRIEVE_K]):
        utility = sorted(records[:RETRIEVE_K], key=lambda m: -(keys[m].get("utility") or 0.0))[:5]
    else:
        utility = sorted(records[:RETRIEVE_K], key=lambda m: (not keys[m].get("recovered_types"), keys[m].get("outcome") != "success"))[:5]
    out = {"n_records": len(records), "top5": top5, "top20": records[:RETRIEVE_K], "top5_utility": utility,
           "layers": [keys[m].get("layer") for m in top5],
           "recipe5": any(is_recipe_hit(m, query, keys) for m in top5),
           "recipe5_utility": any(is_recipe_hit(m, query, keys) for m in utility),
           "recovered_share5": sum(bool(keys[m].get("recovered_types")) for m in top5) / 5,
           "recovered_share5_utility": sum(bool(keys[m].get("recovered_types")) for m in utility) / 5}
    if query.get("qtype") == "outcome":
        out["hit5"] = any(is_outcome_hit(m, query, keys) for m in top5)
        return out
    out["hit5"] = any(is_hit(m, query, keys) for m in top5)
    out["hit5_utility"] = any(is_hit(m, query, keys) for m in utility)
    with_vec = [m for m in records[:RETRIEVE_K] if vecs.get(m) is not None]
    if vecs:
        reranked = sorted(with_vec, key=lambda m: euclid(vecs[m], query["vec"]))[:5]
        out["top5_reranked"] = reranked
        out["hit5_reranked"] = any(is_hit(m, query, keys) for m in reranked)
    return out


def percentile(values, q):
    if not values:
        return None
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(q / 100 * len(s)) - 1))
    return s[idx]


def minsync_query(home, text, k=5):
    ws = home / "ws" / ".autorag" / "minsync"
    binary = home / "ws" / ".autorag" / "bin" / "minsync.exe"
    t0 = time.perf_counter()
    p = subprocess.run([str(binary), "query", "--format", "json", "--mode", "hybrid", "-k", str(k), text], cwd=ws,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    dt = time.perf_counter() - t0
    return p.returncode == 0, dt


def minsync_results(home, text, k):
    ws = home / "ws" / ".autorag" / "minsync"
    binary = home / "ws" / ".autorag" / "bin" / "minsync.exe"
    p = subprocess.run([str(binary), "query", "--format", "json", "--mode", "hybrid", "-k", str(k), text], cwd=ws,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        hits = json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "results": []}
    results = [{"source": h["path"][:-3] if h["path"].endswith(".md") else h["path"], "content": h.get("text", ""),
                "score": h.get("score")} for h in hits]
    return {"ok": p.returncode == 0, "results": results}


def cli_agreement(home, queries, keys, n=10):
    same = 0
    checked = [q for q in queries if q["qtype"] == "situation"][:n]
    for q in checked:
        cli, _ = lite.retrieve(home, q["text"], 5)
        direct = minsync_results(home, q["text"], 5)
        same += records_from_results(cli.get("results", []), keys)[:5] == records_from_results(direct["results"], keys)[:5]
    return same / max(1, len(checked))


def measure_latency(home, queries):
    subset = [q["text"] for q in queries if q["lang"] == "en"][:LATENCY_QUERIES]
    _, cold = lite.retrieve(home, subset[0], 5)
    warm = [lite.retrieve(home, subset[i % len(subset)], 5)[1] for i in range(WARM_RUNS)]
    ms_cold_ok, ms_cold = minsync_query(home, subset[0])
    ms_warm = [minsync_query(home, subset[i % len(subset)])[1] for i in range(WARM_RUNS)]
    return {
        "cli_cold_ms": cold * 1000, "cli_p50_ms": percentile(warm, 50) * 1000, "cli_p95_ms": percentile(warm, 95) * 1000,
        "ms_cold_ms": ms_cold * 1000 if ms_cold_ok else None,
        "ms_p50_ms": percentile(ms_warm, 50) * 1000, "ms_p95_ms": percentile(ms_warm, 95) * 1000,
    }


def count_store_docs(combo):
    return sum(1 for _ in (STORES / combo / "docs").iterdir())


def parse_counts(log):
    m = re.search(r"scanned=(\d+) written=(\d+)", log)
    s = re.search(r"synced=(\d+)", log)
    return (int(m.group(1)) if m else None, int(m.group(2)) if m else None, int(s.group(1)) if s else None)


def layer_share(details):
    counts = {}
    total = 0
    for d in details:
        for layer in d["layers"]:
            counts[layer] = counts.get(layer, 0) + 1
            total += 1
    return " ".join(f"{k}:{v / max(1, total):.2f}" for k, v in sorted(counts.items(), key=lambda kv: str(kv[0])))


def run_combo(combo, queries, workers, reuse, db_path):
    schema = combo.split("-")[0]
    keys = load_keys(schema)
    vecs = load_sidecar(combo) if schema == "S3" else {m: k["vec"] for m, k in keys.items() if k.get("vec")}
    home = lite.HOMES / combo
    row = {"combo": combo, "schema": schema, "form": combo.split("-")[1], "records": len(keys),
           "files": count_store_docs(combo), "store_mb": lite.dir_size(STORES / combo) / 1e6}
    if reuse and (home / "ws" / ".autorag" / "refresh-complete.json").exists():
        progress = json.loads((home / "ws" / ".autorag" / "refresh-progress.json").read_text(encoding="utf-8"))
        start = datetime.fromisoformat(progress["startedAt"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(progress["updatedAt"].replace("Z", "+00:00"))
        row["index_s"] = (end - start).total_seconds()
        row["refresh_ok"] = progress["state"] == "success"
        counts = progress.get("parsedCounts", {})
        log = f"scanned={counts.get('scanned')} written={counts.get('written')} synced={progress.get('minsync', {}).get('synced')}"
    else:
        home = lite.fresh_home(combo, STORES / combo / "docs")
        ok, dt, log = lite.refresh(home)
        row["index_s"] = dt
        row["refresh_ok"] = ok
    row["scanned"], row["written"], row["synced"] = parse_counts(log)
    row["home_mb"] = lite.dir_size(home) / 1e6
    if row["scanned"] == 0:
        row["status"] = "색인 안 됨"
        return row, []
    row.update(measure_latency(home, queries))
    row["cli_agreement_top5"] = cli_agreement(home, queries, keys)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fetched = list(pool.map(lambda q: minsync_results(home, q["text"], RETRIEVE_K), queries))
    details = []
    for q, data in zip(queries, fetched):
        records = records_from_results(data.get("results", []), keys)
        ev = evaluate(q, records, keys, vecs)
        details.append({**{k: q[k] for k in ("event_id", "qtype", "lang", "failure_type", "target_object", "text")},
                        "ok": data.get("ok", False), "n_results": len(data.get("results", [])), **ev})
    all_details = details
    for qtype in ("recovery", "outcome"):
        sub = [d for d in all_details if d["qtype"] == qtype]
        if sub:
            row[f"{qtype}_queries"] = len(sub)
            row[f"{qtype}_recipe5" if qtype == "recovery" else "outcome_hit5"] = sum(
                d["recipe5"] if qtype == "recovery" else d["hit5"] for d in sub) / len(sub)
            row[f"layers_{qtype}"] = layer_share(sub)
    details = [d for d in all_details if d["qtype"] == "situation"]
    row["layers_situation"] = layer_share(details)
    if db_path and Path(db_path).exists():
        row.update(dblookup.lookup_stats(db_path, [d["top5"] for d in details]))
        if row.get("db_p50_ms") is not None:
            row["total_p50_ms"] = row["ms_p50_ms"] + row["db_p50_ms"]
    n = len(details)
    row["queries"] = n
    row["errors"] = sum(1 for d in details if not d["ok"])
    row["hit5"] = sum(d["hit5"] for d in details) / n
    row["hit5_en"] = sum(d["hit5"] for d in details if d["lang"] == "en") / max(1, n // 2)
    row["hit5_ko"] = sum(d["hit5"] for d in details if d["lang"] == "ko") / max(1, n // 2)
    row["recipe5"] = sum(d["recipe5"] for d in details) / n
    row["recipe5_utility"] = sum(d["recipe5_utility"] for d in details) / n
    row["hit5_utility"] = sum(d.get("hit5_utility", False) for d in details) / n
    row["recovered_share5"] = sum(d["recovered_share5"] for d in details) / n
    row["recovered_share5_utility"] = sum(d["recovered_share5_utility"] for d in details) / n
    all_pairs = {tuple(p) for k in keys.values() for p in k["pairs"]}
    row["answerable"] = sum((d["failure_type"], d["target_object"]) in all_pairs for d in details) / n
    if vecs:
        row["hit5_reranked"] = sum(d.get("hit5_reranked", False) for d in details) / n
    row["records_per_result"] = sum(d["n_records"] for d in details) / max(1, sum(d["n_results"] for d in details))
    row["status"] = "레코드 단위" if row["records_per_result"] <= 1.01 else "파일·청크 단위(레코드 여러 개)"
    return row, all_details


COLUMNS = ["combo", "status", "records", "files", "scanned", "index_s", "store_mb", "home_mb", "cli_cold_ms", "cli_p50_ms",
           "cli_p95_ms", "ms_cold_ms", "ms_p50_ms", "ms_p95_ms", "queries", "errors", "hit5", "hit5_en", "hit5_ko",
           "hit5_reranked", "recipe5", "answerable", "records_per_result", "recovery_recipe5", "outcome_hit5",
           "layers_situation", "layers_recovery", "layers_outcome", "cli_agreement_top5", "recipe5_utility", "hit5_utility", "recovered_share5", "recovered_share5_utility", "db_p50_ms", "db_p95_ms", "total_p50_ms", "db_steps_reached"]


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3f}" if v < 10 else f"{v:.0f}"
    return str(v)


def write_outputs(rows, label, meta, out_dir):
    out_csv = out_dir / "results.csv"
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["label"] + COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({"label": label, **{k: fmt(r.get(k)) for k in COLUMNS}})
    lines = [f"# 벤치 결과 ({label})", "", json.dumps(meta, ensure_ascii=False), "",
             "| combo | 상태 | 문서 | 색인 s | 스토어 MB | 홈 MB | CLI 콜드 ms | CLI p50 ms | CLI p95 ms | minsync p50 ms | minsync p95 ms | hit@5 | hit@5 en/ko | hit@5 재정렬 | 복구 적중@5 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| " + " | ".join([
            r["combo"], r.get("status", ""), fmt(r.get("records")), fmt(r.get("index_s")), fmt(r.get("store_mb")), fmt(r.get("home_mb")),
            fmt(r.get("cli_cold_ms")), fmt(r.get("cli_p50_ms")), fmt(r.get("cli_p95_ms")), fmt(r.get("ms_p50_ms")), fmt(r.get("ms_p95_ms")),
            fmt(r.get("hit5")), f"{fmt(r.get('hit5_en'))}/{fmt(r.get('hit5_ko'))}" if r.get("hit5") is not None else "",
            fmt(r.get("hit5_reranked")), fmt(r.get("recipe5"))]) + " |")
    extra = [r for r in rows if r.get("outcome_hit5") is not None or r.get("db_p50_ms") is not None]
    if extra:
        lines += ["", "| combo | 상황 hit@5 | 복구질의 복구적중@5 | 결과질의 hit@5 | 상위5 층(상황) | 상위5 층(복구) | 상위5 층(결과) | DB p50 ms | minsync+DB p50 ms | 스텝 도달 |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in extra:
            lines.append("| " + " | ".join([r["combo"], fmt(r.get("hit5")), fmt(r.get("recovery_recipe5")), fmt(r.get("outcome_hit5")),
                                              r.get("layers_situation", ""), r.get("layers_recovery", ""), r.get("layers_outcome", ""),
                                              fmt(r.get("db_p50_ms")), fmt(r.get("total_p50_ms")), fmt(r.get("db_steps_reached"))]) + " |")
    (out_dir / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(REPO / "data"))
    ap.add_argument("--combos", default=",".join(ALL_COMBOS))
    ap.add_argument("--per-type", type=int, default=12)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--label", default="real")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--extra-queries", action="store_true")
    ap.add_argument("--db", default="")
    ap.add_argument("--run", default=".")
    args = ap.parse_args()
    events = [textclean.drop_clock_fields(e) for e in load_jsonl(Path(args.data) / "events.jsonl")]
    queries = pick_queries(events, args.per_type)
    if args.extra_queries:
        queries += pick_extra_queries(events, load_jsonl(Path(args.data) / "episodes.jsonl"), args.per_type)
    out_dir = BENCH / args.run
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "queries.json").write_text(json.dumps(queries, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = []
    prev = out_dir / "results_partial.json"
    for combo in args.combos.split(","):
        t0 = time.time()
        row, details = run_combo(combo, queries, args.workers, args.reuse, args.db)
        row["wall_s"] = time.time() - t0
        rows.append(row)
        (raw_dir / f"{combo}.json").write_text(json.dumps({"row": row, "details": details}, ensure_ascii=False, indent=1), encoding="utf-8")
        prev.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(combo, json.dumps({k: fmt(v) for k, v in row.items()}, ensure_ascii=False), flush=True)
    meta = {"label": args.label, "queries": len(queries), "per_type": args.per_type, "retrieve_k": RETRIEVE_K,
            "latency": f"cold 1 + warm {WARM_RUNS} over {LATENCY_QUERIES} fixed en queries, sequential",
            "hit_queries": "minsync query --mode hybrid -k 20 direct, parallel", "hit_queries_parallel_workers": args.workers,
            "cli_agreement": "first 10 situation queries, CLI retrieve top5 == minsync top5"}
    write_outputs(rows, args.label, meta, out_dir)


if __name__ == "__main__":
    main()
