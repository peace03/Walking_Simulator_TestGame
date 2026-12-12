# JEJU OLLE: 섬의 숨결

YunReal 엔진으로 만든 **실사 PBR 제주도 오픈월드 워킹 시뮬레이터**입니다.
1,600m × 920m 크기의 제주도(실제의 약 1:50)를 걸으며 협재 에메랄드 해변, 서귀포 감귤 과수원,
섭지코지 등대와 주상절리, 성산일출봉, 새별오름 억새 언덕, 한라산 백록담까지 6대 절경을 둘러보고
제주 테마 미니게임 4종을 즐깁니다. 기획 상세는 [`docs/JEJU_GAME_DESIGN.md`](docs/JEJU_GAME_DESIGN.md)를 참고하세요. 엔진 요청서는 [`docs/engine_requests/`](docs/engine_requests/README.md)에서 관리합니다.

## 특징

- **해석적 제주 지형**: `tools/jeju_terrain.py`와 `scripts/jeju_terrain.ts`가 같은 수식으로 높이를 계산합니다
  (생성기가 실행될 때마다 두 구현의 오차가 1e-4m 미만인지 자동으로 검증). 한라산(정상 약 147m, 백록담 호수면 128.5m),
  성산일출봉 응회구, 새별오름, 섭지코지 절벽 대지, 협재 라군과 비양도, 남향 과수원 경사지, 작은 오름 7곳,
  -16m까지 완만하게 내려가는 해저면이 들어 있습니다.
- **굴절 바다**: `KHR_materials_transmission`(0.90), `KHR_materials_ior`(1.333), `KHR_materials_volume`(5.5m)를 쓰는
  스크린 스페이스 굴절 바다입니다. 수심에 따라 해저 색이 에메랄드에서 청록, 코발트로 변합니다.
- **HDRI 하늘**: 직접 생성한 2048×1024 Radiance `.hdr` 황금빛 오후 하늘(적운, 태양 광휘, 수평선 연무)을
  IBL과 스카이박스로 씁니다.
- **GPU 인스턴싱**: 돌하르방, 초가집, 돌담, 등대, 주상절리, 감귤나무·동백·야자수·곶자왈 나무, 억새, 갯바위,
  부두, 전망 데크, 봉수대, 방사탑, 올레 이정표 등 약 3,000개 인스턴스를 `jeju_environment.gltf` 한 파일로 묶었습니다.
- **고해상도 텍스처**: 섬 전체용 4096² 지형 매크로 맵과 협재 시작 구역 전용 6cm/텍셀 히어로 패치가 있고,
  모든 텍스처를 numpy로 결정론적으로 생성합니다. 해안선 파도 포말, 젖은 모래 밴드, 수심별 에메랄드→청록→남색 해저색을
  지형 텍스처에 직접 그려 굴절 바다 아래로 비치게 했고, 알파 컷아웃 텍스처는 12px 엣지 패딩으로 밉맵 프린지를 없앴습니다.
- **핫 리로드 안전**: 스크립트 상태를 `globalThis`에 보관해 스크립트를 고쳐 저장해도 진행도와 카메라 위치가 유지됩니다.

## 조작법

| 키 | 동작 |
| :--- | :--- |
| `W A S D` / 방향키 | 지형을 따라 걷기 |
| `Shift` | 빠른 걸음 |
| `Space` | 가벼운 점프 (내리막에서도 가능) |
| 마우스 좌/우 드래그, `Q`/`E`, `R`/`V` | 시선 회전 (좌우 / 상하) |
| 마우스 휠 | 포토 모드 전용 망원 돌리 줌 (최대 45m) |
| `F` (또는 짧은 좌클릭) | 상호작용: 감귤 수확, 돌탑 내려놓기, 진주·소라 줍기. 포토 모드에서는 셔터 (`F`·좌클릭 모두) |
| `P` 또는 `C` | DSLR 뷰파인더 포토 모드 토글 |
| `1` ~ `6` | 6대 명소로 빠른 이동 (하늘을 날아 이동) |
| `G` | 제주 전역 가이드 드론 투어 토글 (끄면 현재 위치 지면으로 부드럽게 내려앉음) |
| `T` | 시간대 전환: 황금빛 오후 → 제주 노을 → 상쾌한 아침 → 해질녘 블루아워 (노을·해질녘에는 섭지코지 등대 빔 점등) |
| `Esc` | 종료 |

## 미니게임

1. **제주 감귤 수확 챌린지**: 서귀포 과수원(`2`) 입구의 귤나무에 달린 감귤 12개. 가까이 가서 `F`를 누르면
   감귤이 포물선을 그리며 수확 바구니에 쌓입니다. 다 모으면 과수원 황금 등불이 켜집니다.
2. **소원 돌탑 쌓기**: 새별오름(`5`) 소원 제단에서 `F`로 시작합니다. 제단 위를 좌우로 오가는 현무암 돌이
   중심에 왔을 때 `F`로 내려놓으세요. 돌이 왕복하는 동안 누른 입력만 인정됩니다. 위로 갈수록 돌이 작아지고 빨라지며
   (허용 오차 최소 15cm), 빗나가면 돌이 제단 밖 땅으로 굴러떨어진 뒤 다시 들어 올려집니다. 7단을 쌓으면 황금 소원 불꽃이 피어오릅니다.
3. **해녀의 진주·소라 보물 찾기**: 협재 해변(`1`)의 백사장, 갯바위, 부두 주변에 숨은 8개. 은은한 청록빛과
   가까이 가면 들리는 펜타토닉 차임이 단서입니다. 모은 보물은 부두 위 테왁 옆에 쌓입니다.
4. **6대 절경 포토 투어 & 봉수대 점화**: `P`로 뷰파인더를 켜고 각 명소에서 절경을 화면 중앙(시선 30° 이내, 170m 이내)에
   두고 `F`로 셔터를 누르면 스탬프가 찍히고, 그 지역 봉수대에 HDR 불꽃, 포인트 라이트, 불씨 파티클이 켜집니다.
   하늘이나 등 뒤를 찍으면 스탬프를 받지 못합니다.

진행 상황과 안내는 엔진 로그(`[yr_script]`)에 나옵니다. 네 미니게임을 모두 마치면 피날레 메시지가 출력됩니다.

## 실행 방법 (엔진 루트에서, 엔진 위치 설정은 AGENTS.md "엔진 경로")

```powershell
# 플레이어
powershell -ExecutionPolicy Bypass -File scripts/run.ps1 -App player -Project C:\Project\Walking_Simulator_TestGame
# 에디터
powershell -ExecutionPolicy Bypass -File scripts/run.ps1 -App editor -Project C:\Project\Walking_Simulator_TestGame
# 헤드리스 검증 + 스크린샷 (lit / albedo / normal AOV)
build\windows-msvc-release\apps\yunreal_player\yunreal_player.exe --project C:\Project\Walking_Simulator_TestGame --headless --frames 15 --width 1600 --height 900 --aov lit,albedo,normal --out C:\Project\Walking_Simulator_TestGame\out\verify_hero
```

프로젝트 폴더의 `PlayGame.bat`, `OpenEditor.bat`으로도 실행할 수 있습니다.

## 월드 재생성

모든 에셋(HDRI, 텍스처, glTF, 씬)은 생성 스크립트로 다시 만들 수 있습니다. Python 3 + numpy + Pillow + Node.js가 필요합니다.

```powershell
cd C:\Project\Walking_Simulator_TestGame
python tools/generate_jeju_world.py          # 전체 (약 4~5분, 4096² 지형 텍스처 포함)
python tools/generate_jeju_world.py --fast   # 텍스처·HDRI는 두고 메시·씬만 다시 생성
python tools/jeju_terrain.py                 # Python <-> TypeScript 지형 높이 일치 검증만
node tools/sim_gameplay.mjs                  # 미니게임 4종 헤드리스 로직 시뮬레이션 + 회귀 테스트(셔터 시선·돌탑 입력·투어 하강·핫 리로드 등)
```

TypeScript 타입 체크:

```powershell
node tools/engine_root.mjs tsc   # 엔진 SDK 의 tsc, .yunreal-engine 링크 사용
```

## 패키징 (엔진 루트에서)

```powershell
powershell -ExecutionPolicy Bypass -File scripts/package.ps1 -Project C:\Project\Walking_Simulator_TestGame
```

결과물은 `dist\Walking_Simulator_TestGame\Walking_Simulator_TestGame.exe`입니다. 폴더째 복사한 뒤 더블클릭해 실행하세요.
런타임에 필요한 파일은 모두 `scenes/`, `materials/`, `scripts/`, `assets/` 안에 있으므로 패키지에 그대로 들어갑니다.

## 폴더 구성

```
assets/env/        jeju_golden_sky.hdr (2048x1024 RGBE HDRI)
assets/textures/   지형·히어로 패치·현무암·초가·회반죽·목재·수피·잎(RGBA)·야자수·억새·감귤·진주·올레 리본·바다 노멀 PNG
assets/meshes/     jeju_terrain / jeju_ocean / jeju_environment + 인터랙티브 glTF 11종 (+ .bin)
materials/props/   소품 재질 원본 .yun.mat.json 30종 (생성기가 glTF 에 굽는다)
scenes/            main.yun.scene.json (생성됨)
scripts/           jeju_terrain, game_state, walker_camera, time_of_day, minigame_* 4종, ambient_life, jeju_director
tools/             jeju_terrain.py, jeju_gltf.py, jeju_textures.py, jeju_props.py, generate_jeju_world.py, sim_gameplay.mjs, prop_materials.py, engine_root.mjs, capture_views.mjs
```

## 알려진 제약

- 스크립트는 자기 엔티티의 Transform만 바꿀 수 있습니다. 그래서 시간대 전환은 태양 방향만 바꾸고(조도와 HDRI는 고정),
  망원 줌은 FOV 대신 시선 방향으로 카메라를 앞으로 미는 돌리 줌으로 구현했습니다.
- 오디오는 엔진 규약에 따라 `tone:<hz>` 클립만 씁니다.
