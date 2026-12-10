import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "train_export"
STATE_COLS = [
    "eef_x", "eef_y", "eef_z", "eef_q0", "eef_q1", "eef_q2", "eef_q3",
    "grip_q0", "grip_q1",
    "obj_x", "obj_y", "obj_z", "obj_q0", "obj_q1", "obj_q2", "obj_q3",
]
ACTION_COLS = ["a0", "a1", "a2", "a3", "a4", "a5", "a6"]


def episodes(con, only_recovered):
    where = "WHERE c.recovered = 1" if only_recovered else ""
    sql = f"""
        SELECT c.recovery_id, c.rollout_id, c.task_id, r.task_language, c.failure_type, c.target_object,
               c.method, c.recovered, c.outcome_after, c.step_fail, c.step_recovered, c.window_start, c.window_end,
               r.evidence, c.split
        FROM recoveries c JOIN rollouts r ON r.rollout_id = c.rollout_id {where}
        ORDER BY c.recovery_id
    """
    return con.execute(sql).fetchall()


def main(argv):
    shard_size = int(argv[0]) if argv else 500
    only_recovered = not (len(argv) > 1 and argv[1] == "all")
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "memory.sqlite")
    eps = episodes(con, only_recovered)
    cols = ", ".join(STATE_COLS + ACTION_COLS + ["reward", "done", "is_success", "in_recovery", "step"])
    manifest = []
    for shard_no in range(0, len(eps), shard_size):
        chunk = eps[shard_no : shard_no + shard_size]
        obs, act, rew, done, succ, inrec, step, epi, first, last = ([] for _ in range(10))
        meta = []
        for k, e in enumerate(chunk):
            rid = e[0]
            rows = con.execute(
                f"SELECT {cols} FROM recovery_steps WHERE recovery_id = ? AND a0 IS NOT NULL ORDER BY step", (rid,)
            ).fetchall()
            if not rows:
                continue
            arr = np.array(rows, dtype=np.float64)
            ns, na = len(STATE_COLS), len(ACTION_COLS)
            obs.append(arr[:, :ns].astype(np.float32))
            act.append(arr[:, ns : ns + na].astype(np.float32))
            rew.append(arr[:, ns + na].astype(np.float32))
            done.append(arr[:, ns + na + 1].astype(bool))
            succ.append(arr[:, ns + na + 2].astype(bool))
            inrec.append(arr[:, ns + na + 3].astype(bool))
            step.append(arr[:, ns + na + 4].astype(np.int32))
            n = len(rows)
            epi.append(np.full(n, len(meta), dtype=np.int32))
            f = np.zeros(n, dtype=bool)
            f[0] = True
            l = np.zeros(n, dtype=bool)
            l[-1] = True
            first.append(f)
            last.append(l)
            ev = json.loads(e[13])
            meta.append(
                {
                    "episode_index": len(meta),
                    "recovery_id": rid,
                    "rollout_id": e[1],
                    "task_id": e[2],
                    "task": e[3],
                    "failure_type": e[4],
                    "target_object": e[5],
                    "method": e[6],
                    "recovered": bool(e[7]),
                    "final_success": bool(e[8]),
                    "split": e[14],
                    "step_fail": e[9],
                    "step_recovered": e[10],
                    "frame_start": int(step[-1][0]),
                    "frame_end": int(step[-1][-1]),
                    "video_exterior": ev["exterior"],
                    "video_wrist": ev["wrist"],
                    "fps": 20,
                }
            )
        name = f"recovery_shard_{shard_no // shard_size:03d}.npz"
        np.savez_compressed(
            OUT / name,
            observation_state=np.concatenate(obs),
            action=np.concatenate(act),
            reward=np.concatenate(rew),
            done=np.concatenate(done),
            is_success=np.concatenate(succ),
            in_recovery=np.concatenate(inrec),
            frame_index=np.concatenate(step),
            episode_index=np.concatenate(epi),
            is_first=np.concatenate(first),
            is_last=np.concatenate(last),
            state_names=np.array(STATE_COLS),
            action_names=np.array(ACTION_COLS),
            episodes_json=np.array(json.dumps(meta, ensure_ascii=False)),
        )
        manifest.append({"file": name, "episodes": len(meta), "steps": int(sum(len(x) for x in obs)), "bytes": (OUT / name).stat().st_size})
    summary = {
        "only_recovered": only_recovered,
        "shards": manifest,
        "episodes": sum(m["episodes"] for m in manifest),
        "steps": sum(m["steps"] for m in manifest),
        "bytes": sum(m["bytes"] for m in manifest),
        "seconds": round(time.time() - t0, 1),
    }
    (OUT / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "shards"}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
