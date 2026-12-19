"""엔진 72bfba8 신기능(조명·사운드·마감) 장면 구성. generate_jeju_world.build_scene 이 불러 쓴다.

모든 신기능은 FEATURES 표 한 곳에서 켜고 끈다(예산을 넘는 기능은 여기서 False). 근거·측정은
docs/experiments/engine_integration_2026/REPORT.md.
"""
from __future__ import annotations

import math

# 기능 스위치. False 로 두면 장면에서 해당 컴포넌트·필드가 아예 빠져 이전 장면과 같다.
FEATURES = {
    "probe_gi": True,         # 캐스케이드 DDGI 프로브 간접광 (c842b2e)
    "many_lights": True,      # ReSTIR DI 다중 광원 (c842b2e)
    "foliage_sss": True,      # 잎 역광 투과 (0634463)
    "finish": True,           # 필름 그레인 + 약한 색수차 (72bfba8)
    "rock_detail": False,     # 암벽 층리·절리: 백록담 화구벽(56°)에서 등고선 띠로 보여 끔 (ECR-G16)
    "surface_detail": False,  # 절차 표면 마감: 이득 < 비용이라 직접 켜는 옵션 (엔진 문서)
    "audio_2026": True,       # 비동기 파이프라인 + 광선 음향 + HRTF (5dd86e1)
    "proc_audio": True,       # WAV 없는 proc: 소리 (바람·잎·파도·폭포·발걸음)
    "decals": True,           # 절차 데칼 (돌담·오두막·바위)
    "interior": True,         # 오두막 창 인테리어 매핑
    "grass_field": True,      # GPU 베지어 풀 (65b8c15)
    "pivot_wind": True,       # 나무 Pivot 계층 바람 (0634463)
    "waterfall": False,       # 백록담 벽 폭포: 56° 매끈한 화구벽에서는 불투명 막대로 보여 끔 (ECR-G17, REPORT 참조)
}


def postprocess_extra() -> dict:
    """PostProcessVolume 에 더할 필드."""
    pp: dict = {}
    if FEATURES["probe_gi"]:
        pp.update({"probe_gi_enabled": True, "probe_gi_spacing_m": 2.0, "probe_gi_intensity": 2.0})
    if FEATURES["many_lights"]:
        pp.update({"many_lights_enabled": True, "many_lights_candidates": 8})
    if FEATURES["foliage_sss"]:
        pp["foliage_transmission"] = 0.4
    if FEATURES["finish"]:
        pp.update({"film_grain": 0.2, "chromatic_aberration": 0.002})
    if FEATURES["rock_detail"]:
        pp.update({"rock_detail": 0.4, "rock_detail_scale": 2.0})
    if FEATURES["surface_detail"]:
        pp["surface_detail"] = 1.0
    return pp


def listener_extra() -> dict:
    if not FEATURES["audio_2026"]:
        return {}
    return {"async_pipeline": True, "acoustics": True, "binaural": True, "acoustic_rays": 16}


# ---------------------------------------------------------------- 데칼
def _euler_yxz_from_axes(x, y, z):
    """열 x,y,z 를 가진 회전 행렬 R = Ry(a) Rx(b) Rz(c) 의 (b, a, c) 도 (엔진 rotation_euler_deg = pitch, yaw, roll)."""
    r = [[x[0], y[0], z[0]], [x[1], y[1], z[1]], [x[2], y[2], z[2]]]
    b = math.asin(max(-1.0, min(1.0, -r[1][2])))
    if abs(r[1][2]) < 0.9999:
        a = math.atan2(r[0][2], r[2][2])
        c = math.atan2(r[1][0], r[1][1])
    else:
        # 짐벌: 법선이 수평이고 +Z 가 위인 벽면 데칼. 엔진 scene.add_decals 와 같게 (-90, atan2(-nx, -nz), 0)
        a, c = math.atan2(-y[0], -y[2]), 0.0
    return [round(math.degrees(v), 3) for v in (b, a, c)]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def decal(ident, kind, center, normal, size, seed, opacity=0.8, pattern=None, fade=60.0, color=None):
    """상자 로컬 +Y = 표면 법선, +Z = 위쪽(법선에 투영), 로컬 -Y 로 투영. size = (가로 x, 깊이 y, 세로 z) m."""
    n = normal
    up = (0.0, 1.0, 0.0)
    if abs(n[1]) > 0.95:
        up = (0.0, 0.0, 1.0)
    d = sum(u * v for u, v in zip(up, n))
    z = tuple(u - d * v for u, v in zip(up, n))
    zl = math.sqrt(sum(v * v for v in z))
    z = tuple(v / zl for v in z)
    x = _cross(n, z)
    comp = {
        "Transform": {"position": [round(float(v), 3) for v in center],
                      "rotation_euler_deg": _euler_yxz_from_axes(x, n, z),
                      "scale": [float(v) for v in size]},
        "Decal": {"kind": kind, "seed": int(seed), "albedo_strength": float(opacity),
                  "pattern_scale_m": float(pattern or max(size[0], size[2]) / 2.5), "fade_distance_m": float(fade),
                  "normal_strength": 0.6, "roughness_strength": 0.0, "angle_fade_deg": 80.0,
                  **({"color": color} if color else {})}}
    return {"id": ident, "name": ident, "tags": ["decal", "finish"], "components": comp}


def yaw_of(q):
    return math.degrees(2.0 * math.atan2(q[1], q[3]))


def _flat(yaw_deg):
    """Ry(yaw) 의 로컬 +X, +Z 가 가리키는 월드 방향."""
    r = math.radians(yaw_deg)
    return (math.cos(r), 0.0, -math.sin(r)), (math.sin(r), 0.0, math.cos(r))


def build_decals(L, H, max_count=220):
    """돌담 면(이끼·물 얼룩), 오두막 벽(처마 물 얼룩·바닥 때·측면 균열), 바위(이끼·균열)에 절차 데칼.
    위치는 레이아웃 인스턴스에서 결정론적으로 정한다."""
    out = []
    # 돌담: 선분 로컬 +X 방향, 두께 방향 ±Z. 길이 = 4 m * scale.x, 높이 1.15 m
    for i, (pos, q, s) in enumerate(L.inst.get("wall", [])):
        if i % 4:
            continue
        ax, az = _flat(yaw_of(q))
        side = 1.0 if (i // 4) % 2 == 0 else -1.0
        nrm = (az[0] * side, 0.0, az[2] * side)
        ln = 4.0 * s[0]
        c = (pos[0] + nrm[0] * 0.26, pos[1] + 0.62, pos[2] + nrm[2] * 0.26)
        kind = ("water_stain", "moss", "grime")[(i // 4) % 3]
        out.append(decal(f"decal_wall_{i}", kind, c, nrm, (ln * 0.92, 0.5, 1.1), 100 + i, 0.75))
    # 오두막: w 6.6, d 3.8, 벽 높이 2.0 (로컬 +Z 앞면). 지붕 처마 0.75 m 가 앞·뒤를 덮는다
    for i, (pos, q, s) in enumerate(L.inst.get("house", [])):
        ax, az = _flat(yaw_of(q))
        sc = s[0]
        for tag, nrm, half, w, kind in (("f", az, 1.9, 6.4, "water_stain"), ("b", (-az[0], 0, -az[2]), 1.9, 6.4, "moss"),
                                        ("l", (-ax[0], 0, -ax[2]), 3.3, 3.6, "crack"), ("r", ax, 3.3, 3.6, "water_stain")):
            c = (pos[0] + nrm[0] * (half * sc + 0.02), pos[1] + 1.15, pos[2] + nrm[2] * (half * sc + 0.02))
            out.append(decal(f"decal_house{i}_{tag}", kind, c, nrm, (w * sc, 0.5, 2.0), 300 + i * 7, 0.9, pattern=1.2))
            c2 = (c[0], pos[1] + 0.3, c[2])
            out.append(decal(f"decal_house{i}_{tag}_base", "moss" if tag in "fb" else "grime", c2, nrm, (w * sc, 0.5, 0.8), 400 + i * 7, 1.0, pattern=0.9))
    # 바위: 윗면 이끼, 옆면 균열
    for i, (pos, q, s) in enumerate(L.inst.get("rock", [])):
        if i % 5:
            continue
        sz = 1.2 * s[0]
        out.append(decal(f"decal_rock_{i}_moss", "moss", (pos[0], pos[1] + 0.55 * sz, pos[2]), (0.0, 1.0, 0.0),
                         (1.5 * sz, 1.0, 1.5 * sz), 500 + i, 0.7))
        ax, az = _flat((i * 71) % 360)
        out.append(decal(f"decal_rock_{i}_crack", "crack", (pos[0] + az[0] * 0.6 * sz, pos[1] + 0.35 * sz,
                                                           pos[2] + az[2] * 0.6 * sz), az, (1.2 * sz, 0.8, 0.9 * sz), 600 + i, 0.8))
    return out[:max_count]  # 벽 73 + 오두막 72 + 바위 90 안팎 (예산 확인용 상한)


# ---------------------------------------------------------------- 오두막 창 인테리어 매핑
PANE_W, PANE_H = 0.85, 0.65   # jeju_props.chogajip 의 창 크기와 같다
HOUSE_D = 3.8                 # chogajip 기본 깊이 (앞면 z = d/2)


def build_interior_pane(meshes_dir):
    """창 유리 판 glTF (UV = 미터, 탄젠트 포함). 재질은 비워 두고 MeshRenderer.material 이 인테리어 재질을 건다."""
    from jeju_gltf import GltfBuilder, box
    g = GltfBuilder("window_pane")
    mat = g.material("pane", color=(0.05, 0.05, 0.05, 1.0), roughness=0.3)
    g.node(g.mesh("window_pane", [(box(PANE_W, PANE_H, 0.01, uv_scale=1.0), mat)]), name="window_pane")
    g.save(meshes_dir / "window_pane.gltf")


def build_interior_windows(L):
    """오두막마다 앞면 창 2개 위에 인테리어 매핑 판을 덮는다 (환경 glTF 의 발광 창 박스 앞 면 +0.005 m)."""
    out = []
    for i, (pos, q, s) in enumerate(L.inst.get("house", [])):
        yaw = yaw_of(q)
        ax, az = _flat(yaw)
        for k, wx in enumerate((-2.0, 2.0)):
            lx, ly, lz = wx, 1.15, HOUSE_D / 2 + 0.066
            p = (pos[0] + ax[0] * lx * s[0] + az[0] * lz * s[0], pos[1] + ly * s[1],
                 pos[2] + ax[2] * lx * s[0] + az[2] * lz * s[0])
            out.append({"id": f"window_interior_{i}_{k}", "name": f"WindowInterior{i}_{k}", "tags": ["interior", "finish"],
                        "components": {
                            "Transform": {"position": [round(v, 3) for v in p], "rotation_euler_deg": [0.0, round(yaw % 360, 3), 0.0],
                                          "scale": [float(s[0])] * 3},
                            "MeshRenderer": {"mesh": "../assets/meshes/window_pane.gltf",
                                             "material": "../materials/window_interior.yun.mat.json",
                                             "cast_shadows": False, "visible": True}}})
    return out


# ---------------------------------------------------------------- 사운드 (proc: 절차 소리)
def find_shore_points(H, center, radius=170.0, n=3, sep=70.0, step=8.0):
    """center 주변에서 수선(H 약 0.2~0.9 m, 바다 쪽 15 m 안에 H<-0.3)을 greedy 로 n 개 고른다."""
    cx, cz = center
    cand = []
    r = -radius
    while r <= radius:
        q = -radius
        while q <= radius:
            x, z = cx + r, cz + q
            h = float(H(x, z))
            if 0.2 <= h <= 0.9 and any(float(H(x + dx, z + dz)) < -0.3 for dx, dz in
                                       ((15, 0), (-15, 0), (0, 15), (0, -15), (11, 11), (-11, -11), (11, -11), (-11, 11))):
                cand.append((math.hypot(r, q), x, z))
            q += step
        r += step
    cand.sort()
    picked = []
    for _, x, z in cand:
        if all(math.hypot(x - px, z - pz) >= sep for px, pz in picked):
            picked.append((x, z))
        if len(picked) >= n:
            break
    return picked


FOOTSTEP_VOLUME = 0.45
# 믹스: 환경음은 모두 "들릴 듯 말 듯" 서브 믹스 (플레이테스트 피드백). 발소리만 또렷하게 앞에 둔다.
VOL_WIND = 0.07
VOL_WAVES = 0.20
VOL_LEAVES = 0.11  # 엔진 7edee15 의 새 proc:leaves 는 같은 강도에서 RMS 가 약 0.6배(0.042 -> 0.025)라 0.07 에서 올림
VOL_WATERFALL = 0.18


def find_surf_points(L, H, center, radius=230.0, n=1, sep=90.0, step=6.0, calm=()):
    """파도가 실제로 부서지는 곳: 해저가 가파르고(포말 강도 큰 곳) 해안 바위·주상절리 가까운 수선.
    잔잔한 완경사 해변(calm 사각형 + 여유)과 모래 만은 뺀다. 반환: [(x, z, score)], score = 0~1 (파도 세기)."""
    cx, cz = center
    rocks = [(p[0], p[2]) for k in ("rock", "columns") for p, _, _ in L.inst.get(k, [])]
    dirs = [(math.cos(a), math.sin(a)) for a in [i * math.pi / 4 for i in range(8)]]
    cand = []
    r = -radius
    while r <= radius:
        q = -radius
        while q <= radius:
            x, z = cx + r, cz + q
            h = float(H(x, z))
            if 0.2 <= h <= 1.2 and not any(x0 - 40 <= x <= x1 + 40 and z0 - 40 <= z <= z1 + 40 for x0, x1, z0, z1 in calm):
                low = min(float(H(x + dx * 14, z + dz * 14)) for dx, dz in dirs)
                if low < -0.4:
                    slope = min(1.0, (h - low) / 14.0 / 0.25)               # 해저 경사 1:4 이면 1
                    d_rock = min((math.hypot(x - rx, z - rz) for rx, rz in rocks), default=999.0)
                    near = max(0.0, 1.0 - d_rock / 35.0)                      # 바위 35 m 안
                    score = 0.6 * slope + 0.4 * near
                    if score >= 0.35:
                        cand.append((score, x, z))
            q += step
        r += step
    cand.sort(reverse=True)
    picked = []
    for sc, x, z in cand:
        if all(math.hypot(x - px, z - pz) >= sep for px, pz, _ in picked):
            picked.append((x, z, sc))
        if len(picked) >= n:
            break
    return picked


def waves_clip(score):
    """파도 세기 score(0~1) -> 클립. 센 바위 해안일수록 파고·흰 거품이 크다."""
    return f"proc:waves?wind_speed={7 + 5 * score:.1f}&wave_height={0.5 + 0.9 * score:.2f}&wave_length=45&whitecaps={0.15 + 0.35 * score:.2f}&gain=1.0"


def build_audio(L, H, regions, wind_entity_id="jeju_wind", calm=()):
    """바람 침대(WindSettings 구동), 해안 파도, 곶자왈 잎, 발걸음(플레이어 몸), 백록담 폭포 소리. 반환: (새 엔티티, 추가 컴포넌트 {id: {컴포넌트}})."""
    ents, extra = [], {}
    if not FEATURES["proc_audio"]:
        return ents, extra
    # 바람: 전역 침대 (WindSettings 의 strength·gust 로 매 프레임 구동). 실내 진입 시 믹서 파라미터 "outdoor" 가 0 이 되어
    # 야외 침대가 사라지고 "indoor" 침대(아주 작은 소리)만 남는다 (scripts/hut_interior.ts)
    extra[wind_entity_id] = {"AmbientLayer": {"clip": "proc:wind?gain=0.8", "volume": VOL_WIND, "parameter": "outdoor",
                                              "range_min": 0.5, "range_max": 1.5, "fade_width": 0.4, "fade_seconds": 0.6}}
    ents.append({"id": "jeju_wind_indoor", "name": "WindIndoor", "tags": ["audio"], "components": {
        "Transform": {"position": [0, 0, 0], "rotation_euler_deg": [0, 0, 0], "scale": [1, 1, 1]},
        "AmbientLayer": {"clip": "proc:wind?gain=0.8&strength=0.15", "volume": VOL_WIND * 0.3, "parameter": "outdoor",
                         "range_min": -0.5, "range_max": 0.5, "fade_width": 0.4, "fade_seconds": 0.6}}})
    # 파도: 평평한 해변이 아니라 실제로 파도가 부서지는 바위 해안·가파른 곳에만. 거리 감쇠는 가파르게(60 m 안에서야 들린다)
    coast = [("hyeopjae", (-520.0, 175.0), 1), ("seopji", (418.0, 240.0), 2), ("seongsan", (576.0, -18.0), 2),
             ("orchard_coast", (-108.0, 250.0), 1), ("biyang", (-640.0, -110.0), 1)]
    k = 0
    for tag, c, n in coast:
        for x, z, sc in find_surf_points(L, H, c, n=n, calm=calm):
            k += 1
            ents.append({"id": f"sound_waves_{k}", "name": f"SoundWaves{k}", "tags": ["audio", "waves"], "components": {
                "Transform": {"position": [round(x, 2), 0.6, round(z, 2)], "rotation_euler_deg": [0, 0, 0], "scale": [1, 1, 1]},
                "AudioSource": {"clip": waves_clip(sc), "volume": round(VOL_WAVES * (0.6 + 0.8 * sc), 3), "looping": True,
                                "play_on_start": True, "spatial": True, "min_distance": 8.0, "max_distance": 140.0,
                                "attenuation": "inverse", "rolloff": 1.6, "occlusion_enabled": True}}})
            print(f"      파도 음원 {k} ({tag}) x={x:.0f} z={z:.0f} 세기={sc:.2f}")
    # 곶자왈 잎 소리: 숲 나무 중 곶자왈 쪽(0,-33 근처)과 서부 숲에서 간격을 두고 고른다
    trees = [t for t in L.fol.get("forest", [])]
    trees.sort(key=lambda t: (t[0][0] ** 2 + (t[0][2] + 33.0) ** 2))
    picked = []
    for (x, y, z), *_ in trees:
        if all(math.hypot(x - px, z - pz) > 28.0 for px, _, pz in picked):
            picked.append((x, y, z))
        if len(picked) >= 8:
            break
    for i, (x, y, z) in enumerate(picked):
        ents.append({"id": f"sound_leaves_{i + 1}", "name": f"SoundLeaves{i + 1}", "tags": ["audio", "leaves"], "components": {
            "Transform": {"position": [round(x, 2), round(y + 5.5, 2), round(z, 2)], "rotation_euler_deg": [0, 0, 0], "scale": [1, 1, 1]},
            "AudioSource": {"clip": f"proc:leaves?density=0.7&gain=1.0&seed={i + 1}", "volume": VOL_LEAVES, "looping": True, "play_on_start": True,
                            "spatial": True, "min_distance": 5.0, "max_distance": 45.0}}})
    # 발걸음: CharacterController 가 붙은 엔티티는 grounded(지면 접촉)일 때만 걸음을 세는데 플레이어 캡슐은 BODY_LIFT 만큼
    # 떠 있어 영영 울리지 않았다. 캡슐을 따라가는 별도 엔티티(Transform 이동량으로 보폭 계산)에 둔다. scripts/player_steps.ts
    ents.append({"id": "player_steps", "name": "PlayerSteps", "tags": ["audio", "footsteps"], "components": {
        "Transform": {"position": [-478.0, 2.35, 178.0], "rotation_euler_deg": [0, 0, 0], "scale": [1, 1, 1]},
        "ScriptComponent": {"module_path": "scripts/player_steps.ts", "props_json": "{}", "enabled": True},
        "AudioSource": {"clip": "proc:footsteps?hardness=0.45&stride=1.5&gain=1.0", "volume": FOOTSTEP_VOLUME,
                        "looping": True, "play_on_start": True, "spatial": False}}})
    return ents, extra


def build_waterfall(H, lake_level, center=(0.0, 0.0), theta_deg=180.0, r_foot=20.4, r_top=29.0):
    """백록담 화구 안쪽 벽을 타고 호수로 떨어지는 폭포(+ proc:waterfall 소리). 시트는 지형 위 0.35 m 를 따라간다."""
    t = math.radians(theta_deg)
    ux, uz = math.cos(t), math.sin(t)                 # 중심 -> 바깥 방향
    fx, fz = center[0] + ux * r_foot, center[1] + uz * r_foot
    # 엔티티 로컬 +Z = 바깥 방향 (yaw: Ry(a) z = (sin a, 0, cos a) = (ux, 0, uz))
    yaw = math.degrees(math.atan2(ux, uz))
    pts, n = [], 6
    for i in range(n):
        r = r_top + (r_foot - r_top) * i / (n - 1)   # 위(안쪽이 아니라 테두리 쪽) -> 호수
        px, pz = center[0] + ux * r, center[1] + uz * r
        d = r - r_foot
        y = float(H(px, pz)) + 0.35 - lake_level
        pts.append([0.0, round(y, 3), round(d, 3)])
    drop = pts[0][1] - pts[-1][1]
    ent = {"id": "baengnokdam_waterfall", "name": "BaengnokdamWaterfall", "tags": ["water", "waterfall"], "components": {
        "Transform": {"position": [round(fx, 3), lake_level, round(fz, 3)], "rotation_euler_deg": [0, round(yaw, 3), 0], "scale": [1, 1, 1]},
        "Waterfall": {"path": pts, "width_m": 2.0, "spread": 2.2, "bulge_m": 0.1, "lip_speed_mps": 1.2,
                      "opacity": 0.6, "foam": 0.35, "foam_depth_m": 0.4, "pool_foam_radius_m": 2.0},
        "AudioSource": {"clip": f"proc:waterfall?lip_speed=1.2&drop={drop:.1f}&width=2.0&gain=1.0", "volume": VOL_WATERFALL,
                        "looping": True, "play_on_start": True, "spatial": True, "min_distance": 4.0, "max_distance": 70.0}}}
    return ent


# GPU 베지어 풀 (65b8c15). 레이어 0 = 풀밭, 1 = 억새. 기존 FoliageField 잔디 메시와 함께 쓴다(밀도는 측정으로 정함)
# 2차: 성긴 짙은 잎(멀리서 검은 조각처럼 보임) -> 짧고 촘촘한 잔디밭(지형 색에 맞춘 밑동·끝 색, 바닥 섞기 0.6)
GRASS_FIELD = {"density_per_m2": 90.0, "radius_m": 26.0, "fade_m": 10.0, "lod_distance_m": 8.0, "far_keep": 0.3,
               "min_height_m": 0.08, "max_height_m": 0.24, "width_m": 0.011, "bend": 0.4,
               "base_color": [0.075, 0.09, 0.025], "tip_color": [0.30, 0.28, 0.10], "color_variation": 0.45,
               "ground_blend": 0.6, "root_ao": 0.3, "roughness": 0.7, "translucency": 0.5,
               "clump_size_m": 0.5, "clump_strength": 0.4, "patch_size_m": 8.0, "patch_coverage": 0.85,
               "layer_density": [1.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], "min_normal_y": 0.8,
               "min_altitude_m": 0.8, "max_altitude_m": 900.0}
