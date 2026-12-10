import csv
import json
import sys
from pathlib import Path

FAKE_EVENTS = [
    {"memory_id": "FAKE-001", "failure_type": "grasp_miss", "target_object": "alphabet_soup", "phase": "grasp",
     "situation_en": "FAKE SAMPLE gripper closed on alphabet soup but the can did not lift; can 4cm right of gripper",
     "situation_ko": "가짜 표본 그리퍼가 알파벳 수프 캔을 잡았지만 들리지 않음; 캔이 그리퍼 오른쪽 4cm"},
    {"memory_id": "FAKE-002", "failure_type": "drop", "target_object": "cream_cheese", "phase": "transport",
     "situation_en": "FAKE SAMPLE cream cheese slipped out of the gripper while carrying it to the basket",
     "situation_ko": "가짜 표본 크림치즈를 바구니로 옮기던 중 그리퍼에서 미끄러져 떨어짐"},
    {"memory_id": "FAKE-003", "failure_type": "stall", "target_object": "ketchup", "phase": "approach",
     "situation_en": "FAKE SAMPLE robot hovered above the ketchup bottle without moving for two seconds",
     "situation_ko": "가짜 표본 로봇이 케첩 병 위에서 2초 동안 움직이지 않고 멈춤"},
    {"memory_id": "FAKE-004", "failure_type": "collision_push", "target_object": "tomato_sauce", "phase": "approach",
     "situation_en": "FAKE SAMPLE arm knocked the butter box sideways while reaching for tomato sauce",
     "situation_ko": "가짜 표본 토마토 소스로 손을 뻗다가 버터 상자를 옆으로 밀어냄"},
    {"memory_id": "FAKE-005", "failure_type": "timeout", "target_object": "black_bowl", "phase": "place",
     "situation_en": "FAKE SAMPLE episode ran out of time with the black bowl still beside the plate",
     "situation_ko": "가짜 표본 검은 그릇이 접시 옆에 있는 채로 시간 초과"},
]


def write_md(root):
    for e in FAKE_EVENTS:
        front = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in e.items() if k.startswith(("memory", "failure", "target", "phase")))
        body = f"# {e['memory_id']}\n\n{e['situation_en']}\n\n{e['situation_ko']}\n"
        (root / f"{e['memory_id']}.md").write_text(f"---\n{front}\n---\n{body}", encoding="utf-8")


def write_json(root):
    for e in FAKE_EVENTS:
        (root / f"{e['memory_id']}.json").write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8")


def write_jsonl(root):
    with open(root / "fake_events.jsonl", "w", encoding="utf-8") as f:
        for e in FAKE_EVENTS:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def write_csv(root):
    with open(root / "fake_events.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(FAKE_EVENTS[0]))
        w.writeheader()
        w.writerows(FAKE_EVENTS)


WRITERS = {"F1": write_md, "F2": write_json, "F3": write_jsonl, "F4": write_csv}


def main(out_dir):
    for form, writer in WRITERS.items():
        root = Path(out_dir) / form
        root.mkdir(parents=True, exist_ok=True)
        for p in root.iterdir():
            p.unlink()
        writer(root)


if __name__ == "__main__":
    main(sys.argv[1])
