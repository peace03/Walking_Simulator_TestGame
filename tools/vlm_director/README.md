# 협재 해변 VLM 비주얼 디렉터 (실험 A)

`yunreal_player --mcp` 에 붙어 협재 해변을 5회전 자동 개선하는 폐루프입니다. 의존성 없이 Node.js(22+)만 씁니다.

```powershell
node tools/vlm_director/director.mjs --engine-root <YunReal 루트>
node --test tools/vlm_director/test.mjs        # 엔진 없이 도는 로직 테스트
```

YunReal `0147455` 이상의 `windows-msvc-release` 빌드가 필요합니다(`render.capture_review_pack` 불변성 수정, `scene.save`).

| 인자 | 환경 변수 | 기본값 |
| :--- | :--- | :--- |
| `--player <exe>` | `YUNREAL_PLAYER` | `<engine>/build/windows-msvc-{release,debug}/apps/yunreal_player/` |
| `--engine-root <dir>` | `YUNREAL_ROOT` (옛 `YUNREAL_ENGINE_ROOT`) | `yunreal.local.json` → `yunreal.project.json` 의 `engine_root` (`tools/engine_root.mjs`) |
| `--vulkan-sdk <dir>` | `VULKAN_SDK` | `%LOCALAPPDATA%/YunReal/VulkanSDK/<최신>` (플레이어 PATH 맨 앞에 `Bin` 추가) |
| `--rounds <n>` | | 5 |
| `--out <dir>` | | `out/vlm_director/<UTC 시각>` (git 제외) |
| `--backend heuristic\|command` | | `heuristic` |
| `--backend-cmd "<명령>"` | `VLM_DIRECTOR_CMD` | (command 백엔드용) |

종료 코드: 0 = 수치 기준 통과, 2 = 기준 미달(KILL), 1 = 실행 실패(`FAILURE.txt`).

## 실행 순서

0. `render.capture_review_pack` 2회 연속 호출 → 라이브 씬 불변성 확인(`invariance.json`)
1. `scene.checkpoint`
2. `render.capture_review_pack` 1회로 6뷰 촬영(카메라 자동 해석·복원, `frames=16`) + 뷰별 `render.profile_frame`
3. 진단 백엔드가 변경 제안 → 허용 목록·범위 검증(`patch.mjs`) → `scene.patch`
4. 재촬영 → 점수·노출 경고·frame_ms·Vulkan 오류 중 하나라도 악화되면 `scene.rollback`
5. 모든 회전 뒤 `scene.save` → 재로드 비교 → `<out>/final_scene.yun.scene.json` (`scene_save.json`)

## 구성

| 파일 | 역할 |
| :--- | :--- |
| `director.mjs` | 루프, 산출물 |
| `engine.mjs` | 플레이어·SDK 탐색, review pack·불변성·scene.save 검증 |
| `backends/heuristic.mjs` | 기본 진단기(결정적, 로컬 이미지 통계) |
| `backends/command.mjs` | 외부 VLM 어댑터(stdin/stdout JSON, 계약은 파일 머리 주석) |
| `metrics.mjs` | 영역 통계, 목표 점수, keep/rollback 판정 (백엔드와 분리) |
| `segment.mjs` | 높이맵 광선 행진으로 하늘/얕은 물/깊은 물/백사장/지면 분할 |
| `png.mjs`, `patch.mjs`, `mcp_client.mjs`, `report.mjs` | PNG, 패치 검증, JSON-RPC, 리포트 |

## 알아 둘 것

- 플레이어를 두 개 띄웁니다. 검증 레이어를 켠 인스턴스로 촬영·Vulkan 오류를 보고, 끈 인스턴스로 프레임 예산을 잽니다.
- 원본 `scenes/main.yun.scene.json` 은 고치지 않습니다. `scene.save` 는 엔진 작업 디렉터리와 로드된 씬 폴더에만 쓸 수 있어,
  씬 폴더에 임시 이름(`*.tmp.yun.scene.json`)으로 저장한 뒤 `out/` 으로 옮깁니다. 저장본의 스크립트 경로는 절대 경로입니다.
- 누적 변경은 `final_patch.json` 에도 남습니다(씬은 `tools/generate_jeju_world.py` 가 생성하므로 반영은 생성기에서 해야 합니다).
- 점수는 영역 색·휘도 통계입니다. 미적 판단이 아니므로 최종 캡처는 눈으로 확인해야 합니다.
