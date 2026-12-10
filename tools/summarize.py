import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench

TRAIN_HOPS = {
    "S1": "3 (롤아웃 → recoveries 검색 → recovery_steps)",
    "S2": "2 (사건 → recovery_id → recovery_steps)",
    "S3": "2 (사건 → recovery_id → recovery_steps)",
    "S4": "1 (recovery_id → recovery_steps)",
    "S5short": "2, SQL 1회 조인",
    "S5medium": "2, SQL 1회 조인",
    "S5long": "2, SQL 1회 조인",
    "S6": "층에 따라 1~3",
    "S7": "1 (recovery_id → recovery_steps)",
    "S8": "사건 카드 SQL 조인 1회, 복구 카드 1",
    "S8ko": "사건 카드 SQL 조인 1회, 복구 카드 1",
}


def random_baseline(details, keys, seed=0):
    rng = random.Random(seed)
    ids = sorted(keys)
    recipe = share = hit = 0
    situation = [d for d in details if d["qtype"] == "situation"]
    for d in situation:
        pick = rng.sample(ids, min(5, len(ids)))
        q = {"failure_type": d["failure_type"], "target_object": d["target_object"]}
        recipe += any(bench.is_recipe_hit(m, q, keys) for m in pick)
        hit += any(bench.is_hit(m, q, keys) for m in pick)
        share += sum(bool(keys[m].get("recovered_types")) for m in pick) / 5
    n = max(1, len(situation))
    return {"random_hit5": hit / n, "random_recipe5": recipe / n, "random_recovered_share5": share / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="run2")
    args = ap.parse_args()
    rows = []
    paths = sorted((bench.BENCH / args.run / "raw").glob("S*.json"))
    extra_dir = bench.BENCH / f"{args.run}f" / "raw"
    if extra_dir.exists():
        paths += sorted(extra_dir.glob("S*.json"))
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        row, details = payload["row"], payload["details"]
        schema = row["combo"].split("-")[0]
        if details:
            row.update(random_baseline(details, bench.load_keys(schema)))
        row["train_hops"] = TRAIN_HOPS.get(schema, "")
        rows.append(row)
    order = {c: i for i, c in enumerate(["S1", "S2", "S3", "S4", "S5short", "S5medium", "S5long", "S6", "S7", "S8", "S8ko"])}
    rows.sort(key=lambda r: (order.get(r["combo"].split("-")[0], 99), r["combo"]))
    f = bench.fmt
    out = ["| combo | 상태 | 문서 | 색인 s | 스토어 MB | 홈 MB | CLI 콜드 ms | CLI p50 ms | CLI p95 ms | minsync p50 ms | minsync p95 ms | DB p50 ms | hit@5 (en/ko) | hit@5 재정렬 | 복구적중@5 | 정답 있음 | CLI 일치 | 학습 스텝까지 조회 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        hit = f"{f(r.get('hit5'))} ({f(r.get('hit5_en'))}/{f(r.get('hit5_ko'))})" if r.get("hit5") is not None else ""
        out.append("| " + " | ".join([r["combo"], r.get("status", ""), f(r.get("records")), f(r.get("index_s")), f(r.get("store_mb")),
                                       f(r.get("home_mb")), f(r.get("cli_cold_ms")), f(r.get("cli_p50_ms")), f(r.get("cli_p95_ms")),
                                       f(r.get("ms_p50_ms")), f(r.get("ms_p95_ms")), f(r.get("db_p50_ms")), hit, f(r.get("hit5_reranked")),
                                       f(r.get("recipe5")), f(r.get("answerable")), f(r.get("cli_agreement_top5")), r["train_hops"]]) + " |")
    out += ["", "| combo | 복구카드 비율: 유사도 상위5 | 효용 재정렬 상위5 | 무작위 5 | 복구적중@5: 유사도 | 효용 | 무작위 | 복구질의 복구적중@5 | 결과질의 hit@5 | 상위5 층(상황) | 상위5 층(복구) | 상위5 층(결과) |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.get("hit5") is None:
            continue
        out.append("| " + " | ".join([r["combo"], f(r.get("recovered_share5")), f(r.get("recovered_share5_utility")), f(r.get("random_recovered_share5")),
                                       f(r.get("recipe5")), f(r.get("recipe5_utility")), f(r.get("random_recipe5")),
                                       f(r.get("recovery_recipe5")), f(r.get("outcome_hit5")), r.get("layers_situation", ""),
                                       r.get("layers_recovery", ""), r.get("layers_outcome", "")]) + " |")
    bench.write_outputs(rows, "real", {"run": args.run, "see": f"bench/{args.run}/summary.md"}, bench.BENCH)
    target = bench.BENCH / args.run / "summary.md"
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    (bench.BENCH / args.run / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
