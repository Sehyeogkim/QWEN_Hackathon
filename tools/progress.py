import json
from pathlib import Path

for p in sorted(Path(__file__).resolve().parent.parent.glob("bench/homes/S*/ws/.autorag/refresh-progress.json")):
    d = json.loads(p.read_text(encoding="utf-8"))
    if d["state"] == "running":
        print(p.parents[2].name, d["phase"], d.get("parsedCounts", {}).get("scanned"), d.get("minsync"))
