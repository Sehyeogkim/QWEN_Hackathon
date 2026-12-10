import json
import math
import random
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DB = DATA / "memory.sqlite"


@dataclass(frozen=True)
class UtilityTh:
    near: float = 0.03
    far: float = 0.08
    min_group: int = 8
    shrink: float = 5.0
    w_recover: float = 0.6
    w_final: float = 0.3
    w_speed: float = 0.1
    speed_cap_s: float = 10.0
    w_own: float = 0.5
    lesson_min_n: int = 3
    seed: int = 0
    outcome_only_share: float = 0.05


TH = UtilityTh()
LEVELS = ("L1", "L2", "L3", "L4")
AXIS_WORDS = {(0, 1): "ahead", (0, -1): "behind", (1, 1): "left", (1, -1): "right", (2, 1): "above", (2, -1): "below"}
AXIS_KO = {"ahead": "앞", "behind": "뒤", "left": "왼쪽", "right": "오른쪽", "above": "위", "below": "아래"}
DIST_KO = {"near": "3cm 안", "mid": "3~8cm", "far": "8cm 넘게"}
METHOD_KO = {
    "regrasp": "같은 자리에서 다시 잡기",
    "reapproach": "다시 다가가 잡기",
    "reposition_object": "물체를 옮긴 뒤 잡기",
    "retreat_and_retry": "위로 물러났다가 재시도",
    "push_correct": "밀어서 목표 맞추기",
    "other": "기타",
}
TYPE_KO = {"grasp_miss": "잡기 실패", "drop": "놓침", "stall": "정체", "collision": "충돌"}


def rel_bin(rel):
    axis = max(range(3), key=lambda i: abs(rel[i]))
    word = AXIS_WORDS[(axis, 1 if rel[axis] >= 0 else -1)]
    d = math.sqrt(sum(v * v for v in rel))
    dist = "near" if d < TH.near else ("mid" if d < TH.far else "far")
    return f"{word}_{dist}"


def keys_for(r):
    rb = rel_bin(r["rel_pos_before"])
    t, f, o = r["task_id"], r["failure_type"], r["target_object"]
    return {
        "L1": f"t{t:02d}|{f}|{o}|{rb}",
        "L2": f"t{t:02d}|{f}|{o}",
        "L3": f"{f}|{o}",
        "L4": f"{f}",
    }


def speed_score(sec):
    if sec is None:
        return 0.0
    return max(0.0, 1.0 - min(sec, TH.speed_cap_s) / TH.speed_cap_s)


class Group:
    __slots__ = ("n", "rec", "fin", "sec")

    def __init__(self):
        self.n = 0
        self.rec = 0
        self.fin = 0
        self.sec = []

    def add(self, r):
        self.n += 1
        if r["recovered"]:
            self.rec += 1
            self.sec.append(r["seconds_to_recover"] or 0.0)
            if r["outcome_after"]:
                self.fin += 1


def shrunk(k, n, prior):
    return (k + TH.shrink * prior) / (n + TH.shrink)


def fit(memory):
    sit = {lv: defaultdict(Group) for lv in LEVELS}
    sm = {lv: defaultdict(Group) for lv in LEVELS}
    glob = Group()
    glob_m = defaultdict(Group)
    for r in memory:
        glob.add(r)
        glob_m[r["method"]].add(r)
        for lv, k in keys_for(r).items():
            sit[lv][k].add(r)
            sm[lv][(k, r["method"])].add(r)
    return sit, sm, glob, glob_m


def rates(sit, sm, glob, glob_m):
    g_rec = glob.rec / glob.n
    g_fin = glob.fin / glob.n
    sit_rate = {}
    sm_rate = {}
    for lv in reversed(LEVELS):
        for k, g in sit[lv].items():
            parent = None if lv == "L4" else sit_rate.get((LEVELS[LEVELS.index(lv) + 1], parent_key(k, lv)))
            p_rec, p_fin = (g_rec, g_fin) if parent is None else (parent["rec"], parent["fin"])
            sit_rate[(lv, k)] = {"rec": shrunk(g.rec, g.n, p_rec), "fin": shrunk(g.fin, g.n, p_fin)}
        for (k, m), g in sm[lv].items():
            if lv == "L4":
                gm = glob_m[m]
                p_rec = shrunk(gm.rec, gm.n, g_rec)
                p_fin = shrunk(gm.fin, gm.n, g_fin)
            else:
                pr = sm_rate[(LEVELS[LEVELS.index(lv) + 1], parent_key(k, lv), m)]
                p_rec, p_fin = pr["rec"], pr["fin"]
            rec = shrunk(g.rec, g.n, p_rec)
            fin = shrunk(g.fin, g.n, p_fin)
            spd = speed_score(sum(g.sec) / len(g.sec)) if g.sec else 0.0
            sm_rate[(lv, k, m)] = {
                "rec": rec,
                "fin": fin,
                "spd": spd,
                "u": TH.w_recover * rec + TH.w_final * fin + TH.w_speed * spd,
            }
    return sit_rate, sm_rate


def parent_key(k, lv):
    parts = k.split("|")
    if lv == "L1":
        return "|".join(parts[:3])
    if lv == "L2":
        return "|".join(parts[1:3])
    return parts[0]


def pick_level(r, sit):
    ks = keys_for(r)
    for lv in LEVELS:
        g = sit[lv].get(ks[lv])
        if g is not None and g.n >= TH.min_group:
            return lv, ks[lv]
    return "L4", ks["L4"]


def method_utility(r, lv, k, sm_rate):
    hit = sm_rate.get((lv, k, r["method"]))
    if hit is not None:
        return hit
    for lv2 in LEVELS[LEVELS.index(lv) + 1:]:
        k2 = keys_for(r)[lv2]
        hit = sm_rate.get((lv2, k2, r["method"]))
        if hit is not None:
            return hit
    return {"rec": 0.0, "fin": 0.0, "spd": 0.0, "u": 0.0}


def own_score(r):
    if not r["recovered"]:
        return 0.0
    return 0.7 + 0.2 * (1.0 if r["outcome_after"] else 0.0) + 0.1 * speed_score(r["seconds_to_recover"])


def dist3(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def describe_key(lv, k):
    parts = k.split("|")
    if lv == "L1":
        t, f, o, rb = parts
        word, dist = rb.split("_")
        return f"task {t[1:]}, {f} on {o}, object {word} of gripper ({dist})", f"태스크 {int(t[1:])}, {o} {TYPE_KO.get(f, f)}, 물체가 그리퍼 {AXIS_KO[word]} {DIST_KO[dist]}"
    if lv == "L2":
        t, f, o = parts
        return f"task {t[1:]}, {f} on {o}", f"태스크 {int(t[1:])}, {o} {TYPE_KO.get(f, f)}"
    if lv == "L3":
        f, o = parts
        return f"{f} on {o} (any task)", f"{o} {TYPE_KO.get(f, f)}(태스크 무관)"
    return f"{parts[0]} (any object)", f"{TYPE_KO.get(parts[0], parts[0])}(물체 무관)"


def build_pairs(cards):
    by_sit = defaultdict(list)
    for c in cards:
        by_sit[(c["level"], c["situation_key"])].append(c)
    pairs = []
    seen = set()
    for (lv, k), cs in by_sit.items():
        succ = sorted((c for c in cs if c["recovered"]), key=lambda c: -c["utility"])
        fail = [c for c in cs if not c["recovered"]]
        if not succ or not fail:
            continue
        used = defaultdict(int)
        for s in succ:
            cand = [f for f in fail if f["rollout_id"] != s["rollout_id"]]
            if not cand:
                continue
            f = min(cand, key=lambda f: (used[f["recovery_id"]], dist3(f["rel_pos_before"], s["rel_pos_before"])))
            same = s["method"] == f["method"]
            sig = (k, s["action_story_en"], f["action_story_en"])
            if sig in seen:
                continue
            seen.add(sig)
            used[f["recovery_id"]] += 1
            en_s, ko_s = describe_key(lv, k)
            if same:
                diff_en = f"both tried {s['method']}; success re-closed {fmt_rel(s['rel_pos_at_regrasp'])} from the object, failure {f['attempts']} tries without lifting"
                diff_ko = f"둘 다 {METHOD_KO[s['method']]}; 성공은 물체와 {fmt_rel(s['rel_pos_at_regrasp'])} 떨어져 다시 닫음, 실패는 {f['attempts']}번 시도에도 못 들어 올림"
            else:
                diff_en = f"success used {s['method']}, failure used {f['method']}"
                diff_ko = f"성공은 {METHOD_KO[s['method']]}, 실패는 {METHOD_KO[f['method']]}"
            pairs.append({
                "pair_id": f"P{len(pairs):05d}",
                "situation_key": k,
                "level": lv,
                "success_recovery_id": s["recovery_id"],
                "failure_recovery_id": f["recovery_id"],
                "same_method": same,
                "rel_distance": round(dist3(f["rel_pos_before"], s["rel_pos_before"]), 4),
                "success_utility": s["utility"],
                "failure_utility": f["utility"],
                "text_en": f"Situation: {en_s}. DO: {s['action_story_en']}. AVOID: {f['action_story_en']}. Difference: {diff_en}.",
                "text_ko": f"상황: {ko_s}. 따라 할 것: {s['action_story_ko']}. 피할 것: {f['action_story_ko']}. 차이: {diff_ko}.",
            })
    return pairs


def fmt_rel(rel):
    if not rel:
        return "?"
    return f"{math.sqrt(sum(v * v for v in rel)) * 100:.1f}cm"


def outcome_only_methods(glob_m):
    return {m for m, g in glob_m.items() if g.n - g.rec < TH.outcome_only_share * g.n}


def build_lessons(sit, sm, sm_rate, sit_rate, outcome_only):
    lessons = []
    for lv in LEVELS:
        by_k = defaultdict(list)
        for (k, m), g in sm[lv].items():
            if g.n >= TH.lesson_min_n:
                by_k[k].append((m, g, sm_rate[(lv, k, m)]))
        for k, rows in by_k.items():
            if sit[lv][k].n < TH.min_group:
                continue
            rows.sort(key=lambda x: -x[2]["u"])
            en_s, ko_s = describe_key(lv, k)
            stats_en = "; ".join(f"{m} recovered {g.rec}/{g.n}, finished task {g.fin}/{g.n}" for m, g, _ in rows)
            stats_ko = "; ".join(f"{METHOD_KO[m]}{'(성공 때만 붙는 라벨)' if m in outcome_only else ''} {g.n}번 중 {g.rec}번 회복, 그중 {g.fin}번 최종 성공" for m, g, _ in rows)
            choosable = [x for x in rows if x[0] not in outcome_only] or rows
            best_m, best_g, best_r = choosable[0]
            worst = choosable[-1] if len(choosable) > 1 else None
            advice_en = f"prefer {best_m} (utility {best_r['u']:.2f})"
            advice_ko = f"{METHOD_KO[best_m]} 우선(효용 {best_r['u']:.2f})"
            if sit[lv][k].rec == 0:
                advice_en = "no recorded recovery in this situation; escalate to a code skill or replanning"
                advice_ko = "이 상황에서 기록된 회복이 없음, 코드 스킬이나 재계획으로 넘김"
            elif worst is not None and worst[2]["u"] < best_r["u"]:
                advice_en += f", avoid {worst[0]} (utility {worst[2]['u']:.2f})"
                advice_ko += f", {METHOD_KO[worst[0]]}는 피함(효용 {worst[2]['u']:.2f})"
            g = sit[lv][k]
            lessons.append({
                "lesson_id": f"{lv}:{k}",
                "situation_key": k,
                "level": lv,
                "n_attempts": g.n,
                "n_recovered": g.rec,
                "n_final_success": g.fin,
                "situation_recovery_rate": round(sit_rate[(lv, k)]["rec"], 4),
                "best_method": best_m,
                "best_method_utility": round(best_r["u"], 4),
                "methods": [{"method": m, "outcome_only_label": m in outcome_only, "n": gg.n, "recovered": gg.rec, "final_success": gg.fin, "utility": round(rr["u"], 4)} for m, gg, rr in rows],
                "text_en": f"Lesson for {en_s}: {stats_en}. Advice: {advice_en}.",
                "text_ko": f"교훈({ko_s}): {stats_ko}. 권고: {advice_ko}.",
            })
    return lessons


def auc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for t in range(i, j + 1):
            ranks[order[t]] = (i + j) / 2 + 1
        i = j + 1
    rp = sum(ranks[i] for i, l in enumerate(labels) if l)
    return (rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))


def brier(p, y):
    return sum((a - (1.0 if b else 0.0)) ** 2 for a, b in zip(p, y)) / len(p)


def heldout(eval_rs, sit, sm_rate, glob, glob_m, outcome_only):
    y = [bool(r["recovered"]) for r in eval_rs]
    p_util, p_type, p_glob = [], [], []
    best_hit, best_rec, other_rec = 0, [], []
    g_rec = glob.rec / glob.n
    type_rate = dict(sit["L4"])
    for r in eval_rs:
        lv, k = pick_level(r, sit)
        p_util.append(method_utility(r, lv, k, sm_rate)["rec"])
        tg = type_rate.get(r["failure_type"])
        p_type.append(tg.rec / tg.n if tg else g_rec)
        gm = glob_m.get(r["method"])
        p_glob.append(gm.rec / gm.n if gm else g_rec)
        cands = [(m, v["u"]) for (lv2, k2, m), v in sm_rate.items() if lv2 == lv and k2 == k and m not in outcome_only]
        if cands:
            best = max(cands, key=lambda x: x[1])[0]
            (best_rec if r["method"] == best else other_rec).append(bool(r["recovered"]))
            best_hit += r["method"] == best
    return {
        "n_eval_attempts": len(eval_rs),
        "eval_recovery_rate": round(sum(y) / len(y), 4),
        "auc_situation_method_utility": round(auc(p_util, y), 4),
        "auc_failure_type_rate": round(auc(p_type, y), 4),
        "auc_method_rate_only": round(auc(p_glob, y), 4),
        "brier_situation_method": round(brier(p_util, y), 4),
        "brier_failure_type_rate": round(brier(p_type, y), 4),
        "eval_attempts_using_best_method": len(best_rec),
        "eval_recovery_rate_best_method": round(sum(best_rec) / max(len(best_rec), 1), 4),
        "eval_recovery_rate_other_methods": round(sum(other_rec) / max(len(other_rec), 1), 4),
    }


def offline_retrieval(cards, eval_rs, sit):
    rng = random.Random(TH.seed)
    by_l2 = defaultdict(list)
    by_l4 = defaultdict(list)
    for c in cards:
        ks = keys_for(c)
        by_l2[ks["L2"]].append(c)
        by_l4[ks["L4"]].append(c)
    res = {"similarity": [], "utility_rerank": [], "random": []}
    final = {"similarity": [], "utility_rerank": [], "random": []}
    for r in eval_rs:
        ks = keys_for(r)
        pool = by_l2.get(ks["L2"]) or by_l4.get(ks["L4"], [])
        if len(pool) < 5:
            continue
        sim = sorted(pool, key=lambda c: dist3(c["rel_pos_before"], r["rel_pos_before"]))
        top20 = sim[:20]
        picks = {
            "similarity": sim[:5],
            "utility_rerank": sorted(top20, key=lambda c: -c["utility"])[:5],
            "random": rng.sample(pool, 5),
        }
        for name, cs in picks.items():
            res[name].append(sum(c["recovered"] for c in cs) / 5)
            final[name].append(sum(bool(c["recovered"] and c["outcome_after"]) for c in cs) / 5)
    return {
        "n_queries": len(res["similarity"]),
        "pool": "같은 (task, failure_type, target_object) memory 카드, 없으면 같은 failure_type",
        "similarity": "rel_pos_before 유클리드 거리 상위 5",
        "utility_rerank": "거리 상위 20을 utility로 재정렬한 상위 5",
        "recovered_card_ratio": {k: round(sum(v) / len(v), 4) for k, v in res.items()},
        "recovered_and_final_success_ratio": {k: round(sum(v) / len(v), 4) for k, v in final.items()},
    }


SCHEMA = """
DROP TABLE IF EXISTS situations;
DROP TABLE IF EXISTS situation_methods;
DROP TABLE IF EXISTS card_utility;
DROP TABLE IF EXISTS contrast_pairs;
DROP TABLE IF EXISTS lessons;
CREATE TABLE situations (
  level TEXT, situation_key TEXT, n_attempts INTEGER, n_recovered INTEGER, n_final_success INTEGER,
  recovery_rate_raw REAL, recovery_rate_shrunk REAL, final_given_recovered_shrunk REAL,
  PRIMARY KEY (level, situation_key)
);
CREATE TABLE situation_methods (
  level TEXT, situation_key TEXT, method TEXT, n INTEGER, n_recovered INTEGER, n_final_success INTEGER,
  mean_seconds_to_recover REAL, recovery_rate_shrunk REAL, final_given_recovered_shrunk REAL,
  speed_score REAL, utility REAL,
  PRIMARY KEY (level, situation_key, method)
);
CREATE TABLE card_utility (
  recovery_id TEXT PRIMARY KEY REFERENCES recoveries(recovery_id), split TEXT, level TEXT, situation_key TEXT,
  rel_bin TEXT, method TEXT, recovered INTEGER, own_score REAL, method_utility REAL, utility REAL,
  utility_rank_in_situation INTEGER, memory_side TEXT
);
CREATE TABLE contrast_pairs (
  pair_id TEXT PRIMARY KEY, level TEXT, situation_key TEXT, success_recovery_id TEXT, failure_recovery_id TEXT,
  same_method INTEGER, rel_distance REAL, success_utility REAL, failure_utility REAL, text_en TEXT, text_ko TEXT
);
CREATE TABLE lessons (
  lesson_id TEXT PRIMARY KEY, level TEXT, situation_key TEXT, n_attempts INTEGER, n_recovered INTEGER,
  n_final_success INTEGER, situation_recovery_rate REAL, best_method TEXT, best_method_utility REAL,
  methods_json TEXT, text_en TEXT, text_ko TEXT
);
CREATE INDEX idx_cu_sit ON card_utility(level, situation_key, utility);
CREATE INDEX idx_cu_split ON card_utility(split, recovered);
CREATE INDEX idx_cp_sit ON contrast_pairs(situation_key);
CREATE INDEX idx_ls_sit ON lessons(situation_key);
"""


def main():
    t0 = time.time()
    rs = [json.loads(l) for l in open(DATA / "recoveries.jsonl", encoding="utf-8")]
    memory = [r for r in rs if r["split"] == "memory"]
    eval_rs = [r for r in rs if r["split"] == "eval"]
    sit, sm, glob, glob_m = fit(memory)
    sit_rate, sm_rate = rates(sit, sm, glob, glob_m)

    cards = []
    for r in memory:
        lv, k = pick_level(r, sit)
        mu = method_utility(r, lv, k, sm_rate)
        own = own_score(r)
        c = dict(r)
        c.update({
            "level": lv,
            "situation_key": k,
            "rel_bin": rel_bin(r["rel_pos_before"]),
            "own_score": round(own, 4),
            "method_utility": round(mu["u"], 4),
            "utility": round(TH.w_own * own + (1 - TH.w_own) * mu["u"], 4),
            "memory_side": "success" if r["recovered"] else "failure",
        })
        cards.append(c)
    by_sit = defaultdict(list)
    for c in cards:
        by_sit[(c["level"], c["situation_key"])].append(c)
    for cs in by_sit.values():
        for i, c in enumerate(sorted(cs, key=lambda c: -c["utility"]), 1):
            c["utility_rank_in_situation"] = i

    pairs = build_pairs(cards)
    outcome_only = outcome_only_methods(glob_m)
    lessons = build_lessons(sit, sm, sm_rate, sit_rate, outcome_only)
    held = heldout(eval_rs, sit, sm_rate, glob, glob_m, outcome_only)
    retr = offline_retrieval(cards, eval_rs, sit)

    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO situations VALUES (?,?,?,?,?,?,?,?)",
        [(lv, k, g.n, g.rec, g.fin, g.rec / g.n, sit_rate[(lv, k)]["rec"], sit_rate[(lv, k)]["fin"])
         for lv in LEVELS for k, g in sit[lv].items()],
    )
    con.executemany(
        "INSERT INTO situation_methods VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(lv, k, m, g.n, g.rec, g.fin, (sum(g.sec) / len(g.sec)) if g.sec else None,
          sm_rate[(lv, k, m)]["rec"], sm_rate[(lv, k, m)]["fin"], sm_rate[(lv, k, m)]["spd"], sm_rate[(lv, k, m)]["u"])
         for lv in LEVELS for (k, m), g in sm[lv].items()],
    )
    con.executemany(
        "INSERT INTO card_utility VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(c["recovery_id"], c["split"], c["level"], c["situation_key"], c["rel_bin"], c["method"], int(c["recovered"]),
          c["own_score"], c["method_utility"], c["utility"], c["utility_rank_in_situation"], c["memory_side"]) for c in cards],
    )
    con.executemany(
        "INSERT INTO contrast_pairs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(p["pair_id"], p["level"], p["situation_key"], p["success_recovery_id"], p["failure_recovery_id"], int(p["same_method"]),
          p["rel_distance"], p["success_utility"], p["failure_utility"], p["text_en"], p["text_ko"]) for p in pairs],
    )
    con.executemany(
        "INSERT INTO lessons VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(l["lesson_id"], l["level"], l["situation_key"], l["n_attempts"], l["n_recovered"], l["n_final_success"],
          l["situation_recovery_rate"], l["best_method"], l["best_method_utility"], json.dumps(l["methods"], ensure_ascii=False),
          l["text_en"], l["text_ko"]) for l in lessons],
    )
    con.commit()

    q0 = time.perf_counter()
    k = cards[0]["situation_key"]
    con.execute("SELECT recovery_id FROM card_utility WHERE level=? AND situation_key=? ORDER BY utility DESC LIMIT 5", (cards[0]["level"], k)).fetchall()
    con.execute("SELECT text_ko FROM lessons WHERE situation_key=?", (k,)).fetchall()
    con.execute("SELECT text_ko FROM contrast_pairs WHERE situation_key=? LIMIT 3", (k,)).fetchall()
    q_ms = (time.perf_counter() - q0) * 1000
    con.close()

    with open(DATA / "contrast_pairs.jsonl", "w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(DATA / "lessons.jsonl", "w", encoding="utf-8") as f:
        for l in lessons:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    with open(DATA / "card_utility.jsonl", "w", encoding="utf-8") as f:
        for c in cards:
            f.write(json.dumps({x: c[x] for x in ("recovery_id", "level", "situation_key", "rel_bin", "method", "recovered",
                                                  "own_score", "method_utility", "utility", "utility_rank_in_situation", "memory_side")},
                               ensure_ascii=False) + "\n")

    level_counts = defaultdict(int)
    for c in cards:
        level_counts[c["level"]] += 1
    stats = {
        "thresholds": TH.__dict__,
        "n_memory_cards": len(cards),
        "card_level_counts": dict(level_counts),
        "n_situations_by_level": {lv: len(sit[lv]) for lv in LEVELS},
        "n_situations_min_group_by_level": {lv: sum(1 for g in sit[lv].values() if g.n >= TH.min_group) for lv in LEVELS},
        "outcome_only_methods": sorted(outcome_only),
        "n_contrast_pairs": len(pairs),
        "n_contrast_pairs_same_method": sum(p["same_method"] for p in pairs),
        "n_lessons_by_level": {lv: sum(1 for l in lessons if l["level"] == lv) for lv in LEVELS},
        "heldout": held,
        "offline_retrieval": retr,
        "lookup_ms_top5_lesson_pairs": round(q_ms, 3),
        "build_seconds": round(time.time() - t0, 2),
    }
    (DATA / "utility_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
