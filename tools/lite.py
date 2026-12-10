import json
import os
import shutil
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOMES = REPO / "bench" / "homes"
SHARED_MINSYNC = HOMES / "_bin" / "minsync.exe"
AUTORAG = shutil.which("autorag") or "autorag"


def env_for(home):
    env = dict(os.environ)
    env["AUTORAG_HOME"] = str(home)
    env["AUTORAG_NO_UPDATE_CHECK"] = "1"
    return env


def run(home, args, timeout=1800):
    t0 = time.perf_counter()
    p = subprocess.run([AUTORAG, "lite", *args], env=env_for(home), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return p, time.perf_counter() - t0


def link_minsync(home):
    target = home / "ws" / ".autorag" / "bin" / "minsync.exe"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        os.link(SHARED_MINSYNC, target)


def fresh_home(name, search_path):
    home = HOMES / name
    if home.exists():
        shutil.rmtree(home)
    home.mkdir(parents=True)
    p, _ = run(home, ["init", "--search-paths", str(search_path), "--workspace", str(home / "ws"), "--force"])
    if p.returncode != 0:
        raise RuntimeError(p.stdout + p.stderr)
    cfg_path = home / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["everything"] = False
    cfg["fsearch"] = False
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    link_minsync(home)
    return home


def refresh(home):
    p, dt = run(home, ["refresh", "--full"], timeout=7200)
    return p.returncode == 0 and "refresh: ok" in p.stdout, dt, p.stdout + p.stderr


def retrieve(home, query, top_k=5):
    p, dt = run(home, ["retrieve", "--top-k", str(top_k), "--json", query], timeout=300)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        data = {"ok": False, "raw": (p.stdout + p.stderr)[:2000], "results": []}
    return data, dt


def dir_size(path, skip_names=("minsync.exe",)):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            if f in skip_names:
                continue
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total
