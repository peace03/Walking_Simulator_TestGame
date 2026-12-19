# 포토리얼 2차 — 남은 절차형 에셋 실사 교체 + 룩뎁 (브랜치 peace03/photoreal-pass2)

기준: 1차 결과 `98f918c`, 엔진 `7edee15`(origin/main 과 같음, 새 커밋 없음). **엔진 빌드 안 함**(기존 release 빌드 재사용), 엔진 소스 수정 없음.
출처·라이선스: [`../../PHOTOREAL_ASSETS.md`](../../PHOTOREAL_ASSETS.md) "2차" 표(모두 Poly Haven CC0).

## 한 일

| 영역 | 전(98f918c) | 후 |
| --- | --- | --- |
| 초가 지붕 | 매끈한 타원 돔 + reed_roof 텍스처 | `thatch_roof`: 초타원 돔 + 두께 0.32~0.36 m 처마 단면(들쭉날쭉) + 처마 밑면 + 새끼줄 격자. 재질 thatch_roof_angled(볏짚) + 따뜻한 짚색 |
| 잔디 | 절차 카드 + GrassField(어두운 파편처럼 보임) | grass_medium_01 스캔 조각(LOD0)·아틀라스 카드(LOD1, 10 m) + GrassField 짧고 촘촘한 잔디밭 설정 |
| 억새 | 절차 카드 | grass_medium_02 잎 + 실사 이삭 아틀라스(`ph_eulalia`) |
| 야자 | 절차 줄기·잎 | 메시는 절차형(스캔 없음), 잎(소엽 28장 잎줄기)·줄기 표면은 실사 텍스처(`ph_palm`, palm_bark) + 마른 잎 4장 |
| 귤나무 | 절차 잎 카드·구 열매 | island_tree_02 잎 카드(`ph_citrus_leaf`) 3,500장 + 귤 껍질 텍스처 열매 60개, LOD1 360장 |
| 소품 | 절차 귤·바구니·소라·테우 | food_lime(귤)·wicker_basket_02·lambis_shell·dead_tree_trunk_02(테우 통나무 9개) 스캔 |
| 해변 | 없음 | 유목 7개·소라 껍데기 18개 산포 |
| 룩뎁(경로 D) | 맑은 오후 | 구름 0.45·미 산란 1.2e-5·하늘 0.85·화이트밸런스 [1.08,1,0.88]·대비 1.15·채도 0.85·비네팅, 국지 안개 4개(서·북 바다 연무, 한라 기슭, 백록담 물안개), 지형 매크로 색 0.5 |
| 성능 | — | `FoliageField.shadow_mesh_cascades 1`(경로 D7 방식: 먼 캐스케이드는 임포스터 캐스터), 귤 LOD1 20 m·임포스터 60 m |

## 가드레일

| 기준 | 전(98f918c 재측정) | 후 |
| --- | --- | --- |
| 1080p p50, 32시점 중앙값 | 12.64 ms | **12.58 ms** |
| 최악 시점 p50 | palm_far_shadow **15.51**(초과), orchard_rows 14.02 | **choga 13.55**(orchard_rows 13.22) |
| GPU p50 중앙값 | 10.58 | 10.54 |
| 검증 오류 / 재질 경고 | 0 / 0 | **0 / 0**(39시점, 검증 레이어 켬) |
| 창 모드 WASD 오두막 | — | `h_hut.mjs pass2_final`: 올레→문→실내 뒷벽 선반까지 이동. 야외 0.0388 → 실내 0.00062 = **약 -35.9 dB** |
| 테스트 | — | unittest 12/12, tsc 통과 |

측정: `capture_views --perf 300 --rounds 2`, 1920x1080, 검증 끔. 같은 GPU 를 쓰는 다른 작업 프로세스가 있으면 시점별 값이 ±1~3 ms 흔들려(p95 급등) 조용할 때 재측정한 값을 씁니다(ECR-P07).
마지막 재질 조정(귤잎 거칠기·노멀, 초가 색) 뒤 무거운 8시점 재측정: 최대 halla_forest 13.27 ms.

## 전/후 캡처 (절대 경로, 오너 승인 전 삭제 금지)

기준 폴더 `C:\Users\yph20\orca\workspaces\Walking_Simulator_TestGame\photoreal-pass2\out\`
- 좌우 비교(왼쪽 98f918c, 오른쪽 2차) `compare\<시점>.jpg` 24장. 원본 `views\before\<시점>\lit.png` / `views\after\<시점>\lit.png`, 성능 `views\perf_before\`·`views\perf_after\summary.json`, 플레이 `playtest\pass2_final_0*.png`
- 저장소 요약 6장: `shots/`

## 한계·후속

- 야자 메시 형태·테왁(주황 부표)·등대·부두는 여전히 절차형(CC0 스캔 없음).
- 근경 GrassField 잎이 밝은 하늘 아래 검은 점처럼 보이는 곳이 남음(ECR-P05).
- 원거리 야자는 임포스터에서 잎이 가늘어 막대처럼 보임.
- 엔진 요청: `docs/engine_requests/pending/2026-12-19_2330_photoreal_pass2_foliage_cards.md`(ECR-P05~P08). 이전 ECR-P01~P04 는 엔진 새 커밋이 없어 미완료 그대로.
