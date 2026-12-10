# 로봇 기억 스키마 후보 비교 보고서 (robot_schema)

2026-12-09 · 관련 스펙 [specs/memory-schema.md](../specs/memory-schema.md) · 원자료 `bench/run2/` (summary.md, summary.json, raw/)

## 결론

**추천: 검색 층은 짧은 카드(S5short 형식)를 Markdown(F1) 파일 1개 = 카드 1개로 AutoRAG lite에 색인하고, 상세·스텝 데이터는 `memory.sqlite`에서 memory_id로 가져오며, 검색 결과는 항상 효용(복구 성공·최종 성공)으로 재정렬한다. 복구 레시피용으로 S7 복구 카드(복구 쌍 + 교훈 + 대조 쌍)를 같은 짧은 형식으로 함께 넣는다. 사건 카드에는 영어·한국어 상황 문장을 둘 다 넣어 S7 카드와 언어를 맞춘다(아래 S8·S8ko 측정).**

이유(아래 표의 숫자):
1. **형식은 F1뿐이다.** lite는 .json·.jsonl을 아예 스캔하지 않고(F2·F3 색인 안 됨), .csv는 파일 또는 4KB 청크 단위라 결과 1건이 레코드 여러 개다(F4). 레코드 단위 결과가 나오는 것은 Markdown뿐이다.
2. **짧은 카드가 적중률이 같거나 높고, 색인은 4~5배 빠르다.** 200문서 기준 S5short 161초(hit@5 0.983) vs S3 668초(0.967), S2 849초(0.975), S5long 410초(0.967). MinSync 임베딩(embeddinggemma + KURE-Sparse + BM25)이 병목이라 색인 시간은 본문 길이에 거의 비례한다. 지연은 카드 형식과 무관하다(CLI p50 약 7.1~7.6초, MinSync 직접 약 2.1초).
3. **유사도만으로는 복구 레시피를 못 찾는다. 효용 재정렬이 가장 큰 개선이다.** 복구적중@5(같은 유형의 복구 성공 카드가 상위 5개에 있는가)는 유사도 순서로 0.34~0.38(S2·S3·S5)이고, 효용 재정렬로 0.61~0.73이 된다. S7에서는 유사도 상위 5개의 복구 카드 비율(0.54)이 무작위 5개(0.65)보다도 낮았고, 효용 재정렬로 0.995가 됐다. Similar Is Not Useful(LIBERO)의 결론과 같다.
4. **수치를 문장에서 빼고 수치 거리로 재정렬하는 S3 방식은 오히려 떨어졌다.** 상대 위치 + 그리퍼 폭 거리로 상위 20개를 다시 줄 세우면 hit@5가 0.967 → 0.858이다. 수치는 검색 키가 아니라 DB의 필터·검증용으로 둔다.
5. **DB 층은 싸다.** 상위 5개 카드의 상세 + recovery_steps 조회가 p50 5~25ms이고, 학습용 스텝까지 SQL 조인 1~2회로 닿는다. autorag lite에는 일반 SQLite/DB datasource가 없으므로(앱 전용 crawler datasource만 있음) memory_id로 직접 조회하는 구조가 맞다.
6. **롤아웃 카드는 검색 색인에서 뺀다.** S1(롤아웃 카드)은 hit@5 0.983, 복구적중@5 0.533으로 숫자는 좋지만, 카드 하나에 실패 사건 여러 개가 들어 있어 "같은 유형+같은 물체가 하나라도 있으면 정답"인 판정이 느슨해진 효과다. 카드가 길어 색인이 느리고(193문서 927초), 학습용 스텝까지 3번 조회해야 한다. 한 색인에 롤아웃·사건·복구를 섞은 S6은 복구 질의 성능이 가장 좋았지만(복구적중@5 0.60), 상황 질의 상위 5개의 67%를 긴 롤아웃 카드가 차지했고 색인에 2,655초가 걸렸다. 최종 성공·실패는 구조화된 값이라 DB(rollouts.final_success)로 바로 답한다.

**추천 구성을 한 색인으로 합쳐 쟀다(S8 = S5short 사건 카드 200 + S7 카드 325, 525문서).** 색인 1,266초, CLI p50 7.4초, MinSync 2.1초, DB p50 8ms로 비용은 S7 단독과 같다. 복구적중@5는 유사도 0.55 → 효용 재정렬 0.70으로 S5short 단독(0.375 → 0.733)·S7 단독(0.617 → 0.700)과 같은 수준이고, 결과 질의 hit@5는 1.0이다. 그러나 **hit@5가 영어 0.983, 한국어 0.633으로 갈렸다.** 짧은 사건 카드는 영어 문장만 있고 S7 카드에는 한국어 문장도 있어서, 한국어 상황 질의의 상위 5개가 전부 복구·대조 쌍 카드(복구 0.91, 대조 쌍 0.09, 사건 0)였다. **그래서 사건 카드에 한국어 상황 문장과 한국어 복구 한 줄을 넣은 S8ko(같은 525문서)를 다시 쟀다: hit@5 영어 0.983 / 한국어 0.933으로 회복됐다.** 한국어 질의 상위 5개의 층은 사건 0.45·복구 0.54·대조 쌍 0.01로 섞였고(S8은 사건 0), 영어는 사건 0.87·복구 0.13이다. 복구적중@5는 유사도 0.475 → 효용 재정렬 0.70(무작위 0.275), 상위 5개 복구 카드 비율은 0.24 → 0.70(무작위 0.43), 복구 질의 0.45, 결과 질의 hit@5 1.0이다. 색인은 1,477초(S8 1,266초), CLI p50 8.8초·MinSync 2.4초는 다른 워커와 동시 실행이라 S8보다 조금 느리게 나왔다. **추천 최종형은 S8ko다: 한국어 한 줄을 넣은 짧은 사건 카드 + S7 카드를 한 색인에.** 사건 색인과 복구 색인을 나눠 질의하는 구성은 재지 않았다(한계 절).

해커톤 당일에 주의할 것:
- 색인이 느리다(이 노트북에서 짧은 카드 약 0.8초/문서, 긴 카드 3~6초/문서). 메모리 전체(사건 2.7만, 복구 4.7천)를 짧은 카드로 색인하면 수 시간이다. 미리 색인한 AUTORAG_HOME을 가져가거나, 복구 카드(4,758건)만 먼저 색인한다.
- CLI를 매번 띄우면 질의당 7초다. 상주 프로세스(MCP·서버)로 부르거나 MinSync를 직접 부른다.
- Git Bash에서는 MinSync 자동 설치가 실패한다(README "준비").

<details><summary>질문: "DB에 자세히 저장하고 RAG는 검색 층"으로 하면 무엇이 좋아지나?</summary>
색인 비용과 학습 재사용 두 가지가 좋아진다. 색인 시간은 본문 길이에 비례하므로 카드를 짧게(상황 문장 + 3라벨 + 복구 한 줄 + memory_id) 두면 S3·S2보다 4~5배 빨리 색인되고, hit@5는 떨어지지 않았다(0.983). 상세 수치·복구 스텝은 memory.sqlite에서 10ms대에 가져오고, 복구 카드는 recovery_id 한 번으로 학습용 스텝(recovery_steps)에 닿는다.
</details>

<details><summary>질문: RoboHarness·Similar Is Not Useful을 따르면 무엇이 달라지나?</summary>
효용 재정렬과 대조 쌍이 들어간다. 우리 데이터에서도 유사도 상위 5개는 복구 성공 카드 비율이 무작위와 비슷하거나 낮았고(S7 0.54 vs 무작위 0.65), 기록된 결과로 만든 오프라인 효용으로 다시 줄 세우면 0.99가 됐다. 대조 쌍·교훈 카드(S7)는 같은 상황의 DO/AVOID를 한 번에 보여 준다. 단, 오늘 잰 것은 "효용 높은 카드를 찾아 주는가"까지이고, 그 카드로 실제 복구가 더 잘 되는지(닫힌 루프 효용)는 해커톤 당일 측정 항목이다.
</details>

<details><summary>질문: 결과적으로 어떻게 스키마 짜는 게 낫지?</summary>
검색 층과 DB 층을 나누고, 검색 결과는 효용으로 다시 줄 세운다.

- **검색 층(AutoRAG lite, .md 파일 1개 = 카드 1개)**
  - 짧은 사건 카드(S5short 형식): 상황 문장 + 3라벨(최종 결과, 중간 실패로 읽히는지, 복구 여부) + 복구 방법 한 줄 + memory_id. 200문서 색인 161초, hit@5 0.983.
  - S7 카드: 복구 쌍 카드(recovery_id), 교훈 카드(상황별 "방법 N번 중 M번 회복"), 대조 쌍 카드(같은 상황의 성공 DO / 실패 AVOID). 복구 레시피 질의를 맡는다.
  - 롤아웃 카드는 넣지 않는다. S6에서 상황 질의 상위 5개의 67%를 차지했고 색인도 가장 느렸다(553문서 2,655초).
- **DB 층(memory.sqlite)**: rollouts, events, recoveries, recovery_steps와 효용 테이블(card_utility, lessons, contrast_pairs 등). 수치(상대 위치, 그리퍼 폭), 최종 성공 여부, 학습용 스텝은 여기에만 둔다. 조회 p50 5~28ms.
- **검색 흐름**: AutoRAG에서 상위 20개 → card_utility.utility(또는 recovered·최종 성공)로 재정렬 → 상위 5개 + 같은 상황의 교훈 1개 + 대조 쌍 1~2개를 오케스트레이터에 → memory_id로 DB에서 상세와 recovery_steps를 가져온다(복구 카드는 1번, 사건 카드는 SQL 조인 1회).

한 색인으로 합친 S8을 재 보니 영어 질의는 그대로(hit@5 0.983)였지만 한국어 질의는 0.633으로 떨어졌다. 사건 카드가 영어뿐이라 한국어 질의가 한국어 문장이 있는 S7 카드로만 쏠렸기 때문이다. 사건 카드에 한국어 상황 문장과 복구 한 줄을 더한 S8ko에서는 한국어 hit@5가 0.933으로 돌아왔다. 그래서 사건 카드는 영어·한국어 두 줄로 쓴다.
</details>

## 결과표

메모리 = 실패 유형별 40건 표본(조합당 160~553문서), 질의 = eval 상황 질의 120개(영어·한국어), 복구 질의 60개, 결과 질의 40개. 색인·지연은 조합 하나씩 순차 측정. 열 정의는 "측정 방법" 참고.


| combo | 상태 | 문서 | 색인 s | 스토어 MB | 홈 MB | CLI 콜드 ms | CLI p50 ms | CLI p95 ms | minsync p50 ms | minsync p95 ms | DB p50 ms | hit@5 (en/ko) | hit@5 재정렬 | 복구적중@5 | 정답 있음 | CLI 일치 | 학습 스텝까지 조회 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1-F1 | 레코드 단위 | 193 | 927 | 0.531 | 9.127 | 7337 | 7282 | 7384 | 2122 | 2164 | 28 | 0.983 (0.983/0.983) |  | 0.533 | 1.000 | 0.800 | 3 (롤아웃 → recoveries 검색 → recovery_steps) |
| S1-F2 | 색인 안 됨 | 193 | 12 | 0.562 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 3 (롤아웃 → recoveries 검색 → recovery_steps) |
| S1-F3 | 색인 안 됨 | 193 | 12 | 0.538 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 3 (롤아웃 → recoveries 검색 → recovery_steps) |
| S2-F1 | 레코드 단위 | 200 | 849 | 0.434 | 8.343 | 7296 | 7085 | 7627 | 2068 | 2116 | 11 | 0.975 (0.967/0.983) | 0.833 | 0.358 | 0.983 | 0.900 | 2 (사건 → recovery_id → recovery_steps) |
| S2-F2 | 색인 안 됨 | 200 | 12 | 0.470 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 2 (사건 → recovery_id → recovery_steps) |
| S2-F3 | 색인 안 됨 | 200 | 12 | 0.445 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 2 (사건 → recovery_id → recovery_steps) |
| S3-F1 | 레코드 단위 | 200 | 668 | 0.397 | 7.000 | 7274 | 7173 | 7324 | 2114 | 2212 | 12 | 0.967 (0.950/0.983) | 0.858 | 0.342 | 0.983 | 1.000 | 2 (사건 → recovery_id → recovery_steps) |
| S3-F2 | 색인 안 됨 | 200 | 12 | 0.423 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 2 (사건 → recovery_id → recovery_steps) |
| S3-F3 | 색인 안 됨 | 200 | 12 | 0.404 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 2 (사건 → recovery_id → recovery_steps) |
| S3-F4 | 파일·청크 단위(레코드 여러 개) | 200 | 641 | 0.362 | 6.555 | 7263 | 7198 | 7312 | 2106 | 2166 | 14 | 0.950 (0.950/0.950) | 0.858 | 0.333 | 0.983 | 0.500 | 2 (사건 → recovery_id → recovery_steps) |
| S4-F1 | 레코드 단위 | 160 | 905 | 0.426 | 8.376 | 7229 | 7094 | 7431 | 2074 | 2116 | 4.941 | 0.650 (0.650/0.650) | 0.650 | 0.675 | 0.700 | 0.800 | 1 (recovery_id → recovery_steps) |
| S4-F2 | 색인 안 됨 | 160 | 12 | 0.496 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 1 (recovery_id → recovery_steps) |
| S4-F3 | 색인 안 됨 | 160 | 12 | 0.431 | 0.010 |  |  |  |  |  |  |  |  |  |  |  | 1 (recovery_id → recovery_steps) |
| S5short-F1 | 레코드 단위 | 200 | 161 | 0.098 | 3.205 | 7218 | 7084 | 7554 | 2098 | 2137 | 14 | 0.983 (0.983/0.983) | 0.850 | 0.375 | 0.983 | 1.000 | 2, SQL 1회 조인 |
| S5medium-F1 | 레코드 단위 | 200 | 300 | 0.205 | 4.051 | 7135 | 7119 | 7208 | 2093 | 2166 | 12 | 0.967 (0.967/0.967) | 0.842 | 0.367 | 0.983 | 1.000 | 2, SQL 1회 조인 |
| S5long-F1 | 레코드 단위 | 200 | 410 | 0.252 | 5.960 | 7176 | 7163 | 7252 | 2101 | 2177 | 14 | 0.967 (0.967/0.967) | 0.858 | 0.358 | 0.983 | 1.000 | 2, SQL 1회 조인 |
| S6-F1 | 레코드 단위 | 553 | 2655 | 1.410 | 26 | 7870 | 7563 | 7649 | 2152 | 2186 | 25 | 0.983 (0.967/1.000) | 0.867 | 0.492 | 1.000 | 0.900 | 층에 따라 1~3 |
| S7-F1 | 레코드 단위 | 325 | 1219 | 0.613 | 12 | 7569 | 7439 | 8385 | 2124 | 2182 | 7.531 | 0.658 (0.683/0.633) | 0.675 | 0.617 | 0.700 | 0.800 | 1 (recovery_id → recovery_steps) |
| S8-F1 | 레코드 단위 | 525 | 1266 | 0.713 | 16 | 7463 | 7360 | 7498 | 2095 | 2152 | 7.918 | 0.808 (0.983/0.633) | 0.775 | 0.550 | 0.983 | 1.000 | 사건 카드 SQL 조인 1회, 복구 카드 1 |
| S8ko-F1 | 레코드 단위 | 525 | 1477 | 0.777 | 16 | 10351 | 8777 | 9857 | 2411 | 2747 | 15 | 0.958 (0.983/0.933) | 0.883 | 0.475 | 0.983 | 1.000 | 사건 카드 SQL 조인 1회, 복구 카드 1 |

| combo | 복구카드 비율: 유사도 상위5 | 효용 재정렬 상위5 | 무작위 5 | 복구적중@5: 유사도 | 효용 | 무작위 | 복구질의 복구적중@5 | 결과질의 hit@5 | 상위5 층(상황) | 상위5 층(복구) | 상위5 층(결과) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S1-F1 | 0.362 | 0.915 | 0.205 | 0.533 | 0.767 | 0.258 | 0.600 | 0.750 | rollout:1.00 | rollout:1.00 | rollout:1.00 |
| S2-F1 | 0.122 | 0.328 | 0.088 | 0.358 | 0.608 | 0.033 | 0.300 | 0.650 | event:1.00 | event:1.00 | event:1.00 |
| S3-F1 | 0.118 | 0.345 | 0.088 | 0.342 | 0.633 | 0.033 | 0.317 | 0.700 | event:1.00 | event:1.00 | event:1.00 |
| S3-F4 | 0.143 | 0.353 | 0.088 | 0.333 | 0.525 | 0.033 | 0.300 | 0.750 | event:1.00 | event:1.00 | event:1.00 |
| S4-F1 | 0.507 | 0.988 | 0.468 | 0.675 | 0.767 | 0.333 | 0.550 | 1.000 | recovery:1.00 | recovery:1.00 | recovery:1.00 |
| S5short-F1 | 0.158 | 0.408 | 0.088 | 0.375 | 0.733 | 0.033 | 0.350 | 0.550 | event:1.00 | event:1.00 | event:1.00 |
| S5medium-F1 | 0.143 | 0.380 | 0.088 | 0.367 | 0.650 | 0.033 | 0.367 | 0.700 | event:1.00 | event:1.00 | event:1.00 |
| S5long-F1 | 0.158 | 0.375 | 0.088 | 0.358 | 0.608 | 0.033 | 0.333 | 0.700 | event:1.00 | event:1.00 | event:1.00 |
| S6-F1 | 0.315 | 0.847 | 0.262 | 0.492 | 0.767 | 0.217 | 0.600 | 0.800 | event:0.25 recovery:0.08 rollout:0.67 | event:0.44 recovery:0.22 rollout:0.35 | recovery:0.01 rollout:0.99 |
| S7-F1 | 0.543 | 0.995 | 0.653 | 0.617 | 0.700 | 0.483 | 0.517 | 1.000 | lesson:0.00 pair:0.09 recovery:0.91 | pair:0.02 recovery:0.98 | pair:0.02 recovery:0.98 |
| S8-F1 | 0.400 | 0.777 | 0.428 | 0.550 | 0.700 | 0.275 | 0.483 | 1.000 | event:0.43 pair:0.04 recovery:0.53 | event:0.56 recovery:0.44 | pair:0.02 recovery:0.98 |
| S8ko-F1 | 0.238 | 0.697 | 0.428 | 0.475 | 0.700 | 0.275 | 0.450 | 1.000 | event:0.66 pair:0.01 recovery:0.33 | event:0.70 recovery:0.30 | pair:0.02 recovery:0.98 |


F2·F3 조합은 S1~S4 모두 scanned=0(색인 안 됨). F4는 시간 때문에 S3-F4만 대표로 쟀다. S3 행이 약 2KB라 4KB 청크에 1~2행씩 들어가 결과 1건당 레코드 1.06개였고, hit@5 0.95로 F1(0.967)과 비슷했다. 다만 CLI와 MinSync 직접 결과의 상위 5개 일치율이 0.5로 낮고(청크 안 여러 행을 펼치는 순서 차이), 짧은 카드(S5short, 약 0.5KB)를 CSV에 넣으면 청크 하나에 7~8행이 섞여 레코드 단위 검색이 깨진다. F4로 얻는 이득(파일 수 10개)은 색인 시간에 영향이 없었다(641초 vs 668초). S8은 추천 구성을 한 색인으로 합친 것(S5short 사건 카드 200 + S7 카드 325)이다. 한국어 hit@5가 0.633으로 낮은 이유는 결론 절 참고. S8ko는 S8의 사건 카드에 한국어 상황 문장과 복구 한 줄을 더한 것이다.

## 측정 방법

- 데이터: robot_data 최종본(2026-12-09 09:37, 롤아웃 11,200 / 사건 34,256 / 복구 6,173, `memory.sqlite` 554MB). `bench/data_snapshot/`에 복사해 고정했다.
- 메모리(색인 대상): split == memory만 쓴다. MinSync 임베딩이 이 노트북에서 분당 약 25문서라 전체(사건 2.7만 건)는 조합 하나에 수 시간이 걸린다. 그래서 실패 유형별 40건을 해시 순으로 뽑은 표본(사건 200건)을 모든 후보의 공통 바탕으로 쓴다. S1은 그 사건이 속한 롤아웃 193개, S4는 복구 시도를 (실패 유형 × 복구 여부)별 20건씩 뽑은 160건, S6은 S1+S2+S4 553건, S7은 S4 160건 + 그 상황 키의 교훈 77건 + 대조 쌍 88건.
- 질의(eval 분할에서 자동 생성, 메모리와 init_state가 겹치지 않음):
  - 상황 질의 120개: 실패 유형별 12건 × `situation_en`, `situation_ko`. 문장의 시각(`t=3.4s`, `3.4초`)은 지웠다(관련 연구 "Memory Just a Clock").
  - 복구 질의 60개: `how did the robot recover after: <situation_en>`.
  - 결과 질의 40개: eval 롤아웃을 (태스크, 최종 성공·실패)별 2개씩, `<task_language>. final outcome: <success|failure>`.
- 지표:
  - hit@5: 상위 5개 안에 같은 failure_type + 같은 target_object 카드가 있는 비율(상황 질의).
  - 복구적중@5: 상위 5개 안에 같은 failure_type이면서 복구에 성공한 카드가 있는 비율(= 복구 레시피를 찾아 주는가).
  - 복구카드 비율: 상위 5개 중 복구 성공 카드의 비율. 유사도 순서 그대로 / 효용 재정렬 / 무작위 5개를 비교한다. 효용 재정렬은 상위 20개를 (복구 성공, 최종 성공) 우선으로 다시 줄 세운다. S7은 robot_data의 `card_utility.utility`(같은 상황 묶음의 복구율·최종 성공률·회복 시간으로 만든 오프라인 효용)로 줄 세운다. S8·S8ko(사건 카드 + S7 카드 한 색인)는 두 점수를 한 줄로 섞기 위해 사건 카드에도 같은 눈금의 점수를 붙였다: `0.6 × 복구 성공 + 0.3 × 최종 성공`(0, 0.3, 0.6, 0.9 중 하나, `tools/build_stores.py`의 EVENT_UTILITY_*). card_utility.utility의 가중치(복구율 0.6 + 시도당 최종 성공률 0.3 + 회복 속도 0.1)에서 사건 한 건으로는 알 수 없는 회복 속도 항만 뺀 것이다. S7 카드 효용은 중앙값 0.03, 최대 0.95라 복구한 사건 카드(0.6·0.9)는 대부분의 복구 카드보다 위에, 복구 못 한 사건 카드(0·0.3)는 아래에 선다. 동점은 유사도 순서를 유지한다.
  - 결과질의 hit@5: 상위 5개 안에 같은 태스크·같은 최종 결과 카드가 있는 비율.
  - S3 재정렬: 상위 20개를 `rel_pos_obj_minus_eef`(3) + `gripper_width`의 유클리드 거리로 다시 줄 세운 hit@5.
- 지연: 조합마다 새 홈에서 `lite refresh --full` 한 번(색인 시간), 바로 뒤 CLI `lite retrieve --top-k 5 --json` 콜드 1회 + 웜 20회(고정 영어 질의 5개를 돌림), 같은 방식으로 `minsync query --mode hybrid` 직접 호출, 상위 5개 memory_id로 SQLite 조회(`tools/dblookup.py`: events → recoveries → recovery_steps). 색인과 지연은 한 번에 한 조합씩 순차로 쟀다(다른 워커는 같은 기계에서 계속 돌았다).
- 적중률 질의는 시간 때문에 CLI 대신 같은 색인에 `minsync query --mode hybrid -k 20`을 3개 병렬로 보냈다. lite retrieve 결과는 `method: minsync-hybrid`이고, 조합마다 상황 질의 10개를 CLI로도 돌려 상위 5개가 같은지 확인했다("CLI 일치" 열).

<details><summary>질문: 테스트 결과는 어떤 과정으로 한 거야?</summary>
다섯 단계로 했다.

1. **형식 시험**: 가짜 표본 5건을 .md/.json/.jsonl/.csv로 만들어 형식마다 따로 색인했다. .md만 레코드 1건 = 결과 1건이었고, .json·.jsonl은 색인되지 않았으며, .csv는 파일·청크 단위였다(`tools/probe_formats.py`).
2. **표본**: MinSync 임베딩이 분당 약 25문서라 전체(사건 2.7만)는 못 넣는다. memory 분할에서 실패 유형별 40건(사건 200건)을 해시 순으로 뽑아 모든 후보의 공통 바탕으로 썼다(S1 193, S4 160, S6 553, S7 325문서).
3. **조합별 새 홈에서 색인·지연**: 조합마다 AUTORAG_HOME을 새로 만들어 `lite refresh --full` 시간을 재고, 바로 CLI retrieve 콜드 1회 + 웜 20회, MinSync 직접 호출, SQLite 조회 지연을 쟀다. 한 번에 한 조합씩 순차로.
4. **eval 질의 자동 생성**: memory와 init_state가 겹치지 않는 eval 분할에서 상황 질의 120개(유형별 12건 × 영어·한국어, 시각 제거), 복구 질의 60개, 결과 질의 40개를 규칙으로 만들었다.
5. **채점**: 질의마다 상위 20개를 받아 memory_id로 바꾸고, 정답 키(`stores/_keys/`)로 hit@5, 복구적중@5(유사도 순서·효용 재정렬·무작위 5개), S3 수치 재정렬, 상위 5개 층 분포를 계산했다(`tools/bench.py`, `tools/summarize.py`).
</details>

<details><summary>질문: 판단 기준은 뭐고?</summary>
여섯 가지를 이 순서로 봤다.

1. **레코드 단위 색인(통과 조건)**: 결과 1건이 카드 1건이어야 memory_id로 DB를 찾아갈 수 있다. F1(.md)만 통과했다.
2. **hit@5**: 같은 실패 유형 + 같은 대상 물체가 상위 5개에 있는가. S1·S2·S3·S5·S6이 0.967~0.983으로 천장 근처라 차이가 질의 2~3개 수준이므로 동점으로 봤다.
3. **복구적중@5(순위를 가른 지표)**: 같은 유형의 복구 성공 카드가 상위 5개에 있는가. 유사도 순서 0.34~0.62, 효용 재정렬 0.61~0.77, 무작위 0.03~0.48.
4. **색인 시간**: 200문서 기준 161초(S5short)~849초(S2). 본문 길이에 비례한다.
5. **지연**: CLI p50 7.1~7.6초, MinSync 직접 약 2.1초로 형식과 무관했다. 그래서 순위에는 쓰지 않았다.
6. **학습 스텝까지 조회 수**: 카드에서 recovery_steps까지 1번(S4·S7)~3번(S1).

주의: 효용 재정렬 수치는 자기참조다. 기록된 recovered 값(S7은 그 값으로 만든 card_utility.utility)으로 줄 세운 뒤 같은 recovered 값으로 채점하므로, 재정렬 후 수치가 높은 것은 거의 정의상 당연하다. 효용이 처음 보는 상황에도 통한다는 독립 근거는 robot_data의 eval 분할 검증 하나뿐이다: memory 분할로 만든 효용이 eval의 복구 성공을 AUC 0.836으로 맞혔고, 실패 유형 비율만 쓰면 0.625였다(`data/utility_stats.json`). 그 카드로 실제 복구가 더 잘 되는지는 해커톤 당일 닫힌 루프로 재야 한다.
</details>

## 학습 재사용성

| 후보 | 카드에서 학습용 스텝까지 | 근거 |
|---|---|---|
| S1 롤아웃 | 3번: 롤아웃 → 그 롤아웃의 recoveries → recovery_steps | 카드에 복구 구간 경계가 없다 |
| S2·S3 사건 | 2번: 사건(events.recovery_id) → recovery_steps | 사건이 복구 묶음의 첫 사건일 때만 바로 닿는다 |
| S4 복구 쌍 | 1번: recovery_id → recovery_steps | 카드 단위 = 학습 구간 단위 |
| S5 DB 연결 | 2번이지만 SQL 조인 1회, 10ms대 | 상위 5개 중 recovery_steps에 닿은 카드 비율을 "스텝 도달"로 쟀다 |
| S6 다층 | 층에 따라 1~3번 | 복구 층 카드만 1번 |
| S7 대조 쌍 | 복구 카드 1번, 대조 쌍은 성공·실패 recovery_id 2개로 각각 1번 | 성공(DO)·실패(AVOID) 구간을 짝으로 꺼낼 수 있다 |
| S8·S8ko 사건 + S7 한 색인 | 사건 카드는 SQL 조인 1회, 복구 카드는 1번 | 상위 5개 중 스텝 도달 0.90(S8), 0.85(S8ko) |

recovery_steps 한 행 = 한 스텝(eef 위치·자세, 그리퍼, 대상 물체 위치·자세, 7차원 액션, reward, done, is_success, goal_true_json)이고, 복구 구간 앞뒤 20스텝 여유를 포함한다(robot_data, `data/train_export/README.md`). 강화학습 상위 정책 재학습에 넘길 때는 카드 → recovery_id → recovery_steps가 가장 짧은 경로다.

## 관련 연구

자세한 정리는 [docs/related-work.md](related-work.md)와 [docs/design-from-papers.md](design-from-papers.md)(robot_data가 두 논문 본문을 읽고 쓴 설계)에 있다. 이 보고서의 측정에 직접 쓴 것만 적는다.

- **Similar Is Not Useful** (arXiv 2611.22295, LIBERO): 유사도 상위 5개 시연(55.7%)보다 효용 상위 5개(66.4%)가 성공률이 높고, 유사도는 무작위(55.5%)와 차이가 없었다. → 이 보고서의 "효용 재정렬" 열과 S7. 우리 결과도 같은 방향이다(아래 결과).
- **RoboHarness** (arXiv 2603.24060, IROS 2026): 성공 기억과 실패 기억을 함께 꺼내 오케스트레이터가 비교하는 대조형 이중 기억, 실행 기록을 정제하는 오프라인 기억 통합. → S4(실패→복구 쌍), S7(대조 쌍·교훈 카드), S5(원본 대신 정제된 짧은 카드).
- **Is Your Robot's Memory Just a Clock?** (arXiv 2611.14488): 시간 균등 기억은 유령 진전을 낳는다. → 카드 본문과 질의에서 스텝 번호·시각을 뺐다(머리말 메타데이터의 evidence 스텝 범위는 남아 있다. F1은 머리말도 본문으로 색인되므로 완전히 빼려면 머리말을 사이드 파일로 옮겨야 한다).
- STRAP(ICLR 2025)·DAgger·RACER: 복구 하위 궤적을 학습 데이터로 쓰는 근거 → "학습 재사용성" 열.

## 한계

- 표본이 작다(조합당 160~553문서). hit@5가 0.97 근처에 몰려 S1·S2·S3·S5 사이 차이는 질의 2~3개 수준이다. 순위를 가르는 지표는 복구적중@5, 색인 시간, 지연이다.
- hit@5의 정답 정의가 (failure_type, target_object)라 S4·S7은 불리하다. S4·S7 카드의 target_object는 "회복할 때 들린 물체"이고, timeout·stall은 복구 묶음이 없어 정답이 메모리에 없다("정답 있음" 열).
- 안 잰 대안: 사건 색인(짧은 카드)과 복구 색인(S7)을 나눠 두 AUTORAG_HOME에 각각 질의하고 결과를 합치는 구성. 언어가 섞여 한쪽 카드로 쏠리는 문제(S8)는 구조적으로 없지만, 질의당 검색이 두 번이고 두 결과를 합치는 규칙을 따로 정해야 한다. 이번에는 재지 않았다.
- 효용은 기록된 결과로 만든 오프라인 근사다. 논문 방식의 닫힌 루프 효용(검색한 카드를 실제로 써서 복구가 되는지)은 시뮬레이터를 다시 돌려야 해서 하지 않았다. 해커톤 당일 측정 항목으로 넘긴다.
- CLI 지연(약 7초)은 대부분 node 시작 비용이라 카드 형식과 무관하다. 서비스에서는 상주 프로세스로 불러야 하며, 그 경우의 지연은 minsync 직접 호출(약 2초, 임베딩 모델 적재 포함)이 상한에 가깝다.
- 기계 부하: 같은 노트북에서 다른 워커와 사용자 앱이 함께 돌았다. 색인 시간은 ±수십 % 흔들릴 수 있다.


## 형태 지원

가짜 표본 5건(`FAKE-001`~`FAKE-005`, 본문에 `FAKE SAMPLE`/`가짜 표본` 표시)을 F1~F4로 만들어(`tools/make_probe.py`) 형태마다 별도 AUTORAG_HOME에 `autorag lite init → refresh --full → retrieve --top-k 5 --json`으로 확인했다(`tools/probe_formats.py`, 원자료 `bench/probe_formats.json`).

| 형태 | 색인 | 레코드 = 결과 1건? | 비고 |
|---|---|---|---|
| F1 Markdown + YAML 머리말 (.md) | 됨 (scanned=5) | 예. 파일 1개 = 청크 1개 = 결과 1건 | 머리말까지 본문으로 들어가 검색됨. 세 질의 모두 1위가 정답 |
| F2 JSON 파일 (.json) | **색인 안 됨** (scanned=0) | - | lite 파서가 `data` 그룹(json, jsonl, yaml, toml, xml)을 스캔하지 않음 |
| F3 JSONL 묶음 (.jsonl) | **색인 안 됨** (scanned=0) | - | F2와 같은 이유 |
| F4 CSV 표 (.csv) | 됨 (scanned=1) | **아니오**. 파일 전체가 마크다운 표 1개로 변환되어 결과 1건 | 내용이 `[sheet!A1:F1] ...` 셀 범위 표기로 들어감. 행이 많으면 크기 기준으로 여러 청크로 나뉘지만 청크 = 여러 행이라 레코드 단위가 아님 |

결과 한 건에 들어 있는 것: `source`(원본 절대 경로), `score`(0~1, 질의 안 상대값), `metadata.lineNumber/lineEnd`(청크의 줄 범위), `metadata.sourceChunkCount`, `metadata.method`(`minsync-hybrid`), `content`(청크 원문 전체, 앞에 내부 경로 한 줄). memory_id는 경로(F1 파일명)나 본문에서 다시 읽어야 한다. 별도 메타데이터 필터는 없다.

측정 환경에서 확인한 사실:
- AutoRAG lite 색인은 MinSync(v0.7.10, 약 400MB 바이너리)를 워크스페이스마다 `<workspace>/.autorag/bin/minsync.exe`에 자동 설치하는데, Git Bash에서 실행하면 GNU tar가 `C:` 경로를 원격 호스트로 해석해 설치가 실패한다. 한 번 받아 `bench/homes/_bin/`에 두고 각 홈에 하드링크한다(`tools/lite.py`). 크기 측정에서는 이 바이너리를 뺀다.
- 기본 설정은 Everything(파일 이름 색인기)도 띄워 홈마다 상주 프로세스가 남는다. 측정에서는 config에 `everything:false`, `fsearch:false`를 넣어 끈다.
- `autorag --version`만 해도 약 11초가 걸린다(측정 시점 다른 워커와 동시 실행). CLI `retrieve` 1회 약 8~14초 중 대부분이 CLI 시작 비용이고, 같은 색인에 `minsync query`를 직접 부르면 약 3초다. 서비스에서는 CLI를 매번 띄우지 말고 상주 프로세스(MCP·서버)로 불러야 한다. 벤치는 두 지연을 모두 적는다.
- lite는 "임베딩 백엔드 없음, 키워드 검색만" 경고를 내지만, 실제로는 MinSync가 자체 임베더로 하이브리드 검색을 한다. 워크스페이스 `.minsync/config.toml` 기준 dense `native:google/embeddinggemma-2`(768차원, LanceDB) + sparse `native:nlpai-lab/KURE-Sparse-nano` + 다국어 BM25, 청크는 `line-cdc` 최대 4,096자다. 이 임베딩을 CPU로 돌리는 것이 색인 시간의 대부분이다(측정 중 minsync가 CPU 약 4코어, 메모리 약 1.8GB). lite retrieve 결과의 method는 `minsync-hybrid`다.

결론: 레코드 단위 검색이 되는 형태는 F1뿐이다. F2·F3은 결과표에 "색인 안 됨"으로 적고, F4는 "색인되지만 레코드 단위 아님"으로 측정은 하되 적중률은 청크 안 행을 순서대로 펼쳐 상위 5개 레코드로 계산한다. JSON을 쓰고 싶다면 같은 JSON을 .md(코드 블록) 또는 .txt로 저장하는 변형이 필요하다. S3 수치 사이드카는 색인 대상이 아니므로 JSONL/CSV 그대로 쓴다.


## 기억 한 건 예시 카드

같은 실패 하나(조건 C1s07, 태스크 8 "두 모카포트를 스토브에", init state 8, 사건 e00: 투입 단계에서 그리퍼가 일찍 열려 모카포트가 떨어짐 → 6.8초 뒤 다시 잡아 회복)를 후보마다 어떻게 저장하는지 보여 준다. F1 파일 그대로다(머리말 포함).

### S1 에피소드 카드

```markdown
---
memory_id: "C1s07_t08_i08"
schema: "S1"
task_id: 8
task_language: "put both moka pots on the stove"
condition: "C1s07"
init_state_id: 8
split: "memory"
compat: {"lerobot": "0.7.0", "mujoco": "3.2.6", "robosuite": "1.4.0", "policy_repo": "lerobot/smolvla_libero", "policy_revision": "a24f1f380461b665158d52acd140152c79e8b36d"}
outcome: "failure"
failure_tags: ["drop", "timeout"]
failure_counts: {"drop:moka_pot_2": 1, "timeout:moka_pot_2": 1}
success_step: null
episode_length: 520
n_finger_contacts: 730
n_events: 2
labels: {"final_outcome": "failure", "mid_failure_readable": "medium", "recovered": true, "recovery_how": "after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s"}
evidence: {"zip_member_prefix": "C1s07/libero10_t08_i08/", "exterior": "C1s07/libero10_t08_i08/exterior.mp4", "wrist": "C1s07/libero10_t08_i08/wrist.mp4", "steps": "C1s07/libero10_t08_i08/steps.npz", "step_start": 0, "step_end": 520}
---
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
Task: put both moka pots on the stove.
Outcome: failure.
Failures: object dropped on moka pot x1; timed out on moka pot x1.
- gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later
- episode timed out at 26s with 2/3 goals done; unfinished moka pot is 17cm behind, 22cm right, 13cm below of gripper; phase approach

결과: 실패.
실패: moka pot 놓침 1회; moka pot 시간 초과 1회.
- 그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 4cm 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 3cm 아래로 6cm; 단계 투입; 이후 회복함
- 26초 제한 시간 초과, 목표 3개 중 2개 달성; 남은 모카포트는 그리퍼 기준 뒤로 17cm 오른쪽으로 22cm 아래로 13cm; 단계 접근
```

### S2 실패 사건 카드

```markdown
---
memory_id: "C1s07_t08_i08_e00"
schema: "S2"
rollout_id: "C1s07_t08_i08"
task_id: 8
task_language: "put both moka pots on the stove"
condition: "C1s07"
init_state_id: 8
split: "memory"
compat: {"lerobot": "0.7.0", "mujoco": "3.2.6", "robosuite": "1.4.0", "policy_repo": "lerobot/smolvla_libero", "policy_revision": "a24f1f380461b665158d52acd140152c79e8b36d"}
outcome: "failure"
failure_type: "drop"
target_object: "moka_pot_2"
phase: "place"
t_sec: 9.85
gripper_closed: false
gripper_width: 0.0224
rel_pos_obj_minus_eef: [-0.0003, 0.0311, -0.0626]
obj_height_delta: -0.0403
eef_speed: 0.0904
contacts_in_window: ["finger~moka_pot_2:6"]
recovered_later: true
recovery_step: 334
recovery_actions_summary: "after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s"
labels: {"final_outcome": "failure", "mid_failure_readable": "medium", "recovered": true, "recovery_how": "after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s"}
evidence: {"zip_member_prefix": "C1s07/libero10_t08_i08/", "exterior": "C1s07/libero10_t08_i08/exterior.mp4", "wrist": "C1s07/libero10_t08_i08/wrist.mp4", "steps": "C1s07/libero10_t08_i08/steps.npz", "step_start": 197, "step_end": 227}
---
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later
Failure: object dropped on moka pot during place phase, task: put both moka pots on the stove.
Gripper open (width 2.2cm); object relative to gripper: 0cm behind, 3cm left, 6cm below; object height change -4.0cm.
Recovered later: yes.

그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 4cm 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 3cm 아래로 6cm; 단계 투입; 이후 회복함
실패: moka pot 놓침, 단계 투입. 이후 회복: 함.
```

### S3 문장 카드 (수치는 사이드카)

```markdown
---
memory_id: "C1s07_t08_i08_e00"
schema: "S3"
rollout_id: "C1s07_t08_i08"
task_id: 8
task_language: "put both moka pots on the stove"
condition: "C1s07"
init_state_id: 8
split: "memory"
compat: {"lerobot": "0.7.0", "mujoco": "3.2.6", "robosuite": "1.4.0", "policy_repo": "lerobot/smolvla_libero", "policy_revision": "a24f1f380461b665158d52acd140152c79e8b36d"}
outcome: "failure"
failure_type: "drop"
target_object: "moka_pot_2"
phase: "place"
recovered_later: true
numeric_ref: "sidecar.jsonl#C1s07_t08_i08_e00"
labels: {"final_outcome": "failure", "mid_failure_readable": "medium", "recovered": true, "recovery_how": "after dropping it, moved ahead, left, below toward the moka pot, regrasped and lifted the moka pot, recovered in"}
evidence: {"zip_member_prefix": "C1s07/libero10_t08_i08/", "exterior": "C1s07/libero10_t08_i08/exterior.mp4", "wrist": "C1s07/libero10_t08_i08/wrist.mp4", "steps": "C1s07/libero10_t08_i08/steps.npz", "step_start": 197, "step_end": 227}
---
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
gripper opened too early and the moka pot fell without reaching the goal; moka pot left, below of gripper when it fell; phase place; recovered later
Failure: object dropped on moka pot during place phase, task: put both moka pots on the stove.
Recovered later: yes.

그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 아래로 ; 단계 투입; 이후 회복함
실패: moka pot 놓침, 단계 투입. 이후 회복: 함.
```

### S4 실패→복구 쌍 카드

```markdown
---
memory_id: "C1s07_t08_i08_r00"
schema: "S4"
rollout_id: "C1s07_t08_i08"
event_id: "C1s07_t08_i08_e00"
task_id: 8
task_language: "put both moka pots on the stove"
condition: "C1s07"
init_state_id: 8
split: "memory"
compat: {"lerobot": "0.7.0", "mujoco": "3.2.6", "robosuite": "1.4.0", "policy_repo": "lerobot/smolvla_libero", "policy_revision": "a24f1f380461b665158d52acd140152c79e8b36d"}
outcome: "failure"
failure_context: {"failure_type": "drop", "target_object": "moka_pot_1", "phase": "place", "rel_pos_before": [0.0792, 0.5527, -0.0993], "gripper_width": 0.0224}
recovery: {"method": "reapproach", "attempts": 2, "recovered": true, "seconds_to_recover": 6.85, "outcome_after": false, "phases": [{"name": "approach", "step_start": 227, "step_end": 314, "gripper": "open", "eef_delta": [0.0263, 0.4772, -0.1615], "obj_delta": [0.002, 0.0021, 0.0008]}, {"name": "grasp_lift", "step_start": 315, "step_end": 334, "gripper": "close", "eef_delta": [0.0106, -0.0125, 0.0402], "obj_delta": [-0.0043, -0.0156, 0.0356]}], "planning_code": "", "vla_prompt": "", "trace": []}
labels: {"final_outcome": "failure", "mid_failure_readable": "medium", "recovered": true, "recovery_how": "reapproach"}
evidence: {"zip_member_prefix": "C1s07/libero10_t08_i08/", "exterior": "C1s07/libero10_t08_i08/exterior.mp4", "wrist": "C1s07/libero10_t08_i08/wrist.mp4", "steps": "C1s07/libero10_t08_i08/steps.npz", "step_start": 197, "step_end": 334}
---
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
Failure: gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later (object dropped, moka pot; task: put both moka pots on the stove).
How it recovered: reapproach: after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s.
Result: recovered in 6.85s.

실패: 그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 4cm 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 3cm 아래로 6cm; 단계 투입; 이후 회복함
복구 방법: reapproach: 떨어뜨린 뒤, 모카포트 쪽으로 앞으로 3cm 왼쪽으로 48cm 아래로 16cm 다가감, 모카포트를 다시 잡아 들어 올림, 6.8초 만에 회복.
결과: 6.85초 만에 복구.
```

### S5short DB 연결 카드 (추천 형식)

```markdown
---
memory_id: "C1s07_t08_i08_e00"
schema: "S5short"
task_id: 8
layer: "event"
---
memory_id: C1s07_t08_i08_e00
gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
Recovery: reapproach (recovered) after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s
```

### S5medium

```markdown
---
memory_id: "C1s07_t08_i08_e00"
schema: "S5medium"
task_id: 8
layer: "event"
---
memory_id: C1s07_t08_i08_e00
gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
Recovery: reapproach (recovered) after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s
Failure: object dropped on moka pot during place phase, task: put both moka pots on the stove.
그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 4cm 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 3cm 아래로 6cm; 단계 투입; 이후 회복함
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
복구: reapproach (성공) 떨어뜨린 뒤, 모카포트 쪽으로 앞으로 3cm 왼쪽으로 48cm 아래로 16cm 다가감, 모카포트를 다시 잡아 들어 올림, 6.8초 만에 회복
```

### S5long

```markdown
---
memory_id: "C1s07_t08_i08_e00"
schema: "S5long"
task_id: 8
layer: "event"
---
memory_id: C1s07_t08_i08_e00
gripper opened too early and the moka pot fell 4cm without reaching the goal; moka pot 3cm left, 6cm below of gripper when it fell; phase place; recovered later
Final outcome: failure. Readable as mid-task failure: medium. Recovered after failure: yes.
Recovery: reapproach (recovered) after dropping it, moved 3cm ahead, 48cm left, 16cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 6.8s
Failure: object dropped on moka pot during place phase, task: put both moka pots on the stove.
그리퍼가 너무 일찍 열려 모카포트가 목표에 닿지 못하고 4cm 떨어짐; 떨어질 때 모카포트는 그리퍼 기준 왼쪽으로 3cm 아래로 6cm; 단계 투입; 이후 회복함
최종 결과: 실패. 중간 실패로 읽힘: medium. 실패 후 복구: 함.
복구: reapproach (성공) 떨어뜨린 뒤, 모카포트 쪽으로 앞으로 3cm 왼쪽으로 48cm 아래로 16cm 다가감, 모카포트를 다시 잡아 들어 올림, 6.8초 만에 회복
Gripper open (width 2.2cm); object relative to gripper: 0cm behind, 3cm left, 6cm below; object height change -4.0cm; eef speed 0.090 m/s.
Contacts: finger~moka_pot_2:6. Condition C1s07, init state 8.
Evidence: C1s07/libero10_t08_i08/
```

### S7 교훈 카드 (같은 태스크의 다른 상황)

```markdown
---
memory_id: "lesson_b799489731"
layer: "lesson"
situation_key: "t02|drop|moka_pot_1"
n_attempts: 16
n_recovered: 2
best_method: "retreat_and_retry"
utility: 0.1633
---
layer: lesson
Lesson for task 02, drop on moka_pot_1: retreat_and_retry recovered 2/13, finished task 2/13. Advice: prefer retreat_and_retry (utility 0.16).

교훈(태스크 2, moka_pot_1 놓침): 위로 물러났다가 재시도 13번 중 2번 회복, 그중 2번 최종 성공. 권고: 위로 물러났다가 재시도 우선(효용 0.16).
```

### S7 대조 쌍 카드 (같은 태스크의 다른 상황)

```markdown
---
memory_id: "P00444"
layer: "pair"
situation_key: "t08|drop|moka_pot_1|below_far"
success_recovery_id: "C1s15_t08_i32_r01"
failure_recovery_id: "C1s03_t08_i22_r00"
utility: 0.5604
---
layer: pair
Situation: task 08, drop on moka_pot_1, object below of gripper (far). DO: after dropping it, moved 6cm behind, 3cm left, 14cm below toward the moka pot, regrasped and lifted the moka pot, recovered in 3.0s. AVOID: after dropping it, closed again but missed, moved 11cm left, 11cm below toward the moka pot, not recovered before the episode ended. Difference: both tried reapproach; success re-closed 7.5cm from the object, failure 2 tries without lifting.

상황: 태스크 8, moka_pot_1 놓침, 물체가 그리퍼 아래 8cm 넘게. 따라 할 것: 떨어뜨린 뒤, 모카포트 쪽으로 뒤로 6cm 왼쪽으로 3cm 아래로 14cm 다가감, 모카포트를 다시 잡아 들어 올림, 3.0초 만에 회복. 피할 것: 떨어뜨린 뒤, 다시 닫았지만 못 잡음, 모카포트 쪽으로 왼쪽으로 11cm 아래로 11cm 다가감, 에피소드가 끝날 때까지 회복 못 함. 차이: 둘 다 다시 다가가 잡기; 성공은 물체와 7.5cm 떨어져 다시 닫음, 실패는 2번 시도에도 못 들어 올림.
```

S6은 S1·S2·S4 카드 맨 앞에 `layer: rollout|event|recovery` 한 줄을 붙여 한 색인에 넣은 것이다.

## 재현

README.md의 "재현"과 같다.

```sh
python -I tools/probe_formats.py
mkdir -p bench/data_snapshot && cp data/episodes.jsonl data/events.jsonl data/recoveries.jsonl data/memory.sqlite data/card_utility.jsonl data/contrast_pairs.jsonl data/lessons.jsonl bench/data_snapshot/
python -I tools/build_stores.py --data bench/data_snapshot --per-type 40
python -I tools/bench.py --run run2 --data bench/data_snapshot --db bench/data_snapshot/memory.sqlite --extra-queries --per-type 12 --workers 3 --combos S3-F1,S4-F1,S5short-F1,S5medium-F1,S5long-F1,S2-F1,S6-F1,S1-F1,S7-F1,S3-F4,S8-F1,S8ko-F1,S1-F2,S1-F3,S2-F2,S2-F3,S3-F2,S3-F3,S4-F2,S4-F3
python -I tools/summarize.py --run run2
python -I tools/write_report.py run2
```

MinSync 바이너리 준비와 측정용 홈 설정은 README "준비"를 따른다. 순차 실행 시 전체 약 4시간(이 노트북).
