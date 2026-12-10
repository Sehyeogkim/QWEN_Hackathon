# wemine-autorag-schema

WEMINE 해커톤 "Robot Episodic Memory"의 기억 한 건 스키마 후보(S1~S4)를 저장 형태(F1~F4)별로 AutoRAG lite에 색인해 비교한다. 스펙: [specs/memory-schema.md](specs/memory-schema.md), 결과: [docs/report.md](docs/report.md).

## 준비

- Python 3.12, `autorag` CLI(v2.16.4, `autorag lite`만 사용, 모델 키 없음)
- MinSync 바이너리를 한 번 받아 둔다. Git Bash에서 lite가 자동 설치하면 GNU tar 때문에 실패한다.

```sh
mkdir -p bench/homes/_bin && cd bench/homes/_bin
curl -sL -o ms.zip https://github.com/NomaDamas/MinSync/releases/download/v0.7.10/minsync-v0.7.10-x86_64-pc-windows-msvc.zip
sha256sum ms.zip   # 8c4e118d8c9446ff26a6ab605e41974da8933771db5d2dfa9b845ee4a89c2283
/c/Windows/System32/tar.exe -xf ms.zip && rm ms.zip && cd ../../..
```

모든 측정은 조합마다 `AUTORAG_HOME=bench/homes/<조합>`, `AUTORAG_NO_UPDATE_CHECK=1`로 돌아가며(`tools/lite.py`), 사용자의 기존 색인(~/.autorag 등)은 건드리지 않는다. 홈 config에는 `everything:false`, `fsearch:false`를 넣는다.

## 재현

```sh
python -I tools/probe_formats.py
mkdir -p bench/data_snapshot && cp data/episodes.jsonl data/events.jsonl data/recoveries.jsonl data/memory.sqlite data/card_utility.jsonl data/contrast_pairs.jsonl data/lessons.jsonl bench/data_snapshot/
python -I tools/build_stores.py --data bench/data_snapshot --per-type 40
python -I tools/bench.py --run run2 --data bench/data_snapshot --db bench/data_snapshot/memory.sqlite --extra-queries --per-type 12 --workers 3 --combos S3-F1,S4-F1,S5short-F1,S5medium-F1,S5long-F1,S2-F1,S6-F1,S1-F1,S7-F1,S3-F4,S8-F1,S8ko-F1
python -I tools/bench.py --run run2f --data bench/data_snapshot --per-type 12 --combos S1-F2,S1-F3,S2-F2,S2-F3,S3-F2,S3-F3,S4-F2,S4-F3
python -I tools/summarize.py --run run2
python -I tools/write_report.py run2
```

- `probe_formats.py`: 가짜 표본 5건으로 형태별 색인 지원을 확인한다 → `bench/probe_formats.json`
- `build_stores.py`: memory 분할만 써서 `stores/<S>-<F>/docs/`를 만든다. `--per-type`은 실패 유형별 사건 표본 수(0이면 전부). S1~S4는 F1~F4, S5short/medium/long·S6·S7·S8(S5short 사건 카드 + S7 카드 한 색인)·S8ko(사건 카드에 한국어 한 줄 추가)는 F1만. S3은 `sidecar.jsonl`·`sidecar.csv`, 평가용 정답 키는 `stores/_keys/`
- `bench.py`: 조합마다 새 홈에 색인(`refresh --full` 시간), 크기, CLI·MinSync 지연(콜드 1 + 웜 20), SQLite 조회 지연(`--db`), 상황 질의(유형별 `--per-type`건 × 영어·한국어) hit@5·복구적중@5·효용 재정렬, S3 수치 재정렬, `--extra-queries`면 복구 질의·결과 질의와 상위 5개 층 분포 → `bench/<run>/raw/`
- 이미 색인한 홈을 다시 쓰려면 `--reuse`(색인 시간은 홈의 진행 파일 시각으로 계산). 색인 진행은 `python -I tools/progress.py`
- `summarize.py`: 무작위 기준선과 학습 재사용 열을 붙여 `bench/<run>/summary.md`, `bench/results.csv`, `bench/results.md`를 만든다. `write_report.py`가 `docs/report_parts/`와 합쳐 `docs/report.md`를 만든다
- 이 노트북에서 순차 실행 시 약 4시간(조합당 15~45분, MinSync 임베딩이 병목)

`stores/`, `bench/homes/`, `data/`는 git에 올리지 않는다.
