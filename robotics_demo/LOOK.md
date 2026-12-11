# LIBERO look: RGB-D에서 캔의 point cloud와 XYZ 구하기

현재 단계는 `look()`만 구현했다. LIBERO-10 task 0의 기본 초기 장면에서 토마토 캔을 촬영한다. 로봇 이동·그리퍼 제어·물리 스텝·LLM 호출은 수행하지 않는다. `robot.py`의 나머지 제어 메서드는 사용자가 작성한 미구현 뼈대 그대로다.

## 실행

맥에어의 프로젝트 폴더에서:

```sh
python3 run_look.py
```

기존 SSH 별칭 `macmini`와 맥미니의 설치된 LIBERO Python·모델 캐시를 사용한다. 실행 소스는 맥미니의 `~/project/Qwen_hackathon/look_demo/`에 복사한다. 기존 `prototype/`, 원격 `robot.py`, 실험 결과는 수정하지 않는다. 결과는 맥에어 `look_runs/<실행시각>/`로 가져온다. `reproduce.json`에는 실제 원격 명령과 반환 코드가 있다.

```sh
python3 run_look.py --init 0
```

기본값은 init 0이다. 이번에 확인한 것은 이 한 장면이며 다른 배치의 정확도를 검증한 것은 아니다.

## 코드와 데이터 흐름

1. `robot.py`: `LiberoCamera.capture()`로 RGB-D를 얻고 `Utils.look("tomato_can", images)`를 호출한다. 반환값은 로봇 기준 XYZ 3개다. 자세·집기점·그리퍼 명령을 포함하지 않는다.
2. `look_perception.py`: RGB에서 Grounding DINO tiny로 일반 can 상자를 찾는다. 기존 `prototype/perception_gdino.py`의 라벨 색상 휴리스틱으로 두 캔을 구분하고 SAM 2.1 hiera-small로 마스크를 만든다. 이 색상 구분은 LIBERO 에셋에 맞춘 방법이다.
3. 마스크 가장자리를 2픽셀 줄이고 유효 depth만 골라 카메라 XYZ를 계산한다. depth는 MuJoCo 렌더러의 값이고 물체 정답 위치나 정답 segmentation이 아니다.
4. 카메라 보정과 `robot0_base` 변환으로 점들을 로봇 기준으로 옮긴다. 보정값도 시뮬레이터에서 제공된 정확한 값이다. 실물 센서의 노이즈·보정 오차까지 검증한 결과는 아니다.
5. 관측된 표면 점의 중앙값을 별도로 기록한다. 반환할 중심은 **수평 면 위에 선 원통**이라는 가정으로 옆면의 원과 주변 지지면·윗면을 추정해 구한다. 반지름 허용 범위는 1–8cm다. 실패하면 정답 좌표나 이전 좌표로 대체하지 않고 오류를 낸다.
6. `LiberoCamera.evaluate()`는 지각 완료 후에만 정답 물체 body 원점을 읽어 별도 파일에 오차를 남긴다. 이 값은 `look()` 입력이나 중심 보정에 사용하지 않는다.

좌표 변환은 `base_T_camera = inverse(world_T_base) @ world_T_camera`다. 단위는 미터이며, 카메라 optical 좌표는 X 오른쪽·Y 아래·Z 전방이다. 반환 좌표는 `robot0_base` body의 축을 따른다. 초기화 이후 모든 step 진입점을 차단하고 추론 전후 시뮬레이터 상태와 qpos가 정확히 같은지 확인한다. 초기 장면을 그대로 관찰하기 위해 settle step도 없다.

## 시각 결과와 원자료

- `look_summary.png`: RGB → 검출/마스크 → depth → 캔 point cloud
- `can_cloud_views.png`: XY·XZ·YZ 방향에서 본 표면 점과 중심 추정값
- `scene_cloud.png`: 전체 장면의 점들과 로봇 기준축
- `rgb.png`, `overlay.png`, `can_mask.png`: 원본과 검출 결과
- `frame_rgbd.npz`: RGB, metric depth, K, 카메라·로봇 보정값. 물체 정답 pose는 포함하지 않는다.
- `can_cloud.npz`: 카메라·world·로봇 기준 XYZ, RGB, 원본 픽셀 위치, 예측 마스크
- `can_robot_base.ply`: 색상이 포함된 로봇 기준 point cloud
- `look.json`: 반환 좌표, 관측 표면 대표점, 검출 점수, 중심 추정 가정·잔차, 모델 출처
- `evaluation.json`: 평가 전용 정답 비교와 이동 없음 검증
- `run.log`, `reproduce.json`: 실제 실행 로그와 재현 명령

한 시점의 point cloud는 보이는 표면만 나타낸다. 빨간 별은 원통 가정으로 추정한 중심이며 직접 관측된 표면 점이 아니다. 이 출력만으로 집기 성공을 보장하지 않는다.

## 이번 실행 결과

최종 실행: `look_runs/20261211-100007/`

- 토마토 캔의 유효 3D 표면점: **1,296개**
- 추정 중심, robot0_base 기준: **[0.391746, 0.053032, 0.054279]m**
- 관측 표면점 중앙값: [0.417957, 0.051330, 0.080346]m
- 별도 정답 body 원점과의 거리: **0.006357m**. body 원점이 정확한 기하학적 중심과 반드시 일치하는 것은 아니다.
- 제어 스텝·그리퍼 명령·step 시도: **0회**
- 전체 시뮬레이터 상태와 qpos의 최대 변화: **0**
- 기하 검증: 픽셀 왕복 오차 0px, 변환 경로 간 최대 오차 약 1.1e-16m
- 추론 후 메모리 여유 68%

## 검증

설치된 맥미니 환경에서:

```sh
ssh macmini 'cd ~/project/Qwen_hackathon/look_demo && ~/project/GAES_Loop/eval/.venv-libero/bin/python -m unittest -v test_look_geometry'
```

알려진 픽셀과 회전·이동 좌표 변환, 무효 depth, 반쪽 원통의 중심 추정, 부족한 점·잘못된 보정값 거부 등 **5개 테스트 통과**. 실제 단일 장면 RGB-D 촬영과 DINO/SAM 추론도 완료했고 시각 산출물을 직접 확인했다.
