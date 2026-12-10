import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import zipwalk

PEEK = Path(__file__).resolve().parent.parent / "data" / "peek"


def member_for(rollout_id):
    cond, rest = rollout_id.rsplit("_t", 1)
    return f"{cond}/libero10_t{rest}/exterior.mp4"


def sheet(rollout_id, a, b, cols=8, rows=2, width=150):
    mp4 = PEEK / f"{rollout_id}_exterior.mp4"
    if not mp4.exists():
        zipwalk.extract_member(member_for(rollout_id), mp4)
    n = cols * rows
    step = max(1, (b - a) // (n - 1))
    out = PEEK / f"{rollout_id}_{a}_{b}.png"
    vf = rf"select='between(n\,{a}\,{b})*not(mod(n-{a}\,{step}))',scale={width}:-1,tile={cols}x{rows}"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", vf, "-frames:v", "1", str(out)], check=True)
    return out


def main(argv):
    for rid, a, b in json.loads(argv[0]):
        print(sheet(rid, int(a), int(b)))


if __name__ == "__main__":
    main(sys.argv[1:])
