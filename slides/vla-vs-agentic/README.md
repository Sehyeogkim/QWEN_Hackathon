# 발표 슬라이드용 루프 GIF: VLA vs Agentic workflow

QWEN 해커톤 발표 자료 2번 슬라이드(왼쪽 VLA, 오른쪽 agentic workflow)에 들어간 움직이는 그림이에요.

| 파일 | 내용 |
|---|---|
| `vla_loop.gif` | VLA: image + prompt + state → VLA → action, 이 흐름이 계속 반복돼요 |
| `agentic_loop.gif` | Robot agentic workflow: 위에 VLM(Orchestrator), 아래 도구로 Code(skill)와 VLA |
| `*.mp4` | GIF와 같은 프레임 (H.264, crf 16). 저장소 `.gitignore`가 mp4를 막아서 올리지 않았어요. `./build.sh`로 만들어요 |
| `preview/contact_sheet_*.png` | 프레임을 한 장에 모은 미리보기 |

- 규격: 1080x1080, 20 fps, 200프레임 = 10초, 무한 반복. 어두운 네온 배경.
- 구글 슬라이드에는 3.6 in 정사각형으로 넣었어요.

## 어떻게 만들었나
1. **코드로 그려요 (Remotion = React로 영상 만들기).** `src/Video.tsx` 하나에 컴포지션 3개(`Vla`, `Agentic`, `Slide`)가 있어요.
   - 모든 움직임은 `시간 mod 10초`의 함수라서, 마지막 프레임과 첫 프레임이 이어져 끊김 없이 반복돼요.
   - 상자, 화살표, 흐르는 토큰, 빛나는 효과는 전부 SVG/CSS로 그렸어요. 공통 네온 배경과 글꼴은 `lib/Neon.tsx`, `lib/brand.ts`에 있어요.
   - `Slide`(1920x1080, 두 패널 + 제목)는 코드에만 있고 렌더하지 않았어요.
2. **PNG 프레임으로 렌더해요.** `npx remotion render ... --sequence --image-format=png`
3. **ffmpeg으로 GIF를 만들어요.** 256색 팔레트를 프레임 변화 기준으로 뽑고(`palettegen stats_mode=diff`), bayer 디더링으로 입혀요.
   - 디더링 비교 (PNG 원본 대비 PSNR, VLA / agentic): bayer 46.8 / 47.4 dB, sierra2_4a 42.6 / 46.2 dB, none 47.2 / 47.8 dB.
   - bayer를 쓴 이유: 빛 번짐 부분에 띠가 안 보이고, sierra보다 파일이 작아요.

## 다시 만들기
```bash
cd slides/vla-vs-agentic
npm i
./build.sh                                  # vla_loop.gif/.mp4, agentic_loop.gif/.mp4
node stills.mjs Vla 0.5 out 0 2.5 5 7.5     # 특정 시점 스틸 확인
npx remotion studio src/index.tsx           # 브라우저에서 미리보며 수정
```
글자나 박스를 바꾸려면 `src/Video.tsx`만 고치면 돼요.
