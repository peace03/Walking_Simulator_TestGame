# YunReal 엔진 요청서 — 72bfba8 신기능 통합 중 발견한 문제·요구

| 항목 | 내용 |
| :--- | :--- |
| 작성일시 | 2026-12-19 10:30 KST |
| 상태 | 미완료 / pending |
| 출처 프로젝트 | Walking_Simulator_TestGame (브랜치 `peace03/engine-integration-2026-features`) |
| 대상 엔진 | C:\project\game\YunReal (`72bfba8` Release, 이 작업에서 `3f7ef76` 에서 ff 후 증분 빌드) |
| 담당 | YunReal-PM |
| 완료일 | - |
| 검증 메모 | - (엔진 커밋 / 검증 방법) |

측정·근거: `docs/experiments/engine_integration_2026/REPORT.md`. 모두 RTX 3070 Laptop, 1920x1080, Release, `--no-validation`(성능) / 검증 레이어 켠 캡처(오류 0).

## 요약 표

| ID | 영역 | 우선순위 | 요약 | 상태 |
| :--- | :--- | :---: | :--- | :---: |
| ECR-G14 | 그래픽·조명 | P1 | 프로브 GI 를 켜면 그늘진 면이 이전(HDRI 환경광)보다 어둡고 푸르다. 지면 반사광(모래 바운스)이 약함 | 미완료 |
| ECR-G15 | 그래픽·재질 | P1 | glTF 재질에 박은 값으로는 `interior_*`·`terrain_blend_*`·`parallax_*` 를 쓸 수 없고, 창 하나마다 별도 엔티티(MeshRenderer.material)가 필요 | 미완료 |
| ECR-A01 | 오디오 | P1 | 광선 음향(`acoustics`)이 정적 박스 Collider 만 본다. 게임 충돌은 mesh 콜라이더 1개라 RT60·차폐·회절이 사실상 꺼짐 | 미완료 |
| ECR-A02 | 오디오 | P2 | `proc:footsteps` 표면 경도(`hardness`)가 클립에 고정이다. 지형 레이어(모래·풀·자갈·돌) 따라 바뀌는 바인딩 없음 | 미완료 |
| ECR-A03 | 오디오 | P3 | `proc:waves` 의 ECS 구동은 같은 엔티티의 `WaterSurface` 에서만 읽는다. 해안에 배치한 음원마다 수면 컴포넌트를 둘 수 없어 값을 클립에 고정함 | 미완료 |
| ECR-G16 | 그래픽·지형 | P2 | `rock_detail` 이 가파른 대형 화구벽(백록담)에서 등고선·타일 같은 띠로 보인다(1.0/0.6/0.4 모두). 게임에서는 끔. 층 두께·강도의 거리·면적 의존 페이드 필요 | 미완료 |
| ECR-G17 | 그래픽·물 | P3 | `Waterfall` 시트가 경사 56° 화구벽을 따라 놓이면 불투명 크림색 막대처럼 보인다(foam 0.9→0.35, opacity 0.85→0.6 로 낮춰도 잔존). 게임에서는 폭포(와 소리)를 끔. 수직에 가까운 절벽이 아니면 쓸 수 없는지 확인 필요 | 미완료 |
| ECR-G18 | 그래픽·데칼 | P3 | 절차 데칼(균열·물 얼룩)이 어두운 현무암 벽에서는 거의 안 보인다(곱셈 어두움만). 이끼는 보임. 밝기/채도 있는 얼룩색 옵션 필요 | 미완료 |
| ECR-R01 | 안정성 | P1 | `scene.load` 를 같은 프로세스에서 RT 조명(프로브 GI + ReSTIR)이 켜진 장면으로 반복하면 4번째 로드 뒤 `vk::Device::getSemaphoreCounterValue: ErrorDeviceLost` | 미완료 |

## ECR-G14 프로브 GI 그늘 톤

- 현상: `probe_gi_enabled` 만 켜면(`probe_gi_intensity` 1) 오두막 벽·돌담 같은 그늘 면이 켜기 전보다 확연히 어둡고 푸르다. 햇빛 면은 거의 같다.
- 게임 쪽 완화: 세기 2.0 으로 올려 밝기를 맞춤(3.5 는 더 밝아지나 색 편향은 그대로). 푸른 기운은 하늘 간접광이 지배해서이고, 모래 바닥(밝은 햇빛 면)이 주는 따뜻한 바운스가 약하다.
- 요청: (a) 프로브 복사에서 지면 바운스(햇빛 면 알베도 × 조도)를 더 반영하거나 `probe_gi_ground_bounce` 같은 조절 값, (b) `probe_gi_intensity` 와 별도로 `probe_gi_tint` 또는 IBL 환경광과의 혼합 비율.
- 재현: `node tools/capture_views.mjs --out out/x --only hut_wall_close --variants docs/experiments/engine_integration_2026/variants.json --apply off_probe_gi`(끔) 와 `--apply`(없음) 비교.

## ECR-G15 glTF 재질로 못 쓰는 신규 재질 키

- 게임은 소품 재질을 glTF 에 굽는다(`tools/prop_materials.py`). 그런데 창 인테리어(`interior_*`)는 `.yun.mat.json` 을 `MeshRenderer.material` 로 걸어야만 동작해서, 오두막 앞면마다 별도 유리판 엔티티를 두었다(`tools/engine2026.py build_interior_windows`, 18개).
- 요청: glTF 재질 이름별 재질 덮어쓰기(`MeshRenderer.part_materials`, FoliageField 종에는 이미 있음) 또는 glTF `extras` 로 위 스칼라를 읽기.

## ECR-A01 광선 음향이 mesh 콜라이더를 무시

- 엔진 문서(03 스키마 문서 "2026 사운드"): `acoustics` 는 정적 **박스** `Collider` 로 BVH 를 만든다. 게임 충돌은 `JejuCollision` 하나의 `shape: mesh` 콜라이더와 캐릭터 캡슐뿐이다. 켜 두었지만(`acoustics: true`) 거의 효과가 없을 것으로 본다(귀로 검증 못 함).
- 요청: mesh 콜라이더·지형 하이트필드를 BVH 에 포함, 또는 콜라이더별 음향 재질.

## ECR-R01 반복 scene.load 뒤 DeviceLost

- 재현(3/3): `node tools/capture_views.mjs --out out/x --views default --only hut_front,hut_wall_close,choga,orchard,spawn --perf 200 --rounds 3 --frames 2 --perf-variants scene,off_interior --variants docs/experiments/engine_integration_2026/variants.json`. 한 프로세스에서 창 인테리어 판이 있는 장면을 그린 뒤 `scene.load` 로 판 엔티티만 뺀 장면으로 바꾸고 `render.profile_frame` 하면 `vk::Device::getSemaphoreCounterValue: ErrorDeviceLost`. 시점을 `spawn,choga` 2개나 `hut_front` 1개로 줄이면 통과(간헐적). `off_interior` 단독 프로세스도 통과. 검증 레이어 오류 로그 없음.
- 추정(미확인): 이전 장면의 인테리어 재질 PSO·디스크립터가 `scene.load` 뒤 남아 새 장면과 어긋남. 또는 RT(프로브 GI·ReSTIR) 리소스 재생성 경합. 게임 플레이는 씬 재로드가 없어 영향 없음, 변형 측정 도구만 3개씩 별 프로세스로 나눠 우회.
