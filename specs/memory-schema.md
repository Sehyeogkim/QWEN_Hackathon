---
title: 로봇 실패·복구 기억 스키마 후보와 AutoRAG 검색 속도 비교
status: 진행
updated: 2026-12-09
---
## 목적
WEMINE 해커톤(12-10, Build with Qwen: AutoRAG) "Robot Episodic Memory"의 기억 한 건 스키마를 정한다. 후보 4개를 실제 LIBERO-Long 롤아웃으로 만들어 저장 형태별로 AutoRAG lite에 색인하고, 색인 시간·검색 지연·검색 적중률을 비교해 하나를 추천한다. 사용자 마감 2026-12-09 16:00(중간 보고 12:00, 최종 15:00).

## 입력 데이터
- `$ROBOT_DATA_DIR`(LIBERO-Long 롤아웃 zip 폴더) 의 zip(다운로드 중이면 `.crdownload`, 완료 후 이름이 바뀐다). ZIP64, 롤아웃 11,200개, 29.3GB. 읽기 전용으로만 쓴다.
- 롤아웃 폴더 `<condition>/libero10_tXX_iYY/`: exterior.mp4, wrist.mp4, steps.npz, meta.json
- meta.json: task_id, task_name, language, init_state_id, condition(정책·시드), success, success_step, episode_length, n_finger_contacts, control_freq 20, max_steps 520, versions
- steps.npz(521스텝): eef_pos/quat, gripper_qpos/qvel, joint_pos/vel, obj__<이름>__pos/quat, action_policy/env, reward, done, is_success, goal_true, goal_predicates, object_names, contact_obs_index/geom1/geom2, geom_names, inferred, chunk_index
- 조건 32개(AWRRM/AWRT3K/AWRT/BC 각 3시드 100개, C1 계열 500개씩), 태스크 10개 각 1,120개
- 아직 없는 것: Phase 2 복구 데이터(Planning Code, VLA Prompt, 실행 Trace). 스키마는 이 칸을 비워 둘 수 있어야 한다.

## 스키마 후보
모든 후보의 공통 필드: memory_id, task_id, task_language, condition, init_state_id, split(memory|eval, init_state 단위로 나눔), outcome, evidence(롤아웃 경로 + 스텝 구간), compat(lerobot·mujoco·robosuite 버전).

- S1 에피소드 카드: 롤아웃 1개 = 문서 1개. 상황 요약 문장, 실패 유형 태그 목록, 최종 결과, 주요 수치 몇 개. 가장 단순하고 문서 수가 적다(최대 11,200).
- S2 실패 사건 카드: 감지된 실패 사건 1개 = 문서 1개(한 롤아웃에 여러 건 가능). 사건 직전·직후 상태, 대상 물체, 그리퍼-물체 상대 위치, 작업 단계(접근/파지/운반/투입), 이후 스스로 회복했는지. 검색 단위가 질의("잡았는데 안 들렸다")와 같다.
- S3 문장 카드 + 수치 사이드카: 색인되는 문서는 자연어만(상황·실패·회복). 상대 위치·자세·그리퍼 상태 같은 수치는 memory_id로 묶인 별도 표(JSONL 또는 CSV)에 두고 AutoRAG 결과를 수치 거리로 재정렬한다. 계획서 8.2 "의미 검색과 수치 거리 분리"를 그대로 구현한 형태.
- S4 실패→복구 쌍 카드(Phase 2 대비): 문서 1개 = recoveries.jsonl 1줄(복구 성공·실패 둘 다). 본문 = 실패 상황 문장 + 어떻게 복구했나(method, action_story) + 결과. planning_code·vla_prompt·trace 칸은 비워 두되 형식은 확정한다.
- S5 DB 연결 카드: AutoRAG에는 짧은 카드(상황 문장 + 3라벨 + 복구 방법 한 줄 + memory_id)만 색인하고, 상세·스텝 데이터는 data/memory.sqlite에서 memory_id로 가져온다. 카드 길이 짧게/중간/길게 3단계를 비교한다.
- S6 다층 카드: 롤아웃(S1)·사건(S2)·복구(S4) 카드를 `layer` 필드를 붙여 한 색인에 넣고, 층별 따로 색인(S1·S2·S4)과 질의 유형(상황/복구 방법/최종 결과)별로 비교한다.
- S7 대조 쌍 + 효용 재정렬(RoboHarness·Similar Is Not Useful 근거, docs/design-from-papers.md): 같은 상황(task, failure_type, target_object, rel_bin 18칸; 표본 8개 미만이면 위 단계로)의 복구 성공 카드와 실패 카드를 대조 쌍으로 묶고, 상황×방법 통계로 교훈 카드를 만든다. 검색은 AutoRAG 상위 20을 card_utility.utility로 재정렬해 상위 5 + 같은 상황 교훈 1 + 대조 쌍 1~2를 준다. 효용은 memory 분할 기록으로만 맞춘 오프라인 근사(복구율 0.6 + 시도당 최종 성공률 0.3 + 회복 속도 0.1, 위 단계로 수축)이고, 닫힌 루프 효용은 해커톤 당일 측정한다.
- 모든 카드에 사용자 기준 3라벨: 최종 성공·실패, 중간 실패로 읽히는지(readable_as_failure), 실패 후 복구했는지와 방법.

## DB 층과 검색 층
- 상세 데이터는 data/memory.sqlite(rollouts, events, recoveries, recovery_steps)에 두고, AutoRAG는 그 DB를 찾아가는 검색 층이다. autorag lite에는 일반 SQLite/DB datasource가 없고 .sqlite·.json·.jsonl을 파싱하지 않으므로(2026-12-09 확인), 카드의 memory_id로 직접 조회한다.
- 학습 재사용: 복구 구간은 스텝별 관측·액션·보상·종료와 영상 프레임 구간 참조로 꺼낼 수 있어야 한다(recovery_steps, data/train_export/). 보고서에 카드에서 학습용 스텝까지 몇 번 조회로 닿는지 적는다.

## 저장 형태(후보마다 시험)
- F1 Markdown 카드: 문서 1개 = 파일 1개, 맨 위 YAML 머리말 + 본문 문장
- F2 JSON 파일: 문서 1개 = .json 1개(같은 필드)
- F3 JSONL 묶음: 조건별 또는 태스크별 .jsonl 한 파일에 여러 줄
- F4 CSV 표: 한 행 = 한 문서(S3 사이드카에도 쓴다)
AutoRAG lite가 어떤 확장자를 문서로 나누어 색인하는지는 먼저 작은 표본으로 확인하고, 파싱하지 못하는 형태는 결과표에 "색인 안 됨"으로 적는다.

## 중간 산출물(두 워커의 약속)
robot_data 워커가 만들고 robot_schema 워커가 읽는다. 형태는 이것으로 고정하고, 바꿔야 하면 HQ에 먼저 알린다.
- data/episodes.jsonl: 한 줄 = 롤아웃 1개. {rollout_id, condition, task_id, task_language, init_state_id, split, success, success_step, episode_length, n_finger_contacts, objects:[...], goal_predicates:[...], event_ids:[...], evidence:{zip_member_prefix, exterior, wrist, steps}, compat:{...}, final_success, mid_failure_readable(bool, medium 이상), mid_failure_max_readable(high|medium|low|none), n_failures_high, recovered_any, n_recoveries, unrecovered_failure_types:[...], recovery_ids:[...]}
- data/events.jsonl: 한 줄 = 실패 사건 1개. {event_id, rollout_id, split, task_id, failure_type, target_object, phase, step_start, step_end, t_sec, gripper_closed, gripper_width, rel_pos_obj_minus_eef:[x,y,z], obj_height_delta, eef_speed, contacts_in_window, recovered_later, recovery_step, recovery_actions_summary, situation_en, situation_ko, readable_as_failure(high|medium|low), rule_evidence, recovery_id}
- data/recoveries.jsonl: 한 줄 = 복구 시도 1건(medium 이상 조작 실패가 다음 회복 전까지 이어지는 묶음, stall은 따로). {recovery_id, event_id(묶음 첫 사건), event_ids:[...], rollout_id, split, task_id, failure_type, target_object(회복 때 들린 물체), readable_as_failure, recovered, attempts, step_fail, step_recovered, seconds_to_recover, method(regrasp|reapproach|reposition_object|retreat_and_retry|push_correct|other), action_story_en, action_story_ko, phases:[{name, step_start, step_end, gripper:"open|close", eef_delta:[dx,dy,dz], obj_delta:[dx,dy,dz]}], rel_pos_before:[x,y,z], rel_pos_at_regrasp:[x,y,z]|null, gripper_width_seq_summary, outcome_after(최종 성공)}
- 키: rollout_id = `<condition>_tXX_iYY`, 스텝은 steps.npz 인덱스(0~520). 나중에 외부 라벨링 하네스 결과와 (rollout_id, step)으로 맞춘다
- situation_en/ko: 규칙으로 만든 짧은 문장(예: "gripper closed on alphabet soup but the can did not lift; can 4cm right of gripper")
- data/sample_check.md: 판정 규칙 임계값, 유형별 개수, 영상으로 눈 확인한 표본 목록

## 실패 자동 판정(규칙, 계획서 4절)
- 잡기 실패: 그리퍼가 닫혔는데(gripper_qpos 폭 감소) 대상 물체 높이 변화 < 1cm, 손가락 접촉 있음/없음 구분
- 놓침: 들린 물체(높이 +3cm 이상)가 운반 중 짧은 시간에 아래로 떨어짐
- 정체: 일정 스텝 동안 eef 이동과 물체 변화가 거의 없음
- 시간 초과: success false, episode_length == max_steps
- 충돌·밀어냄: 비대상 물체가 크게 움직임
임계값은 표본 롤아웃 몇 개를 영상으로 확인해 정하고 값과 근거를 이 스펙 변경 이력에 적는다.

## 수용 기준
- [ ] 판정 규칙으로 표본(최소 1,000 롤아웃, init_state 단위로 memory/eval 분리)에서 실패 사건을 뽑고 유형별 개수를 보고
- [x] 후보 S1~S4 × 형태 F1~F4 중 색인 가능한 조합마다, S5(3단계)·S6은 F1로 별도 AUTORAG_HOME에 색인
- [x] 복구 방법 적중(상위 5개 안에 같은 failure_type이면서 복구한 카드가 있는 비율)을 측정
- [x] S5는 retrieve 지연 + DB 조회 지연 합계, S6은 질의 유형별 상위 5개의 층 분포를 측정
- [x] S7 오프라인 효용 테이블(situations, situation_methods, card_utility, contrast_pairs, lessons)을 memory.sqlite에 만들고, eval 분할에서 효용이 복구 성공을 실패 유형 비율보다 잘 맞히는지 확인(AUC 0.836 vs 0.625, data/utility_stats.json)
- [x] S7 측정: 같은 질의 세트에서 (a) 유사도 상위 5 (b) 효용 재정렬 상위 5 (c) 무작위 5의 복구 성공 카드 비율과 지연(robot_schema)
- [ ] S7 닫힌 루프: 해커톤 당일 같은 초기 상태·시드로 (a)(b)(c) 카드를 오케스트레이터에 주고 복구 성공률을 McNemar로 비교(시뮬레이터 재실행이라 HQ 승인 후)
- [x] 보고서에 학습 재사용성(카드 → 학습용 스텝까지 조회 횟수) 열이 있다
- [x] 조합마다 색인 시간, 디스크 크기, 문서 수, `autorag lite retrieve --json --top-k 5` 지연(콜드 1회 + 웜 20회의 p50·p95)을 측정
- [x] eval 쪽 실패 사건에서 자동 생성한 질의 ≥50개로 적중률(상위 5개 안에 같은 실패 유형+같은 대상 물체가 있는 비율)을 측정. S3는 수치 재정렬 전후를 둘 다
- [x] 결과표, 추천 1개와 이유, 기억 한 건 예시 카드를 `docs/report.md`에 정리
- [x] 측정을 다시 돌리는 명령이 README에 있다

## 제약
- 원본 zip은 읽기 전용. 압축 해제는 meta.json과 steps.npz만(영상은 경로만 기록). 다운로드가 덜 끝났으면 이미 받은 앞부분만 로컬 헤더를 따라 읽는다
- 생성물은 이 저장소의 data/, stores/, bench/ 아래에만. 원본 데이터 폴더에 쓰지 않는다
- AutoRAG는 `autorag lite`만(모델 키 없음). 후보마다 AUTORAG_HOME을 bench/homes/<후보> 로 따로 두고 AUTORAG_NO_UPDATE_CHECK=1. 사용자 기존 색인(~/.autorag, pm-hq의 build/autorag)은 건드리지 않는다
- 해커톤 규정: 서비스 코드는 당일 새 저장소. 여기서는 데이터 준비·색인·스키마만 한다
- 외부 업로드·push 금지. API 키 없음
- 주석 없는 코드, 스크립트는 tools/ 아래

## 엣지 케이스
- 성공 롤아웃: S1·S4는 "성공 사례"로 넣고, S2는 실패 사건이 없으면 문서를 만들지 않는다
- 한 롤아웃에 실패 여러 건: S2는 사건마다, S1은 태그 목록으로
- 같은 task·init_state가 memory와 eval에 동시에 들어가면 누수. init_state 단위로 나눈다
- 숫자를 문장에 넣은 것만으로 물리 거리가 보장되지 않는다: S3에서 비교로 확인

## 관련 파일
- docs/hackathon-plan.txt: 팀 계획서(PDF 텍스트)
- tools/: 추출·판정·저장·측정 스크립트
- docs/report.md: 결과
- docs/explainers/2026-12-09-roboharness-steps.html: RoboHarness 논문 12단계 설명(번역 전문 없음)
- docs/deck/index.html: 발표용 움직이는 슬라이드 15장(논문 근거 → S1~S8ko 측정 → 최종형 → 한계 → 닫힌 루프 계획)
- docs/design-from-papers.md: 두 논문 본문 정리와 S7 설계
- tools/utility.py: S7 오프라인 효용·대조 쌍·교훈 카드 생성(memory.sqlite에 테이블 추가, data/utility_stats.json)

## 변경 이력
- 2026-12-09: HQ 초안. 데이터 구조 확인(README·MANIFEST·meta.json·steps.npz 표본), 후보 4개와 저장 형태 4개, 측정 항목 정의
- 2026-12-09: robot_data가 판정 임계값을 정함(물체 +1cm 미만이면 잡기 실패, 운반 +3cm 후 0.5초 안 3cm 낙하면 놓침, 2초 정지, 3cm 밀림·20도 기울기면 충돌). 값과 근거, 영상 확인 7건은 data/sample_check.md. 전체 11,200 롤아웃에서 사건 34,357건
- 2026-12-09: 사용자 기준 3라벨 반영(robot_data). 사건마다 readable_as_failure·rule_evidence, 복구 묶음 data/recoveries.jsonl(방법·단계·이야기 문장), 롤아웃 요약 필드 추가. 들고 있는 바구니를 잡기 실패·충돌로 세던 오판을 영상으로 찾아 고침. 최종 성공+중간 실패 읽힘 320, 실패+읽힘 4,720, 깔끔한 성공 5,073, 시간 초과만 1,087. 복구 시도 6,173건 중 회복 1,158건
- 2026-12-09: robot_schema. 형태 지원 확인(F1만 레코드 단위, F2·F3 색인 안 됨, F4는 파일·4KB 청크 단위). S4를 실패→복구 쌍 카드로, S5 DB 연결 카드(3단계)·S6 다층 카드와 DB 층 추가(HQ 지시). MinSync 기본 임베딩(embeddinggemma + KURE-Sparse + BM25)이 이 노트북에서 분당 약 25문서라 측정은 메모리 표본(유형별 40건)으로 한다
- 2026-12-09: robot_data. RoboHarness(2603.24060v3)·Similar Is Not Useful(2611.22295v1) 본문을 읽고 S7 대조 쌍 + 효용 재정렬 추가. memory.sqlite에 효용 테이블 5개(상황 419, 대조 쌍 840, 교훈 210, 카드 4,758). eval 검증: 효용 AUC 0.836(실패 유형만 0.625), 오프라인 검색 상위 5의 회복 카드 비율 유사도 0.175 ≈ 무작위 0.180 < 효용 재정렬 0.372(own 포함이라 일부 정의상). push_correct는 성공 때만 붙는 라벨이라 권고에서 뺌
- 2026-12-09: robot_schema 측정 완료(메모리 유형별 40건 표본, 질의 220개). 추천: 짧은 카드(S5short)를 F1로 색인 + memory.sqlite 상세 + 효용 재정렬, 복구 레시피는 S7 복구 카드. F2·F3 색인 안 됨, F4는 청크 단위, S3 수치 재정렬은 hit@5를 낮춤(0.967→0.858). 결과 docs/report.md
- 2026-12-09: robot_schema S8 측정(S5short 사건 카드 + S7 한 색인). 복구적중@5 0.55 → 0.70, hit@5 en 0.983 / ko 0.633: 영어뿐인 사건 카드 때문에 한국어 질의가 S7 카드로 쏠림. 한 색인이면 사건 카드에 한국어 문장 추가 또는 색인 분리
- 2026-12-09: robot_schema S8ko 측정(사건 카드에 한국어 상황·복구 한 줄 추가 + S7 한 색인): hit@5 en/ko 0.983/0.933, 복구적중@5 0.475 → 0.70. 추천 최종형 S8ko, 팀원용 설명서 docs/schema-guide.md·html
- 2026-12-09: 발표용 움직이는 슬라이드 docs/deck/(포테이토 덱 + 등장 애니메이션). 비공개라 로컬 저장소에만 둠
- 2026-12-09: RoboHarness 12단계 설명 docs/explainers/2026-12-09-roboharness-steps.html(번역 전문 제외판). 덱·설명 페이지를 팀 브랜치 claude/robot-memory-schema에 갱신
