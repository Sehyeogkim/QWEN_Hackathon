import sqlite3
import statistics
import time
from pathlib import Path

ID_COLUMNS = {"events": "event_id", "recoveries": "recovery_id", "rollouts": "rollout_id"}


class MemoryDB:
    def __init__(self, path):
        self.conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
        self.tables = {r[0] for r in self.conn.execute("select name from sqlite_master where type='table'")}
        self.columns = {t: [r[1] for r in self.conn.execute(f"pragma table_info({t})")] for t in self.tables}

    def has(self, table, column):
        return column in self.columns.get(table, [])

    def fetch(self, memory_id):
        out = {}
        for table, col in ID_COLUMNS.items():
            if self.has(table, col):
                row = self.conn.execute(f"select * from {table} where {col} = ?", (memory_id,)).fetchone()
                if row:
                    out[table] = row
        if "recoveries" not in out and "events" in out and self.has("events", "recovery_id"):
            rid = out["events"][self.columns["events"].index("recovery_id")]
            if rid:
                row = self.conn.execute("select * from recoveries where recovery_id = ?", (rid,)).fetchone()
                if row:
                    out["recoveries"] = row
        if "recoveries" not in out and self.has("recoveries", "event_id"):
            out["recoveries"] = self.conn.execute("select * from recoveries where event_id = ?", (memory_id,)).fetchall()
        rec_ids = []
        if "recoveries" in out and self.has("recoveries", "recovery_id"):
            rows = out["recoveries"] if isinstance(out["recoveries"], list) else [out["recoveries"]]
            idx = self.columns["recoveries"].index("recovery_id")
            rec_ids = [r[idx] for r in rows]
        if rec_ids and self.has("recovery_steps", "recovery_id"):
            marks = ",".join("?" * len(rec_ids))
            out["recovery_steps"] = self.conn.execute(f"select * from recovery_steps where recovery_id in ({marks})", rec_ids).fetchall()
        return out

    def time_lookup(self, memory_ids):
        t0 = time.perf_counter()
        found = [self.fetch(m) for m in memory_ids]
        return (time.perf_counter() - t0) * 1000, found


def lookup_stats(db_path, id_lists):
    db = MemoryDB(db_path)
    times = []
    steps_reached = 0
    for ids in id_lists:
        ms, found = db.time_lookup(ids)
        times.append(ms)
        steps_reached += any(f.get("recovery_steps") for f in found)
    times.sort()
    return {
        "db_p50_ms": statistics.median(times) if times else None,
        "db_p95_ms": times[min(len(times) - 1, int(0.95 * len(times)))] if times else None,
        "db_steps_reached": steps_reached / max(1, len(id_lists)),
        "db_tables": sorted(db.tables),
    }
