# YunReal 엔진 요청서 — 오너 플레이테스트 오디오 피드백에서 나온 요구

| 항목 | 내용 |
| :--- | :--- |
| 작성일시 | 2026-12-19 15:00 KST |
| 상태 | 미완료 / pending |
| 출처 프로젝트 | Walking_Simulator_TestGame (브랜치 `peace03/playtest-feedback-fixes`) |
| 대상 엔진 | C:\project\game\YunReal (`72bfba8` Release, 엔진 수정·재빌드 없음) |
| 담당 | YunReal-PM |
| 완료일 | - |
| 검증 메모 | - |

근거·측정: `docs/experiments/playtest_feedback_fixes/REPORT.md`.

| ID | 영역 | 우선순위 | 요약 |
| :--- | :--- | :---: | :--- |
| ECR-A04 | 오디오·DSP | P1 | `proc:leaves` 가 "보글보글/빗자루" 같다는 평. 게임은 볼륨만 0.4 -> 0.07 로 낮췄다. DSP 개선은 PM 진행분에 맡김. 아래 관찰 참고 |
| ECR-A05 | 오디오·발소리 | P1 | `CharacterController` 가 붙은 엔티티의 `proc:footsteps` 는 `CharacterState.grounded` 일 때만 걸음을 센다(`audio_gather.cpp`). 지면에서 띄운 캡슐(gravity_factor 0, 스크립트가 높이를 정함)은 영영 울리지 않는다. 문서에 한 줄 경고하거나 `ignore_grounded`(또는 `CharacterState.grounded` 대신 속도만) 옵션을 요청 |
| ECR-A06 | 오디오·믹서 | P3 | `AmbientLayer.parameter` 가 아직 한 번도 설정 안 된 이름일 때의 기본값(0 으로 보임)을 문서화. 게임은 실내 차폐용 `outdoor` 를 스크립트가 첫 프레임에 1 로 쓴다 |
| ECR-A07 | 오디오·음향 | P3 | 비-박스 정적 콜라이더(mesh)가 `acoustics` 입력이 아니다(ECR-A01 연장). 게임은 초가 실내만 벽·바닥·천장 박스를 따로 두었다. 지형·큰 구조물은 여전히 못 막는다 |

## ECR-A04 관찰 (DSP 쪽 참고)

- 잎 소리 `density=0.6`, 바람 `strength=1.0`: 단일 대역 잡음 깜박임 + 크래클이 "보글보글" 으로 들림. 나무 한 그루가 아닌 숲(8개 음원)이 겹치면 위상 없는 비슷한 깜박임이 합쳐져 빗자루 쓰는 소리로 바뀜.
- 제안: 음원마다 `seed` 와 깜박임 주기를 다르게(게임은 아직 seed 를 안 준다), 크래클을 줄이고 중역 잡음을 늘림, 바람 세기 연동 시 천천히 변하는 저역 통과.
