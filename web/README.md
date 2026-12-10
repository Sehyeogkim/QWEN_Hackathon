# 팀 공유 사이트

Vercel 프로젝트 `qwen-hackathon-wemine`의 정적 사이트다. Root Directory는 `web`, Framework는 Other이며 별도 빌드나 패키지 설치가 필요 없다.

- 운영 브랜치: `main` (공유 운영용 기본 브랜치)
- Git 연동 완료 후 `web/index.html`을 수정하고 `main`에 push하면 같은 운영 주소에 배포된다. 현재는 첫 직접 배포가 완료됐으며, GitHub 앱의 저장소 허용과 Vercel 연결이 남아 있다.
- Git 연동 완료 후 다른 브랜치의 변경은 Preview에서 확인한 뒤 `main`으로 합친다.
- 로컬 확인: 저장소 루트에서 `python3 -m http.server 5182 --directory web`을 실행하고 `http://127.0.0.1:5182`를 연다.
- 현재 화면은 임시 안내 페이지다. 맥미니의 실제 로봇 데모·결과 데이터는 포함하지 않는다.
- 키나 `.env`를 이 폴더에 넣지 않는다. 팀원의 코드 수정 권한은 GitHub collaborator 권한으로 관리한다.
- Vercel 대시보드 멤버 권한과 GitHub 수정 권한은 별개다. 현재 플랜의 협업 가능 범위는 Vercel 설정에서 확인한다.

운영 주소: https://qwen-hackathon-wemine.vercel.app
