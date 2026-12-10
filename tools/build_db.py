import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zipwalk

DATA = Path(__file__).resolve().parent.parent / "data"
DB = DATA / "memory.sqlite"
MARGIN = 20
UNRECOVERED_TAIL = 60

SCHEMA = """
CREATE TABLE rollouts (
  rollout_id TEXT PRIMARY KEY, condition TEXT, task_id INTEGER, task_language TEXT, init_state_id INTEGER,
  split TEXT, success INTEGER, success_step INTEGER, episode_length INTEGER, n_finger_contacts INTEGER,
  final_success INTEGER, mid_failure_readable INTEGER, mid_failure_max_readable TEXT, n_failures_high INTEGER,
  recovered_any INTEGER, n_recoveries INTEGER, unrecovered_failure_types TEXT,
  objects TEXT, goal_predicates TEXT, event_ids TEXT, recovery_ids TEXT, evidence TEXT, compat TEXT
);
CREATE TABLE events (
  event_id TEXT PRIMARY KEY, rollout_id TEXT REFERENCES rollouts(rollout_id), split TEXT, task_id INTEGER,
  failure_type TEXT, target_object TEXT, phase TEXT, step_start INTEGER, step_end INTEGER, t_sec REAL,
  gripper_closed INTEGER, gripper_width REAL, rel_x REAL, rel_y REAL, rel_z REAL, obj_height_delta REAL,
  eef_speed REAL, contacts_in_window TEXT, recovered_later INTEGER, recovery_step INTEGER,
  recovery_actions_summary TEXT, situation_en TEXT, situation_ko TEXT, readable_as_failure TEXT,
  rule_evidence TEXT, recovery_id TEXT
);
CREATE TABLE recoveries (
  recovery_id TEXT PRIMARY KEY, event_id TEXT, event_ids TEXT, rollout_id TEXT REFERENCES rollouts(rollout_id),
  split TEXT, task_id INTEGER, failure_type TEXT, target_object TEXT, readable_as_failure TEXT,
  recovered INTEGER, attempts INTEGER, step_fail INTEGER, step_recovered INTEGER, seconds_to_recover REAL,
  method TEXT, action_story_en TEXT, action_story_ko TEXT, phases TEXT, rel_pos_before TEXT,
  rel_pos_at_regrasp TEXT, gripper_width_seq_summary TEXT, outcome_after INTEGER,
  window_start INTEGER, window_end INTEGER
);
CREATE TABLE recovery_steps (
  recovery_id TEXT REFERENCES recoveries(recovery_id), step INTEGER, in_recovery INTEGER,
  eef_x REAL, eef_y REAL, eef_z REAL, eef_q0 REAL, eef_q1 REAL, eef_q2 REAL, eef_q3 REAL,
  grip_q0 REAL, grip_q1 REAL,
  obj_x REAL, obj_y REAL, obj_z REAL, obj_q0 REAL, obj_q1 REAL, obj_q2 REAL, obj_q3 REAL,
  a0 REAL, a1 REAL, a2 REAL, a3 REAL, a4 REAL, a5 REAL, a6 REAL,
  reward REAL, done INTEGER, is_success INTEGER, goal_true_json TEXT,
  PRIMARY KEY (recovery_id, step)
);
CREATE INDEX ix_events_type ON events(failure_type);
CREATE INDEX ix_events_obj ON events(target_object);
CREATE INDEX ix_events_task ON events(task_id);
CREATE INDEX ix_events_split ON events(split);
CREATE INDEX ix_events_rollout ON events(rollout_id);
CREATE INDEX ix_rec_type ON recoveries(failure_type);
CREATE INDEX ix_rec_obj ON recoveries(target_object);
CREATE INDEX ix_rec_task ON recoveries(task_id);
CREATE INDEX ix_rec_split ON recoveries(split);
CREATE INDEX ix_rec_recovered ON recoveries(recovered);
CREATE INDEX ix_rec_rollout ON recoveries(rollout_id);
CREATE INDEX ix_roll_task ON rollouts(task_id);
CREATE INDEX ix_roll_split ON rollouts(split);
"""


def load(name):
    with open(DATA / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def js(v):
    return json.dumps(v, ensure_ascii=False)


def window(rec, last_event_end, n):
    a = max(0, rec["step_fail"] - MARGIN)
    if rec["recovered"]:
        b = min(n - 1, rec["step_recovered"] + MARGIN)
    else:
        b = min(n - 1, last_event_end + UNRECOVERED_TAIL + MARGIN)
    return a, b


def step_rows(rec, st, a, b):
    n = st["eef_pos"].shape[0]
    o = rec["target_object"]
    pos = st.get(f"obj__{o}__pos")
    quat = st.get(f"obj__{o}__quat")
    act = st["action_env"]
    rew = st["reward"]
    done = st["done"]
    succ = st["is_success"]
    gt = st["goal_true"]
    lo = rec["step_fail"]
    hi = rec["step_recovered"] if rec["recovered"] else b - MARGIN
    rows = []
    for t in range(a, b + 1):
        k = min(t, len(act) - 1)
        has_act = t < len(act)
        rows.append(
            (
                rec["recovery_id"], t, int(lo <= t <= hi),
                *map(float, st["eef_pos"][t]), *map(float, st["eef_quat"][t]),
                *map(float, st["gripper_qpos"][t]),
                *(map(float, pos[t]) if pos is not None else (None,) * 3),
                *(map(float, quat[t]) if quat is not None else (None,) * 4),
                *(map(float, act[k]) if has_act else (None,) * 7),
                float(rew[k]) if has_act else None,
                int(done[k]) if has_act else None,
                int(succ[k]) if has_act else None,
                js([bool(x) for x in gt[min(t, n - 1)]]),
            )
        )
    return rows


def main():
    t0 = time.time()
    eps = load("episodes.jsonl")
    evs = load("events.jsonl")
    rcs = load("recoveries.jsonl")
    ev_end = {e["event_id"]: e["step_end"] for e in evs}
    by_roll = defaultdict(list)
    for r in rcs:
        by_roll[r["rollout_id"]].append(r)
    tmp = DB.with_suffix(".sqlite.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;")
    con.executescript(SCHEMA)
    con.executemany(
        "INSERT INTO rollouts VALUES (" + ",".join("?" * 23) + ")",
        [
            (
                e["rollout_id"], e["condition"], e["task_id"], e["task_language"], e["init_state_id"], e["split"],
                int(e["success"]), e["success_step"], e["episode_length"], e["n_finger_contacts"],
                int(e["final_success"]), int(e["mid_failure_readable"]), e["mid_failure_max_readable"],
                e["n_failures_high"], int(e["recovered_any"]), e["n_recoveries"], js(e["unrecovered_failure_types"]),
                js(e["objects"]), js(e["goal_predicates"]), js(e["event_ids"]), js(e["recovery_ids"]),
                js(e["evidence"]), js(e["compat"]),
            )
            for e in eps
        ],
    )
    con.executemany(
        "INSERT INTO events VALUES (" + ",".join("?" * 26) + ")",
        [
            (
                e["event_id"], e["rollout_id"], e["split"], e["task_id"], e["failure_type"], e["target_object"],
                e["phase"], e["step_start"], e["step_end"], e["t_sec"], int(e["gripper_closed"]), e["gripper_width"],
                *e["rel_pos_obj_minus_eef"], e["obj_height_delta"], e["eef_speed"], js(e["contacts_in_window"]),
                int(e["recovered_later"]), e["recovery_step"], e["recovery_actions_summary"], e["situation_en"],
                e["situation_ko"], e["readable_as_failure"], e["rule_evidence"], e["recovery_id"],
            )
            for e in evs
        ],
    )
    src = zipwalk.find_source()
    n_steps = 0
    n_roll = 0
    rec_rows = []
    for prefix, meta, st, _ in zipwalk.iter_rollouts(source=src):
        cond, ep = prefix.split("/")
        rid = f"{cond}_{ep.replace('libero10_', '')}"
        if rid not in by_roll:
            continue
        n = st["eef_pos"].shape[0]
        for r in by_roll[rid]:
            last_end = max(ev_end[x] for x in r["event_ids"])
            a, b = window(r, last_end, n)
            rows = step_rows(r, st, a, b)
            con.executemany("INSERT INTO recovery_steps VALUES (" + ",".join("?" * 30) + ")", rows)
            n_steps += len(rows)
            rec_rows.append(
                (
                    r["recovery_id"], r["event_id"], js(r["event_ids"]), r["rollout_id"], r["split"], r["task_id"],
                    r["failure_type"], r["target_object"], r["readable_as_failure"], int(r["recovered"]),
                    r["attempts"], r["step_fail"], r["step_recovered"], r["seconds_to_recover"], r["method"],
                    r["action_story_en"], r["action_story_ko"], js(r["phases"]), js(r["rel_pos_before"]),
                    js(r["rel_pos_at_regrasp"]), r["gripper_width_seq_summary"], int(r["outcome_after"]), a, b,
                )
            )
        n_roll += 1
        if n_roll % 500 == 0:
            con.commit()
            print(f"{n_roll} rollouts with recoveries, {n_steps} steps", flush=True)
    con.executemany("INSERT INTO recoveries VALUES (" + ",".join("?" * 24) + ")", rec_rows)
    con.commit()
    con.execute("VACUUM")
    con.close()
    DB.unlink(missing_ok=True)
    tmp.replace(DB)
    stats = {
        "db": str(DB.name),
        "bytes": DB.stat().st_size,
        "rows": {"rollouts": len(eps), "events": len(evs), "recoveries": len(rec_rows), "recovery_steps": n_steps},
        "seconds": round(time.time() - t0, 1),
    }
    (DATA / "memory_db_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
