# Qwen 스킬 진화 최소 pilot

기존 `robot.py` / `look_perception.py`의 look-only 경로는 보존했다. 새 제어용 어댑터와 하네스는 이 디렉토리에 있다. 모델 가중치를 학습하지 않으며, **Qwen이 작성·수정한 Python 스킬과 버전별 라이브러리**를 축적한다.

## 동작 흐름

1. 사람이 제공한 `observe`, `locate`, `move_to`, `gripper` 네 primitive만 노출한다.
2. Qwen이 연습 장면 RGB·로봇 상태·RGB-D 지각 결과·primitive 설명을 보고 `pick_place_can`을 작성한다.
3. 전체 스킬 라이브러리(이번에는 스킬 1개), primitive·지각·실행기 코드, 설정·모델 revision·패키지 버전을 내용 해시와 함께 동결한다. 기존 snapshot을 덮어쓰지 않는다.
4. 스킬 설명을 단어 겹침으로 검색한다. Qwen 추론 호출이 동결된 스킬의 이름과 인자를 선택해 짧은 과제 프로그램을 작성한다. 이번 pilot은 스킬 1개라 검색 품질을 평가하지는 않는다.
5. 동결된 라이브러리 호출만 허용하는 과제 프로그램으로 실행한다. 새 함수·primitive 직접 호출·스킬 수정은 금지한다. snapshot 해시를 실행 전후에 검증한다.
6. 연습 init 0에서 얻은 primitive 실행 피드백만 Qwen에 전달해 다음 revision을 작성한다. 검증 장면의 상세 결과·정답 pose·접촉 정보는 진화 프롬프트에 넣지 않는다.
7. 각 revision은 같은 init 1·2, 같은 horizon·제어기·모델·settle 규칙으로 평가한다. 성공 수 → primitive 실패 수 → 평균 step 순으로 비교하고 동률이면 기존 최고 버전을 유지한다.

## 실제 제어와 채점

- `locate`: DINO tiny + SAM 2.1 small 예측 마스크, MuJoCo metric depth, 카메라·로봇 보정값을 사용한다. 캔은 기존 upright-cylinder 모델, 바구니는 분할된 depth의 footprint로 위치를 구한다. 정답 물체 좌표를 반환하지 않는다.
- `move_to`: 로봇 기준 목표 위치·자세를 OSC_POSE action으로 변환해 실제 `env.step()`을 수행한다. 위치/회전 오차를 기록하고 정체·horizon·범위 위반을 실패 처리한다. 고정 primitive에는 pick/place 순서가 없다.
- `gripper`: 실제 그리퍼 action을 20 step 수행한다. 모델에는 proprioception의 그리퍼 폭만 보이며, 접촉 정보는 보이지 않는다.
- evaluator: 토마토 캔의 바구니 포함 조건, 6cm 초과 들어올림, 양쪽 손가락 접촉 관측, 열린 그리퍼로 놓기를 함께 확인한다. 이 GT 정보는 채점 기록에만 저장한다.
- 원래 LIBERO task 0은 캔 두 개를 요구한다. 한 캔 부분목표 성공과 전체 환경 성공을 따로 기록한다.

## 모델·한도·비밀정보

사용자 수정 요청 이후 진화·추론 요청은 `model=qwen4-max`, `enable_thinking=true`, `reasoning_effort=xhigh`다. 최초 연결 확인은 high로 완료됐으며 그 기록도 보존한다. 다른 모델로 fallback하지 않는다. `thinking_budget`와 `reasoning_effort`는 동시에 보내지 않는다(첫 smoke 요청에서 제공자가 거부한 기록 보존).

기존 맥미니 설정의 endpoint와 credential 파일을 그대로 사용한다. 키나 비공개 reasoning 원문은 산출물에 저장하지 않는다. 요청 옵션·최종 답변·모델 ID·usage·지연·오류만 남긴다. 이미지가 포함된 프롬프트 기록은 base64 대신 해당 촬영 산출물을 참조한다.

최초 캔 pilot 당시의 임시 한도는 요청 10회·추가 $2였다. 이후 사용자의 명시적 지시에 따라 공용 설정의 **기존 지출 포함 총상한을 $300**으로 갱신했고 임시 호출/추가 $2 제한을 해제했다. 과거 frozen snapshot의 당시 설정은 변경하지 않는다. 모든 로컬·맥미니 요청은 맥미니의 공용 `prototype/runs/cost_ledger.jsonl`과 같은 잠금·예약액을 사용한다. API가 청구액을 주지 않으면 입력 $1.5/M·출력 $4.5/M의 공개 단가로 **추정**한다. 무료 크레딧·실제 청구액·계정 잔액은 알 수 없다. 실패/timeout 요청은 보수적인 예약액을 남긴다.

메모리 여유 20% 이상을 확인하며 simulator는 하나씩 순차 실행한다. 모델 API를 기다리는 동안 simulator는 종료되어 있다.

## 실행과 재현

맥에어에서 새 pilot을 시작하면 실제 API 비용과 시뮬레이션이 발생한다:

```sh
python3 run_evolution.py
```

맥미니 직접 실행 환경:

```sh
cd ~/project/Qwen_hackathon/skill_evolution
MUJOCO_GL=cgl HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deps \
LIBERO_CONFIG_PATH=$HOME/project/GAES_Loop/eval/runs/rollout_pilot/libero_cfg \
$HOME/project/GAES_Loop/eval/.venv-libero/bin/python -u pilot.py \
  --run runs/NEW_UNIQUE_RUN_ID --revisions 2
```

**기존 snapshot과 이미 선택한 프로그램의 재생**에는 모델 API가 필요하지 않다. `replay.py`는 snapshot 무결성과 현재 패키지·모델 캐시 revision이 기록과 일치하는지도 검사한다:

```sh
~/project/GAES_Loop/eval/.venv-libero/bin/python replay.py \
  --snapshot runs/RUN_ID/snapshots/SNAPSHOT_ID \
  --program runs/RUN_ID/frozen_program_v1.py \
  --init 1 --out runs/NEW_REPLAY_OUTPUT
```

검증용 1·2 init은 버전 선택에도 쓰는 **선택용 검증셋**이다. 최종 untouched test가 없다. 이 작은 pilot의 성공률로 일반화나 충분한 진화를 주장하지 않는다. 성공률이 같고 step만 줄었다면 실행 효율의 관측 차이로만 표현한다.

## 주요 파일·산출물

- `qwen_client.py`: bounded 실제 API 호출·사용량·비밀정보 제외 기록
- `primitives.py`: RGB-D 지각 / OSC 이동 / 그리퍼 / 별도 환경 채점
- `runtime.py`: 스킬 AST 범위 제한, frozen 프로그램 검증, immutable snapshot
- `pilot.py`: 진화·동결·추론 선택·연습/검증·최고 버전 유지
- `episode.py`: snapshot 기반 분리 프로세스 실행과 실제 영상
- `replay.py`: 기존 snapshot 재평가, API 호출 없음
- `runs/<run>/api_*.json`: 모델 요청 설정과 provider 결과. reasoning 원문 없음
- `evolution_v*.json`: 실제 Qwen 생성 코드·메타데이터
- `snapshots/v*/`: revision별 전체 라이브러리, 의존성, 설정, manifest
- `frozen_program_v*.py`: Qwen이 별도 추론 호출로 작성한 스킬 조합 프로그램
- `v*_practice_init*/`, `v*_selection_validation_init*/`: primitive trace, RGB-D·마스크, action, evaluator 결과, `rollout.mp4`
- `comparison.json`, `registry_status.json`, `summary.json`: 후보/이전/최고 버전 비교와 pilot 한계

오프라인 테스트(실제 API·로봇 호출 없음):

```sh
~/project/GAES_Loop/eval/.venv-libero/bin/python -m unittest -v test_runtime test_qwen_client
```
