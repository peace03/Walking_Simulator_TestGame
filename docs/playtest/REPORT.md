# 실플레이 기능 검증 (포트폴리오 준비 1단계)

2026-12-14, 브랜치 `peace03/ondine`. "자동 테스트만 통과"였던 기능을 **Release `yunreal_player` 실창(1600x900, 창 모드, Vulkan 검증 레이어 켬)**에서 하나씩 돌려 본 결과입니다.

- 엔진: 공용 `<engine_root>` = YunReal `c40b515` (Release, 이 작업에서 빌드·클론 안 함). `yunreal.local.json` 으로 지정(git 무시).
- 구동: `tools/playtest/` (엔진의 `--bg-input` 채널로 키 주입, `bg_external.ps1 win-capture` 로 창 캡처, 엔진 로그 파싱). 사용자 입력·포커스는 쓰지 않음.
- GPU: 일반 구동만 했고 **FPS·프레임 시간은 측정하지 않음**(다음 단계에서 조율).
- 로그 기준: 엔진 로그에서 `VUID`/`VK_ERROR`/`[error]` 줄 수 = Vulkan 오류, `[warning]` 중 재질·텍스처·메시 관련 줄 수 = 재질 경고. 모든 세션 **Vulkan 오류 0, 재질 경고 0**. 유일한 경고는 매 실행 1줄
  `SkyAtmosphere.dynamic_sky overrides environment_hdri` — 생성기가 알고 쓰는 의도된 동작(동적 하늘이 HDRI 를 대체)이며 재질과 무관.

## 결과 요약

| # | 기능 | 결과 | 증거(이 폴더 기준 상대 경로) | 비고 |
| :-- | :-- | :---: | :-- | :-- |
| 1 | 구름·시간대 전환 (T 로 10개 시간대 한 바퀴, 하늘 올려보기) | 통과 | `screens/a01_start_morning.jpg`, `a02_clouds_morning_lookup.jpg`, `a10`~`a19_tod_*.jpg`, `a13_tod_3_lookup.jpg`, `a17_tod_7_lookup.jpg`, `logs/a_main.log`, `results/a_result.json` | 한낮→황금빛 오후→노을→블루아워→황혼→달밤→새벽→여명→일출→아침 전부 `[시간대]` 로그와 화면 일치. 구름 보임. 야간 점등 확인 |
| 2 | 포토 모드 (P, 휠 줌, 셔터 F, 배경 흐림 켬/끔) | 통과 | `screens/b10_photo_on.jpg`, `b11_photo_zoom.jpg`, `b12_saved_by_shutter_ingame.jpg`, `b14_photo_dof_on.jpg`, `logs/b_main.log` | 뷰파인더·HUD 숨김, 셔터가 2560x1440 PNG 를 사진 폴더(검증 때는 `YR_USER_DATA_DIR`)에 저장(`Screenshot saved` 로그). 절경 밖에서 찍으면 스탬프 없음 안내 정상 |
| 3 | 카메라 연출 (달리기·점프, 빠른 이동 비행, 설정 연동) | 부분 통과 | `screens/b01_run_fovkick.jpg`, `b02_jump.jpg`, `b20_run_effects_off.jpg`, `c0Na_flight_mid.jpg` | 구동·로그·오류 없음 확인. **헤드밥·FOV 킥의 크기는 정지 화면 한 장으로 판별 불가**(비교 가능한 같은 자리 캡처를 못 만듦). 설정 키 저장은 확인, 화면 효과 차이는 미확인 |
| 4 | 오디오 | 부분 통과 | `results/f_result.json`, `logs/f_audio.log`, `screens/f01_audio_test_near_pearl.jpg` | 출력 레벨 증거: 프로세스 오디오 세션 피크 0.021(시작점) → 0.029(진주 1.3m 앞) → **전체 볼륨 음소거 후 0.000**. 소리가 장치까지 나가고 볼륨 설정이 먹는 것은 확인. **음색·거리 감쇠·루프 품질은 귀로 확인 못 함**(한계) |
| 5 | HUD (지역·진행도·나침반·토스트·프롬프트·안내) | 통과 | `screens/a01_start_morning.jpg`, `a22_hud_scale125.jpg`, `e22_tangerine_done.jpg` | 🍊 글리프 표시 확인(ECR-12 잔여 U+1FAA8 는 이번 장면에 안 나옴). 125% 에서 잘림 없음 |
| 6 | 세이브·설정 | 설정 통과 / 진행도 저장 **게임에 없음** | `screens/a20_settings_open.jpg`, `a21_settings_changed.jpg`, `a30_relaunch_hud_scale.jpg`, `results/a_result.json`(`settings_json`) | O 메뉴로 UI 125%·볼륨 70%·포토 흐림 켬 → `settings.json` 기록 → 재실행 후 HUD 125% 유지. **게임이 `ctx.save` 를 쓰지 않아 미니게임 진행도는 재실행 시 0 으로 돌아감**(아래 "후속") |
| 7 | 미니게임 4종 + 피날레 | 통과 | `screens/e10`~`e12`(해녀), `e20`~`e22`(감귤), `e30`·`e31`(돌탑), `e51`~`e56_photo_stamp_*.jpg`, `e90_finale.jpg`, `logs/e_main.log`, `results/e_result.json` | 한 세션에서 전부 실플레이: 해녀 보물 8/8, 감귤 12/12, 돌탑 7/7(타이밍 주입, 시도 8회·실패 재시도 포함), 포토 스탬프 6/6, 피날레 메시지 출력 |
| 8 | 빠른 이동 1~6 | 통과 | `screens/c01b`~`c06b_arrive.jpg`, `c01a`~`c06a_flight_mid.jpg`, `results/c_result.json` | 6곳 모두 지정 좌표 도착(pose 로그가 지역 좌표와 일치), 지역 안내 로그 출력, 비행 중 화면 정상 |
| 9 | 드론 투어 (G) | 통과 | `screens/c10_tour_a.jpg`~`c12_tour_c.jpg`, `c13_tour_descending.jpg`, `c14_tour_landed.jpg` | 고도 약 32m 비행(y 32.3) → G 로 종료하면 부드럽게 하강해 지면(y 3.85)에 착지 |

## 증거 해석 메모

- **시간대**: `results/a_result.json` 의 `tod_names` 에 10개 이름이 순서대로 있고, 캡처는 전환 5.5초 뒤(4초 보간 완료)입니다.
- **돌탑**: 돌이 왕복하는 주기(`sin(clock·ω)`)를 계산해 중심 통과 시점에 F 를 주입했습니다. 실패한 시도는 게임 규칙대로 흔들려 떨어진 뒤 재시도했습니다(`results/e_result.json` 의 `stone_log`).
- **걷기 기반 수집**: `[L]` 위치 보고(아래 "게임 변경")를 읽어 닫힌 고리로 걸었습니다. 감귤 2개(9, 10번)는 목표 반경 1.6m 안에 못 들었지만 `F` 상호작용 반경(3.2m) 안이라 수확됐습니다.
- **창 캡처**: `PrintWindow` 캡처라 모니터 색·HDR 와 다를 수 있습니다. 게임 내 셔터 PNG(`b12_saved_by_shutter_ingame.jpg`)는 엔진이 직접 저장한 파일입니다.

## 발견 (엔진 쪽)

1. **야자 잎 점묘(디더) 반투명이 실창 1600x900 에서 근경·야간에도 보임** (`screens/a02_clouds_morning_lookup.jpg` 좌하단, `a15_tod_5.jpg`, 헤드리스 비교 `g01_palm_close_headless.jpg`). 엔진 `c40b515`(ECR-G13) 이후 `docs/experiments/exp_f_defects/REPORT.md` 에 적힌 "가장자리 미세 알갱이(TAA 노이즈) 잔존" 과 같은 현상으로, 실창에서는 헤드리스보다 눈에 띕니다. 새 요청서 없이 `pending/2026-12-14_1350_foliage_impostor_shadow_palm_shading.md` (ECR-G12) 끝에 실창 관찰을 덧붙였습니다. 수정은 YunReal-PM.
2. 그 외 엔진 쪽 새 결함 없음. 위 표에서 엔진 요청이 필요한 항목은 없습니다(1번은 기존 G12 에 포함).

## 후속 (게임 쪽, 이번 범위 밖)

- **진행도 세이브 없음**: `ctx.save` 호출이 게임 스크립트에 없습니다. 설정(`ctx.settings`)만 영속됩니다. 진행도 저장은 미니게임 상태 복원(감귤·해녀 위치, 돌탑 층, 봉수대)이 필요한 별도 기능이라 이번에 구현하지 않았습니다. 필요하면 별도 작업으로 요청하십시오.
- 카메라 헤드밥·FOV 킥의 화면 차이는 영상 단계에서 같은 자리 전후 비교로 확인하는 것을 권합니다.
- 소리 품질은 사람이 귀로 확인해야 합니다.

## 요청서 처리

pending 3건 모두 **그대로 둠**(done 이동 없음). 이번에 실창에서 확인된 항목은 `2026-12-03_0958` 표의 ECR-G07(구름·시간대)·ECR-U01(HUD)·ECR-U06(포토)·ECR-U07(설정 영속)·ECR-G10(출력 레벨)이고, 같은 파일에 패드 실기(U02)·스프링암 충돌(U03)·G09(본편 제외)·G05/G03 등 이번 범위 밖 미완 항목이 남아 있습니다. `2026-12-14_1350` 은 G11/G12 가 엔진에서 닫히지 않았습니다.

## 게임 변경

- `scripts/walker_camera.ts`: `L` 키로 현재 위치를 `[pose]` 로그로 출력(자동 구동용 읽기 전용, 게임 동작 변화 없음).
- `tools/playtest/`: 구동 도구 일체. 재현(엔진 루트는 `tools/engine_root.mjs` 규칙):

```powershell
node tools/playtest/a_time_hud_settings.mjs   # 시간대·구름·HUD·설정·재실행 복원
node tools/playtest/b_photo_camera.mjs        # 달리기·점프·포토 모드
node tools/playtest/c_travel_tour.mjs         # 빠른 이동 1~6, 드론 투어
node tools/playtest/e_minigames.mjs           # 미니게임 4종 + 피날레 (약 6분)
node tools/playtest/f_audio.mjs               # 오디오 세션 피크 측정 (Windows 코어 오디오)
```

  결과물은 `out/playtest/`(git 무시)에 쌓입니다. 이 폴더의 `screens/`·`logs/`·`results/` 는 그중 증거만 JPEG 변환·경로 치환해 옮긴 것입니다.
