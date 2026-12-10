import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import detect

DATA = detect.DATA

THRESHOLD_NOTES = {
    "close_cmd": "action_env[6] > 0 이면 닫기 명령. 열림 -1, 닫힘 +1로 거의 이진값이라 0을 경계로 씀",
    "close_gap_merge": "닫기 명령 사이 2스텝 이하 끊김은 한 번의 잡기로 합침",
    "close_min_steps": "5스텝(0.25초) 미만 닫힘은 잡기 시도로 보지 않음",
    "grasp_eval_steps": "닫기 시작 후 60스텝(3초) 안에 들렸는지 봄. 성공 잡기의 닫힘 길이 중앙값 66스텝",
    "lift_ok": "물체 높이 +1cm 이상이면 잡기 성공(스펙의 '높이 변화 < 1cm면 잡기 실패')",
    "carry_lift": "+3cm 이상이면 '들어 운반 중'(스펙의 놓침 조건)",
    "near_eef": "물체 원점-eef 거리 12cm 이내 또는 손가락 접촉이면 그리퍼에 붙어 있다고 봄. 성공 잡기 표본의 상대거리 4~10cm",
    "target_near": "아직 달성 안 된 목표 물체가 10cm 안에 있으면 그것을 대상 물체로 우선",
    "fixture_far": "서랍·전자레인지·스토브 과제에서 물체와 10cm 넘게 떨어진 닫힘은 손잡이·노브 조작일 수 있어 잡기 실패에서 제외",
    "slip_dist_jump": "운반 중 물체-eef 거리가 5cm 넘게 벌어지고",
    "slip_fall": "10스텝(0.5초) 안에 3cm 이상 떨어지면 놓침(미끄러짐)",
    "slip_fall_steps": "위 낙하를 보는 창",
    "release_fall": "그리퍼를 연 뒤 30스텝 안에 4cm 이상 떨어지고 40스텝 안에 그 물체 목표가 참이 안 되면 놓침(너무 일찍 놓음)",
    "release_check_steps": "위 낙하를 보는 창",
    "release_goal_steps": "위 목표 확인 창",
    "stall_steps": "40스텝(2초) 동안",
    "stall_eef_range": "eef가 평균 위치에서 1cm 안에 머물고",
    "stall_obj_move": "어떤 물체도 0.5cm 넘게 움직이지 않으면 정체. 성공 이후 구간은 보지 않음",
    "push_window": "10스텝 창으로 물체 움직임을 봄",
    "push_speed": "10스텝에 1.5cm 넘게 움직이거나",
    "push_tilt_speed": "10스텝에 10도 넘게 기울면 '움직이는 중'",
    "push_total": "잡히지 않은 물체가 한 번에 3cm 이상 밀리면 충돌·밀어냄",
    "tip_deg": "20도 이상 기울면 '부딪혀 기울어짐'(영상에서 23도 기운 오렌지주스 팩이 눈에 띄게 기울어 보임)",
    "knock_deg": "45도 이상이면 '넘어짐'",
    "near_miss": "잡기 실패 중 물체에서 12cm 넘게 떨어져 닫히고 손가락 접촉이 없으면 '허공에서 닫힘' 문장으로 씀",
    "held_tail": "놓은 뒤 20스텝은 물체가 자리 잡는 중이라 충돌 판정에서 뺌",
    "settle_skip": "처음 5스텝 무시",
    "timeout_window": "시간 초과 사건의 증거 구간은 마지막 100스텝(5초)",
    "eval_percent": "(task_id, init_state_id) 해시 하위 20%를 eval로",
}

VIDEO_CHECKS = [
    ("AWRRM_s1_t00_i40", "0-520 전체", "grasp_miss 다수(허공에서 닫힘), timeout", "맞음. 팔이 물체 15~30cm 위에서 그리퍼를 반복해서 여닫고 끝내 아무것도 못 잡음. 초반 오렌지주스 팩이 23도 기울었는데 첫 규칙(45도)은 놓쳐 기울기 임계값을 20도로 낮춤"),
    ("C1b_t08_i26", "330-400", "drop(slip), 모카포트, 운반 중 13cm 낙하", "맞음. 스토브로 옮기던 모카포트가 그리퍼에서 빠져 옆으로 넘어짐"),
    ("C1s03_t05_i25", "50-210", "첫 판정: collision(책 넘어짐) → 오판", "틀림. 책은 손가락에 잡혀 운반·투입됨. 책 원점이 eef에서 12cm 넘게 떨어져 '잡힘'으로 안 잡혔음. 손가락 접촉이 있으면 거리와 무관하게 잡힘으로 보도록 고친 뒤 재실행"),
    ("C1_t06_i16", "30-120", "grasp_miss, 흰 머그, 손가락 접촉", "대체로 맞음. 머그 두 개 사이에서 닫았다가 아무것도 못 들고 물러남. 손가락이 닿은 건 흰 머그 손잡이 쪽"),
    ("C1s04_t07_i37", "200-300", "drop(release), 바구니 13cm 낙하", "맞음. 목표 물체 대신 바구니를 집어 들었다가 기울여 떨어뜨림 → 작업 대상이 아닌 물체를 떨어뜨리면 문장에 '잘못된 물체를 집음'을 붙이도록 고침"),
    ("C1s13_t01_i18", "60-150", "drop(release), 크림치즈 23cm 낙하", "맞음. 크림치즈를 바구니 옆 탁자 위로 떨어뜨림"),
    ("AWRT3K_s2_t01_i49", "320-440", "grasp_miss(허공) 후 회복: 2번 더 시도해 버터를 들어 올림", "맞음. 바구니 위에서 헛잡은 뒤 오른쪽 아래로 내려가 버터를 잡음"),
]


READ_VIDEO_CHECKS = [
    ("C1s09_t04_i03_e07", "grasp_miss low", "맞음. 에피소드 끝 무렵 팔이 머그 근처에 떠서 거의 안 움직임. 사람이 보면 '실패 장면'이라기보다 머뭇거림"),
    ("C1s20_t07_i06_e02", "grasp_miss low → 오판", "틀림. 바구니가 열린 손가락에 걸려 들린 상태에서 닫은 것. 바구니를 손가락으로 걸어 든 경우를 '걸려 들림'(collision high)으로 따로 잡고, 들고 있는 동안의 닫힘·움직임은 사건에서 빼도록 고침"),
    ("C1s12_t01_i46_e03", "grasp_miss low", "맞음. 바구니 위에서 미리 닫았다가 2초 안에 다른 물체를 잡으러 감. 정상적인 사전 닫힘"),
    ("C1s15_t07_i44_e03", "grasp_miss medium", "맞음. 물체 위를 헤매며 허공에서 여러 번 닫음"),
    ("C1s15_t01_i45_e02", "grasp_miss medium", "맞음. 같은 자리에서 내려가다 말고 닫기를 반복"),
    ("C1s17_t06_i13_e02", "grasp_miss medium", "맞음. 흰 머그를 접시에 놓은 뒤 팔이 왼쪽으로 헤매며 허공에서 닫음"),
    ("C1s19_t07_i03_e04", "grasp_miss high → 오판", "틀림. 바구니를 든 채 다시 닫은 것(위와 같은 원인). 고친 뒤 이 구간은 '바구니가 손가락에 걸려 4cm 들림'(collision high)으로 바뀜"),
    ("C1s05_t01_i23_e03", "grasp_miss high", "대체로 맞음. 바구니 테두리를 손가락으로 건드리며 빈손으로 닫힘"),
    ("C1s05_t00_i33_e00", "grasp_miss high", "맞음. 캔들 사이로 내려갔다가 빈손으로 올라옴"),
    ("C1s18_t07_i36_e06", "drop high", "맞음(1차 확인과 같은 양상). 작업 대상이 아닌 바구니를 들었다가 떨어뜨림"),
    ("C1s11_t09_i26_e00", "drop medium", "맞음. 머그를 전자레인지 앞에 일찍 놓아 머그가 넘어짐. 넘어졌으니 high가 더 맞을 수 있음"),
    ("C1s15_t09_i06_e00", "collision high", "맞음. 전자레인지 문을 열다 머그를 쳐서 밀고 기울임"),
    ("C1s20_t00_i27_e04", "collision medium", "판단 어려움. 타일에서 23도 기울기가 잘 안 보임"),
    ("C1s16_t07_i28_e03", "collision low → 오판", "틀림. 손가락에 걸려 들린 바구니를 들고 다니는 중이었음. 고친 뒤 빠지고 '걸려 들림' 1건으로 바뀜"),
    ("C1s04_t09_i02_e01", "stall high", "맞음. 6.8초 동안 전자레인지 앞에서 거의 안 움직임"),
    ("BC_s1_t04_i45_e00", "stall medium", "맞음. 빨간 머그 위에 떠서 4초 정지"),
    ("C1s14_t09_i29_e02", "stall low", "맞음. 문 근처에서 잠깐 멈춤(2.8초). 실패로 읽히진 않음"),
    ("C1s07_t07_i05_r00", "recovery reapproach", "맞음. 두 번 헛잡은 뒤 오른쪽 아래로 다시 다가가 크림치즈를 듦"),
    ("C1s03_t00_i06_r00", "recovery retreat_and_retry", "맞음. 위로 물러났다가 다시 내려가 토마토소스 캔을 잡음"),
    ("C1b_t00_i11_r00", "recovery regrasp", "맞음. 같은 캔 근처에서 여러 번 시도 끝에 잡음"),
    ("C1s14_t06_i15_r00", "recovery push_correct", "맞음. 푸딩을 잡지 못하고 그리퍼로 밀어 접시 오른쪽 목표 영역에 넣음"),
]

READ_RULES = [
    "- timeout: 항상 high(최종 실패).",
    "- grasp_miss: 손가락 접촉, 대상 물체 1cm 이상 움직임, 또는 대상 12cm 안에서 닫았는데 2초 안에 다른 잡기 성공이 없으면 high. 12cm 넘게 떨어진 허공 닫힘이 2초 안에 잡기 성공으로 이어지거나(정상적인 사전 닫힘), 20cm 넘게 떨어졌고 3초 안에 다른 헛잡기가 2회 미만이면 low. 나머지(가까운데 곧 잡음, 허공에서 반복해 여닫음)는 medium. 작업 대상이 아닌 놓을 곳(바구니·접시)을 들어 올리면 high.",
    "- drop: 미끄러짐, 8cm 이상 낙하, 작업 대상이 아닌 물체면 high, 나머지 medium.",
    "- collision: 손가락에 걸려 3cm 이상 들림, 45도 이상 넘어짐, 작업 물체가 5cm 이상 밀림이면 high. 20도 이상 기울거나 5cm 이상 밀리면 medium. 나머지 low.",
    "- stall: 5초 이상 high, 3초 이상 medium, 그 미만 low.",
    "- 근거 문자열(rule_evidence)에 판단에 쓴 값이 그대로 들어 있다. 예: `dist=24cm; finger_contact=no; obj_moved=0.0cm; grasp_ok_within_2s=no; other_misses_within_3s=1`.",
]

RECOVERY_RULES = [
    "- 복구 시도 = medium 이상인 조작 실패(grasp_miss·drop·collision)가 이어지는 묶음. 다음 회복 전까지 연속된 실패는 한 묶음(event_ids)으로 본다. stall은 따로 묶는다. timeout과 low는 묶지 않는다.",
    "- 회복: 묶음의 마지막 실패 뒤 새 목표 술어가 참이 되거나 작업 물체가 다시 +3cm 들리면. 들린 물체가 복구의 target_object가 된다.",
    "- phases: 실패 끝 ~ 회복 사이를 그리퍼 열림/닫힘 구간으로 나눔(3스텝 미만은 앞 구간에 합침). 이름: grasp_lift(대상 +2cm), grasp_push, grasp_miss, push, retreat_up(구간 중 eef가 4cm 이상 올라감), approach(대상과 3cm 이상 가까워짐), adjust.",
    "- method: 잡지 않고 목표 달성 또는 밀어서 달성 → push_correct, 회복 전 retreat_up 있음 → retreat_and_retry, 잡기 전 물체를 3cm 이상 옮김 → reposition_object, 재파지 순간 상대위치가 처음보다 3cm 이상 달라짐 → reapproach, 그 밖의 재파지 → regrasp. 회복 못 한 시도도 시도한 방식으로 같은 이름을 붙임.",
]


def top_tables(eps, evs, rcs, table):
    from collections import Counter

    cat = Counter()
    for e in eps:
        if e["final_success"] and e["mid_failure_readable"]:
            cat["a"] += 1
        elif e["final_success"]:
            cat["b"] += 1
        elif e["mid_failure_readable"]:
            cat["c"] += 1
        else:
            cat["d"] += 1
    lines = [
        "## 핵심 집계 (롤아웃 단위)",
        "",
        "중간 실패가 '읽힘' = timeout이 아닌 사건 중 readable_as_failure가 medium 이상인 것이 하나라도 있음.",
        "",
        table(
            ["분류", "롤아웃 수", "뜻"],
            [
                ("최종 성공 + 중간 실패 읽힘", cat["a"], "복구 성공 사례 후보"),
                ("최종 성공 + 중간 실패 없음", cat["b"], "깔끔한 성공(low 사건만 있거나 없음)"),
                ("최종 실패 + 중간 실패 읽힘", cat["c"], "실패가 보이고 끝내 못 이룸"),
                ("최종 실패 + 중간 실패 안 읽힘", cat["d"], "시간 초과만(헤매다 끝남)"),
            ],
        ),
        "",
    ]
    types = ["grasp_miss", "drop", "collision", "stall"]
    rows = []
    for t in types:
        rs = {e["rollout_id"] for e in evs if e["failure_type"] == t and e["readable_as_failure"] in ("medium", "high")}
        s = sum(1 for e in eps if e["rollout_id"] in rs and e["final_success"])
        rows.append((t, len(rs), s, len(rs) - s))
    lines += ["유형별(그 유형의 읽히는 중간 실패가 있는 롤아웃):", "", table(["failure_type", "롤아웃", "최종 성공", "최종 실패"], rows), ""]
    tasks = sorted({e["task_id"] for e in eps})
    trows = []
    for k in tasks:
        sub = [e for e in eps if e["task_id"] == k]
        trows.append(
            (
                k,
                len(sub),
                sum(1 for e in sub if e["final_success"] and e["mid_failure_readable"]),
                sum(1 for e in sub if e["final_success"] and not e["mid_failure_readable"]),
                sum(1 for e in sub if not e["final_success"] and e["mid_failure_readable"]),
                sum(1 for e in sub if not e["final_success"] and not e["mid_failure_readable"]),
                sum(1 for e in sub if e["recovered_any"]),
            )
        )
    lines += ["태스크별:", "", table(["task_id", "롤아웃", "성공+읽힘", "성공+없음", "실패+읽힘", "실패+안 읽힘", "복구 기록 있음"], trows), ""]
    rec = [x for x in rcs if x["recovered"]]
    lines += [
        f"복구 시도 {len(rcs):,}건, 그중 회복 {len(rec):,}건(롤아웃 {len({x['rollout_id'] for x in rec}):,}개). 회복한 시도 중 최종 성공 {sum(1 for x in rec if x['outcome_after']):,}건.",
        "",
        table(
            ["method", "회복", "못 함", "회복 시 평균 초", "평균 시도 수"],
            [
                (
                    m,
                    sum(1 for x in rcs if x["method"] == m and x["recovered"]),
                    sum(1 for x in rcs if x["method"] == m and not x["recovered"]),
                    round(sum(x["seconds_to_recover"] for x in rec if x["method"] == m) / max(1, sum(1 for x in rec if x["method"] == m)), 1),
                    round(sum(x["attempts"] for x in rcs if x["method"] == m) / max(1, sum(1 for x in rcs if x["method"] == m)), 1),
                )
                for m in ["regrasp", "reapproach", "reposition_object", "retreat_and_retry", "push_correct", "other"]
            ],
        ),
        "",
        table(
            ["failure_type(묶음 첫 실패)", "시도", "회복"],
            [(t, sum(1 for x in rcs if x["failure_type"] == t), sum(1 for x in rec if x["failure_type"] == t)) for t in types],
        ),
        "",
        "readable_as_failure 분포:",
        "",
        table(
            ["failure_type", "high", "medium", "low"],
            [(t, *(sum(1 for e in evs if e["failure_type"] == t and e["readable_as_failure"] == lv) for lv in ["high", "medium", "low"])) for t in types + ["timeout"]],
        ),
        "",
        "### 읽힘 판정 규칙",
        *READ_RULES,
        "",
        "### 복구 추출 규칙",
        *RECOVERY_RULES,
        "",
        "### 읽힘·복구 영상 확인 (2차, 유형·등급별 21건)",
        table(["id", "판정", "영상 확인"], READ_VIDEO_CHECKS),
        "",
    ]
    return lines


def db_section():
    stats_path = DATA / "memory_db_stats.json"
    man_path = DATA / "train_export" / "manifest.json"
    if not stats_path.exists():
        return []
    st = json.loads(stats_path.read_text(encoding="utf-8"))
    lines = [
        "## DB 층과 학습용 export",
        "",
        f"`data/memory.sqlite` (tools/build_db.py): {st['bytes'] / 1e6:.0f}MB, 만드는 데 {st['seconds']:.0f}초(zip 전체를 한 번 다시 읽음). 행 수: "
        + ", ".join(f"{k} {v:,}" for k, v in st["rows"].items())
        + ".",
        "- recovery_steps는 복구 시도마다 [실패 시작 - 20, 회복 스텝 + 20] 구간. 회복 못 한 시도는 마지막 실패 끝 + 60 + 20 스텝까지. 같은 롤아웃의 시도 구간이 겹치면 스텝이 중복 저장된다.",
        "- 인덱스: events·recoveries의 failure_type, target_object, task_id, split, rollout_id, recoveries.recovered. recovery_id 하나로 카드+스텝 224개 조회 약 1.3ms.",
    ]
    if man_path.exists():
        m = json.loads(man_path.read_text(encoding="utf-8"))
        lines.append(
            f"- `data/train_export/` (tools/export_train.py): 회복한 시도 {m['episodes']:,}개, 스텝 {m['steps']:,}개, shard {len(m['shards'])}개 {m['bytes'] / 1e6:.0f}MB, {m['seconds']:.0f}초. 형식과 LeRobot 비교는 그 폴더 README.md."
        )
    return lines + [""]


def load(name):
    path = DATA / name
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def main():
    eps = load("episodes.jsonl")
    evs = load("events.jsonl")
    rcs = load("recoveries.jsonl")
    src, complete = detect.zipwalk.find_source()
    group_splits = defaultdict(set)
    for e in eps:
        group_splits[(e["task_id"], e["init_state_id"])].add(e["split"])
    leaks = sum(1 for v in group_splits.values() if len(v) > 1)
    split_eps = Counter(e["split"] for e in eps)
    split_groups = Counter(next(iter(v)) for v in group_splits.values() if len(v) == 1)
    types = ["grasp_miss", "drop", "stall", "timeout", "collision"]
    by_type = Counter(e["failure_type"] for e in evs)
    by_type_split = Counter((e["failure_type"], e["split"]) for e in evs)
    by_type_rec = Counter((e["failure_type"], e["recovered_later"]) for e in evs)
    roll_with = Counter()
    seen = defaultdict(set)
    for e in evs:
        seen[e["failure_type"]].add(e["rollout_id"])
    for t in types:
        roll_with[t] = len(seen[t])
    by_phase = Counter((e["failure_type"], e["phase"]) for e in evs)
    by_task = Counter((e["task_id"], e["failure_type"]) for e in evs)
    midair = sum(1 for e in evs if e["failure_type"] == "grasp_miss" and "mid-air" in e["situation_en"])
    succ = sum(1 for e in eps if e["success"])
    no_ev = sum(1 for e in eps if not e["event_ids"])
    lines = [
        "# 표본 확인: 실패 판정 규칙과 결과",
        "",
        f"원본: `{src.name}` ({'완료된 zip' if complete else '다운로드 중인 앞부분'}). 롤아웃 {len(eps):,}개, 성공 {succ:,}개, 실패 사건 {len(evs):,}건. 사건이 하나도 없는 롤아웃 {no_ev:,}개(대부분 깔끔한 성공).",
        "",
        "만드는 명령: `python -I -X utf8 tools/detect.py` 다음 `python -I -X utf8 tools/stats.py`. 영상 확인용 타일은 `python -I -X utf8 tools/peek.py '[[\"<rollout_id>\", 시작, 끝]]'` (data/peek/에 exterior.mp4 하나만 꺼냄).",
        "",
        *top_tables(eps, evs, rcs, table),
        *db_section(),
        "## 좌표와 신호",
        "- eef_pos와 obj__*__pos는 같은 월드 좌표계(m). 성공 잡기 때 물체-eef 상대위치가 수 cm라 확인됨. 방향 단어는 로봇 기준: +x 앞(ahead), +y 왼쪽(left), +z 위(above). 영상(exterior)은 로봇을 마주 보는 방향이라 화면 좌우가 반대.",
        "- 그리퍼 폭 = gripper_qpos[0] - gripper_qpos[1]. 열림 약 0.078m, 빈손으로 끝까지 닫힘 0.001~0.003m. 그릇 테두리·머그 손잡이처럼 얇은 곳을 잡으면 0.004~0.01m라 폭만으로 성공·실패를 못 가름 → 물체 높이 변화로 판정.",
        "- steps.npz의 접촉 기록(contact_*)은 손가락 접촉만 들어 있음(n_finger_contacts와 개수 일치). 양쪽 패드끼리 닿으면 빈손으로 닫힌 것.",
        "- 물체 위치는 물체 원점이라 긴 물체(책, 모카포트)는 잡고 있어도 eef와 10cm 넘게 떨어질 수 있음.",
        "",
        "## 임계값",
        table(["이름", "값", "근거"], [(k, v, THRESHOLD_NOTES.get(k, "")) for k, v in asdict(detect.TH).items()]),
        "",
        "## 판정 규칙 요약",
        "- grasp_miss: 닫기 명령 구간에서 어떤 물체도 +1cm 들리지 않음. 대상 물체는 손가락이 닿은 물체, 없으면 10cm 안의 미달성 목표 물체, 없으면 가장 가까운 물체(바구니·접시 같은 목적지는 뺌). 구간 중 목표 술어가 참이 되면(서랍 닫기 등) 제외.",
        "- drop: 운반 중(+3cm, 그리퍼에 붙음) 닫힌 채로 물체가 빠져 떨어짐(slip) 또는 너무 일찍 열어 목표 밖으로 떨어짐(release).",
        "- stall: 2초 이상 eef와 모든 물체가 멈춤. 성공 스텝 이후는 보지 않음.",
        "- timeout: success false이고 episode_length == max_steps(520). 롤아웃당 1건, 대상은 아직 목표를 못 이룬 물체 중 가장 가까운 것.",
        "- collision: 잡지 않은 물체가 3cm 이상 밀리거나 20도 이상 기울어짐(45도 이상은 넘어짐). 목표 술어를 참으로 만든 움직임, 이미 목표를 이룬 물체가 용기째 움직인 경우(서랍 속 그릇이 서랍 닫힐 때 함께 밀림, 영상 대신 수치로 확인: 태스크 3에서 그릇 '밀림' 609건이 모두 이 경우)는 제외. 작업 대상이 아닌 물체면 문장에 표시.",
        "- phase: 들고 있으면 transport, 15스텝 안에 열면 place, 닫기 명령 중이고 대상이 8cm 안이면 grasp, 나머지 approach. grasp_miss는 항상 grasp.",
        "- recovered_later: 사건 끝 이후 새 목표 술어가 참이 되거나(같은 롤아웃) 같은 대상 물체를 다시 잡아 +3cm 들면 참. recovery_step은 그 첫 스텝, recovery_actions_summary는 그 사이 eef 이동·잡기 시도 횟수.",
        "- split: sha1(f\"{task_id}:{init_state_id}\") 앞 8자리 % 100 < 20 이면 eval. 같은 (task, init_state)는 조건(정책·시드)이 달라도 같은 쪽.",
        "",
        "## 개수",
        f"split: 롤아웃 memory {split_eps['memory']:,} / eval {split_eps['eval']:,}, 그룹 memory {split_groups['memory']} / eval {split_groups['eval']}, 양쪽에 걸친 그룹 {leaks}개.",
        "",
        table(
            ["failure_type", "사건 수", "memory", "eval", "회복함", "사건 있는 롤아웃"],
            [(t, by_type[t], by_type_split[(t, 'memory')], by_type_split[(t, 'eval')], by_type_rec[(t, True)], roll_with[t]) for t in types],
        ),
        "",
        f"grasp_miss 중 '허공에서 닫힘'(물체에서 12cm 넘게, 접촉 없음) {midair:,}건, 물체 옆에서 닫힘 {by_type['grasp_miss'] - midair:,}건.",
        "",
        "단계별:",
        "",
        table(["failure_type", "approach", "grasp", "transport", "place"], [(t, *(by_phase[(t, p)] for p in ["approach", "grasp", "transport", "place"])) for t in types]),
        "",
        "태스크별:",
        "",
        table(["task_id", *types], [(k, *(by_task[(k, t)] for t in types)) for k in sorted({e["task_id"] for e in eps})]),
        "",
        "## 영상으로 확인한 표본 (1차)",
        table(["rollout_id", "스텝", "판정", "영상 확인"], VIDEO_CHECKS),
        "",
        "## 알려진 한계",
        "- 서랍·전자레인지 문·스토브 노브는 steps.npz에 위치가 없어, 이 과제들에서 물체와 먼 닫힘은 잡기 실패로 세지 않음(고정물 조작과 구분 불가).",
        "- 허공에서 닫힘이 grasp_miss의 절반 이상. 정책이 물체 위에서 여닫기를 반복하는 실제 실패 양상이지만 비슷한 문서가 많아짐. 검색 실험에서 필요하면 같은 롤아웃의 연속 허공 닫힘을 묶을 것.",
        "- 손가락 접촉 대상은 기하 이름 앞부분으로 물체를 맞춤. 사건 문장의 거리는 물체 원점 기준이라 긴 물체는 실제 손 위치와 몇 cm 다를 수 있음.",
        "",
    ]
    (DATA / "sample_check.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({"rollouts": len(eps), "events": dict(by_type), "leaks": leaks}, ensure_ascii=False))


if __name__ == "__main__":
    main()
