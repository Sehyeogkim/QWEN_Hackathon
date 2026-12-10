import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOCS = REPO / "docs"
STORES = REPO / "stores"
EXAMPLE = [
    ("S1 에피소드 카드", "S1", "C1s07_t08_i08"),
    ("S2 실패 사건 카드", "S2", "C1s07_t08_i08_e00"),
    ("S3 문장 카드 (수치는 사이드카)", "S3", "C1s07_t08_i08_e00"),
    ("S4 실패→복구 쌍 카드", "S4", "C1s07_t08_i08_r00"),
    ("S5short DB 연결 카드 (추천 형식)", "S5short", "C1s07_t08_i08_e00"),
    ("S5medium", "S5medium", "C1s07_t08_i08_e00"),
    ("S5long", "S5long", "C1s07_t08_i08_e00"),
]


def card(schema, memory_id):
    path = STORES / f"{schema}-F1" / "docs" / f"{memory_id}.md"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8").strip()


def s7_examples():
    docs = sorted((STORES / "S7-F1" / "docs").glob("*.md"))
    picks = {}
    for p in docs:
        text = p.read_text(encoding="utf-8")
        m = re.search(r"^layer: \"?(\w+)\"?", text, re.M)
        layer = m.group(1) if m else "?"
        if layer in ("lesson", "pair") and layer not in picks and "moka_pot" in text and "recovered 0/" not in text:
            picks[layer] = text.strip()
    return picks


def main():
    run = sys.argv[1] if len(sys.argv) > 1 else "run2"
    head = (DOCS / "report_parts" / "head.md").read_text(encoding="utf-8")
    body = (DOCS / "report_parts" / "body.md").read_text(encoding="utf-8")
    table = (REPO / "bench" / run / "summary.md").read_text(encoding="utf-8")
    fmt_section = (DOCS / "report_parts" / "formats.md").read_text(encoding="utf-8")
    parts = [head, table, "", "F2·F3 조합은 S1~S4 모두 scanned=0(색인 안 됨). F4는 시간 때문에 S3-F4만 대표로 쟀다. S3 행이 약 2KB라 4KB 청크에 1~2행씩 들어가 결과 1건당 레코드 1.06개였고, hit@5 0.95로 F1(0.967)과 비슷했다. 다만 CLI와 MinSync 직접 결과의 상위 5개 일치율이 0.5로 낮고(청크 안 여러 행을 펼치는 순서 차이), 짧은 카드(S5short, 약 0.5KB)를 CSV에 넣으면 청크 하나에 7~8행이 섞여 레코드 단위 검색이 깨진다. F4로 얻는 이득(파일 수 10개)은 색인 시간에 영향이 없었다(641초 vs 668초). S8은 추천 구성을 한 색인으로 합친 것(S5short 사건 카드 200 + S7 카드 325)이다. 한국어 hit@5가 0.633으로 낮은 이유는 결론 절 참고. S8ko는 S8의 사건 카드에 한국어 상황 문장과 복구 한 줄을 더한 것이다.", "", body, "", fmt_section, "",
             "## 기억 한 건 예시 카드", "",
             "같은 실패 하나(조건 C1s07, 태스크 8 \"두 모카포트를 스토브에\", init state 8, 사건 e00: 투입 단계에서 그리퍼가 일찍 열려 모카포트가 떨어짐 → 6.8초 뒤 다시 잡아 회복)를 후보마다 어떻게 저장하는지 보여 준다. F1 파일 그대로다(머리말 포함).", ""]
    for title, schema, mid in EXAMPLE:
        text = card(schema, mid)
        if text:
            parts += [f"### {title}", "", "```markdown", text, "```", ""]
    for layer, text in s7_examples().items():
        parts += [f"### S7 {'교훈 카드' if layer == 'lesson' else '대조 쌍 카드'} (같은 태스크의 다른 상황)", "", "```markdown", text, "```", ""]
    parts += ["S6은 S1·S2·S4 카드 맨 앞에 `layer: rollout|event|recovery` 한 줄을 붙여 한 색인에 넣은 것이다.", "",
              "## 재현", "", "README.md의 \"재현\"과 같다.", "", "```sh",
              "python -I tools/probe_formats.py",
              "mkdir -p bench/data_snapshot && cp data/episodes.jsonl data/events.jsonl data/recoveries.jsonl data/memory.sqlite data/card_utility.jsonl data/contrast_pairs.jsonl data/lessons.jsonl bench/data_snapshot/",
              "python -I tools/build_stores.py --data bench/data_snapshot --per-type 40",
              "python -I tools/bench.py --run run2 --data bench/data_snapshot --db bench/data_snapshot/memory.sqlite --extra-queries --per-type 12 --workers 3 --combos S3-F1,S4-F1,S5short-F1,S5medium-F1,S5long-F1,S2-F1,S6-F1,S1-F1,S7-F1,S3-F4,S8-F1,S8ko-F1,S1-F2,S1-F3,S2-F2,S2-F3,S3-F2,S3-F3,S4-F2,S4-F3",
              "python -I tools/summarize.py --run run2",
              "python -I tools/write_report.py run2", "```", "",
              "MinSync 바이너리 준비와 측정용 홈 설정은 README \"준비\"를 따른다. 순차 실행 시 전체 약 4시간(이 노트북).", ""]
    (DOCS / "report.md").write_text("\n".join(parts), encoding="utf-8")
    print("written", len("\n".join(parts)))


if __name__ == "__main__":
    main()
