# Robot Memory Lab — 새 해커톤 데모

공유 주소: https://qwen-hackathon-wemine.vercel.app

2026-12-10 **13:00 KST 이후 새로 작성한 UI**다. 기존 앱 소스는 복사하거나 이식하지 않았으며, 맥미니의 장면·모델·텍스처·실험 기록 데이터만 재사용했다.

## 실행과 팀 수정

```sh
cd web
npm ci
npm run dev
npm run check
npm run build
```

개발 URL은 `http://127.0.0.1:5182`, `npm run preview`는 5183이다. `main`에 push하면 같은 운영 주소에 자동 배포된다. Vercel 프로젝트 `qwen-hackathon-wemine`, Root Directory `web`, Framework `Vite`, Install `npm ci`, Build `npm run build`, Output `dist`다.

- `src/main.js`: Library / Recover / Generalize, B/C/D 비교, 재생 제어, 기록된 검색·계획 근거.
- `src/scene.js`: MuJoCo qpos 재생, 새 공급·배출 연출, Three.js/Spark 공장 배경.
- `src/library.js`: 6,935장 검색·필터·상세 표시.
- `src/style.css`: 반응형 레이아웃과 디자인.

## 에셋과 데이터

`assets/demo-assets.tar.gz`는 앱 소스가 없는 약59MB의 원본 에셋·기록 묶음이다. 빌드 시 `tools/unpack-assets.mjs`가 약140MB로 해제한다. `public/`, `dist/`, `node_modules/`는 Git 제외다. 묶음 안 `assets-manifest.json`에 원본 파일별 SHA-256과 크기가 있다.

77개 rollout, 두 MuJoCo 장면, 공통 메시·텍스처 89개, 기억 카드·결과 JSON, 500k 공장 배경을 포함한다. 원본 symlink와 전체 원시 카메라 영상은 포함하지 않았다. 모든 카드 조회가 가능하지만 기록 재생은 배포 샘플에 한한다.

## 사실성

표시한 비교 결과는 **gpt-6-luna + 시뮬레이터 정답 좌표** 조건이다. 새 Qwen·지각 실험 성과로 표시하지 않는다. 원본 qpos·성공 판정·모델 토폴로지를 유지한다. 표시용 메모리 복사본 XML만 contact workspace 64MB로 제한한다. 물리 스텝 없이 `mj_forward`로 기록 자세를 표시한다.

공급·밀대·배출은 별도 표시 변환이며 실제 로봇 제어·물리 검증이 아니다. 실패 기록은 성공 배출로 바꾸지 않는다. 공장 배경은 AI 생성 에셋이다. 키나 `.env`를 사용·배포하지 않는다.
