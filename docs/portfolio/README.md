# 포트폴리오 자료 (2단계)

2026-12-14. Release `yunreal_player` 실창 1920x1080(창 모드, 검증 레이어 끔, GPU 단독)에서 `tools/portfolio/` 로 자동 구동·녹화.

- 스크린샷: `screenshots/` (지역명 파일명, 전부 1920x1080 JPEG, 게임 창 클라이언트 영역만 — 제목 표시줄·경로 없음). 지역 6곳 × 1~2장.
- 영상: 약 1분 59초 1920x1080 30fps H.264(약 86MB, 무음)는 **git 에 넣지 않고** 저장소 밖 `C:/project/game/portfolio_out/jeju_highlight.mp4` 에 둠.
  구성: 협재 시작·시간대 전환·해녀 보물 → 과수원 감귤 → 섭지코지·성산·새별오름(돌탑 쌓기)·백록담 빠른 이동과 포토 스탬프 → 드론 투어·착지.
- 오디오: 이 PC 에 시스템 소리 캡처 장치(스테레오 믹스·루프백)가 없어 영상만 만들었음.
- 프레임 시간: 창 녹화 중에는 플레이어가 프레임 로그를 내지 않아 측정 불가. 같은 장면을 헤드리스(`node tools/capture_views.mjs --perf 300`, 협재·과수원 2곳·섭지코지·백록담, 5시점×300프레임×3회 = 3,000프레임, GPU 단독)로 측정: **p95 중앙값 6.69ms(시점별 6.22~7.27), p50 4.43ms**, 16.67ms 초과 10/3000, 최대 21.98ms(1회). 기준 ≤16.67ms 충족. 재질 경고·Vulkan 오류 0.

재현:
```powershell
# ffmpeg(gdigrab) 필요: FFMPEG 환경 변수로 경로 지정, 결과 폴더는 PORTFOLIO_OUT
node tools/portfolio/record_highlight.mjs   # 스크린샷 + raw 녹화
node tools/portfolio/make_video.mjs         # 구간 편집
```
