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
