"""G01·G02 본안 지형 에셋 생성기 (Terrain 컴포넌트용). 결정론적: 같은 입력이면 바이트까지 같은 출력.

사용법 (프로젝트 루트에서):
    python tools/gen_terrain_assets.py            # 전체 생성 -> assets/terrain/
    python tools/gen_terrain_assets.py --sheets   # + 확인 시트·색 비교 수치 -> out/terrain_assets/

출력 (assets/terrain/):
    jeju_h05.r16           하이트맵 0.5m 간격 3401x2081, raw u16 LE (엔진 asset::load_heightmap 규약)
    splat0.png, splat1.png 스플랫 RGBA8 2장 = 레이어 0~3, 4~7 가중치. 0.5m 셀 중심 3400x2080
    macro_albedo.png       매크로 알베도 4096² (bake_region 에서 2m 미만 고주파 노이즈만 뺀 색)
    layers/L<n>_<이름>_{albedo,normal,orm}.jpg, _height.png   레이어 8종 2048² (CC0 Poly Haven 원본 변환)
    terrain.json           씬 Terrain 컴포넌트에 넣을 값 (경로는 scenes/ 기준)

레이어 원본은 out/terrain_src/ 에 내려받아 md5 를 확인한다(저장소 밖, .gitignore 대상).
높이·마스크 수식은 tools/jeju_terrain.py 와 tools/generate_jeju_world.py 를 import 해서 그대로 쓴다(수정하지 않음).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_jeju_world as W  # noqa: E402  (모듈 상단은 상수·함수 정의뿐)
import jeju_textures as T  # noqa: E402
from jeju_terrain import HALLA, LAKE_LEVEL, SAEBYEOL, SEONGSAN, jeju_height  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "assets/terrain"
SRC = ROOT / "out/terrain_src"
SHEETS = ROOT / "out/terrain_assets"
X0, X1, Z0, Z1 = W.TX0, W.TX1, W.TZ0, W.TZ1
SP = 0.5
NW, NH = int(round((X1 - X0) / SP)) + 1, int(round((Z1 - Z0) / SP)) + 1  # 3401 x 2081
LAYER_RES = 2048
TILING_M = 2.0  # 2048 px / 2 m = 1024 px/m (엔진 경고 기준 충족)
CLIFF_LAYER = 6
# 절벽·분화구 벽 굴곡(out/apply_9b59af0/REPORT.md): 엔진 매크로 노말 + 급경사 디테일. 절벽 레이어(L6)는 다른 레이어와 같은 2m.
# 매크로 노말은 전환 전 메시 지형이 쓰던 전체 베이크(generate_jeju_world.bake_region("terrain"), 같은 범위·규약) 그대로다.
# macro_bake 의 저주파 노말보다 진폭이 약 2.8배라 협재 밖 해안의 물속 포말 줄무늬도 돌아온다.
MACRO_NORMAL = "../assets/textures/terrain_normal.png"
STEEP_DETAIL_TILING_M = 16.0  # 절벽 레이어 노말을 16m 로 절벽 경사에 한 번 더 얹음(엔진 권장: 레이어 타일링의 약 8배)
# 근경 매크로 틴트: 레이어 결 x (매크로 / 레이어 평균색). 옛 메시 지형의 매크로 알베도에 있던 성산 층리, 절벽 암색 얼룩,
# 해안 포말 띠(협재 밖)를 근경에서도 보이게 한다. 0 이면 40~120m 안쪽이 레이어 평균색 하나로 매끈해진다.
MACRO_TINT = 1.0  # 매크로 노말을 쓰는 지금도 필요: 0 이면 절벽이 레이어 원색(주황 갈색)이 되고 성산 층리가 사라진다(apply_9b59af0 §1)
# L0 잔디 거칠기 평균. 지형 셰이더가 원경(detail_fade 40~120m)에서 거칠기를 0.85 로 고정하므로 근경 L0 도 0.85 로 맞춘다.
# 0.69 그대로면 근경 잔디가 하늘을 더 반사해 협재 히어로 패치(0.93)와 직선 색 경계가 생긴다(out/hero_boundary/REPORT.md).
L0_ROUGHNESS = 0.85
# 레이어 배열 BC3(알베도+높이)/BC1(노멀·ORM) 로드 시 압축. 2048² x 8레이어 512 -> 85 MiB, 실창 VRAM 1655 -> 1232 MB.
# 화면은 3배 확대 크롭에서도 같고, 첫 안내는 약 +0.4초(엔진 CPU 인코딩) 늘어난다(out/apply_499dad2/REPORT.md §2)
COMPRESS_LAYERS = True

# 슬롯: (이름, Poly Haven id, 색 기준: 'hero' = 히어로 알베도, 'macro' = 매크로 알베도)
# 원본 2k JPG 파일명과 md5 는 api.polyhaven.com/files/<id> (2026-12-04 조회) 값.
LAYERS = [
    ("grass", "leafy_grass", "hero", {
        "diff": ("leafy_grass_diff_2k.jpg", "8014f4dace676a62ed71b3dd76119dae"),
        "nor": ("leafy_grass_nor_dx_2k.jpg", "82936efe4dd20543414cb55d47a9f53c"),
        "arm": ("leafy_grass_arm_2k.jpg", "64f2eb364e806301df19edc7a67d65bb"),
        "disp": ("leafy_grass_disp_2k.jpg", "9c0a5f6c375be590bda0c28e2c1dfa2a")}),
    ("eulalia", "withered_grass", "macro", {
        "diff": ("withered_grass_diff_2k.jpg", "503d5c7262c46351e5b0acdcc90dd30b"),
        "nor": ("withered_grass_nor_dx_2k.jpg", "bafa7de23f1d210bf4a6546a6b84f44c"),
        "arm": ("withered_grass_arm_2k.jpg", "8d649cc74868ffaf11b34970ee2ff058"),
        "disp": ("withered_grass_disp_2k.jpg", "79a099429fb43c8557d223ba4fed887b")}),
    ("forest", "forest_leaves_02", "macro", {
        "diff": ("forest_leaves_02_diffuse_2k.jpg", "b7837ba1c51fb0e11af36d6b4e225c20"),
        "nor": ("forest_leaves_02_nor_dx_2k.jpg", "3e1bac9be12674ebbabb3319cba30f4a"),
        "arm": ("forest_leaves_02_arm_2k.jpg", "4b476f0e4b633b2aef621afda5209baf"),
        "disp": ("forest_leaves_02_disp_2k.jpg", "13830bbe7693f4cf7f0e3c0958d3f211")}),
    ("scoria", "red_laterite_soil_stones", "hero", {
        "diff": ("red_laterite_soil_stones_diff_2k.jpg", "4ad08edd225b77462fca6f4329e96cb1"),
        "nor": ("red_laterite_soil_stones_nor_dx_2k.jpg", "5f608f15b83cabb7856644769d95268d"),
        "arm": ("red_laterite_soil_stones_arm_2k.jpg", "7816376370def0b720fa6272b50d85a1"),
        "disp": ("red_laterite_soil_stones_disp_2k.jpg", "2a574cb1d355f3b1ef9b210ba559809c")}),
    ("sand", "dense_sand", "hero", {
        "diff": ("dense_sand_diff_2k.jpg", "5855029eadd3f5064b76abe41790fd68"),
        "nor": ("dense_sand_nor_dx_2k.jpg", "3c97fe70d61f00296ad7f7f562854226"),
        "arm": ("dense_sand_arm_2k.jpg", "9a4213326f1a026392d6e6c4913f033d"),
        "disp": ("dense_sand_disp_2k.jpg", "cfa55f95e9b2321e78f2d549ce7398e4")}),
    ("basalt", "seaside_rock", "macro", {
        "diff": ("seaside_rock_diff_2k.jpg", "f70bd6084c9b634daaea40b0cee34c20"),
        "nor": ("seaside_rock_nor_dx_2k.jpg", "88807a365f217ddc76c47b9fac6cbaef"),
        "arm": ("seaside_rock_arm_2k.jpg", "0ab1a7c17d00aa56c27c274168821032"),
        "disp": ("seaside_rock_disp_2k.jpg", "fa1a33f9adda55d3cb96754c5ae5bf1d")}),
    ("cliff", "quarry_wall", "macro", {  # 뚜렷한 균열·층리가 없어 4x4 반복과 중거리 모아레가 가장 약했던 후보
        "diff": ("quarry_wall_diff_2k.jpg", "2aab5b9ae6853f1689921138901ea3f5"),
        "nor": ("quarry_wall_nor_dx_2k.jpg", "d79f7c7c6b79e727aa3655db9dfa7a6b"),
        "arm": ("quarry_wall_arm_2k.jpg", "2b1065651c59d2ff22a145e76385d4c7"),
        "disp": ("quarry_wall_disp_2k.jpg", "703038b6c79e50d8eaf8de6bfe56e493")}),
    ("shore_gravel", "low_tide_rocks", "macro", {
        "diff": ("low_tide_rocks_diff_2k.jpg", "ce6c0bfcd799ce6ec884d90413c990d3"),
        "nor": ("low_tide_rocks_nor_dx_2k.jpg", "71b49a3b686e935bb463ccd669aa8af3"),
        "arm": ("low_tide_rocks_arm_2k.jpg", "e28267eda2317ee3be208351372f8df6"),
        "disp": ("low_tide_rocks_disp_2k.jpg", "e41145fa0bf079d8fc390e2057a8a650")}),
]
DL = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/2k/{id}/{f}"


# ======================================================================================
# 공통
# ======================================================================================
def lin(s):
    return np.where(s <= 0.04045, s / 12.92, ((s + 0.055) / 1.055) ** 2.4)


def load_lin(path):
    return lin(np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0)


def lab(rgb_lin):
    """선형 sRGB -> CIE Lab (D65). 색 차이(ΔE76) 보고용."""
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = np.asarray(rgb_lin, np.float64) @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def de76(a, b):
    return float(np.linalg.norm(lab(a) - lab(b)))


# ======================================================================================
# A1 하이트맵 (hero_patch_test/gen.py 와 같은 방식: 범위 ±0.5m 여유, 16비트 양자화 ≈ 2.6mm)
# ======================================================================================
def make_heightmap():
    xs, zs = np.linspace(X0, X1, NW), np.linspace(Z0, Z1, NH)
    Y = np.concatenate([jeju_height(*np.meshgrid(xs, zs[r:r + 256])) for r in range(0, NH, 256)])
    lo, hi = float(Y.min()) - 0.5, float(Y.max()) + 0.5
    q = np.round((Y - lo) / (hi - lo) * 65535).astype("<u2")
    q.tofile(OUT / "jeju_h05.r16")
    err = np.abs(lo + (hi - lo) * q.astype(np.float64) / 65535 - Y).max()
    return dict(height_offset=lo, height_scale=hi - lo, quant_err_max_m=float(err))


# ======================================================================================
# A2 스플랫: bake_region() 의 바이옴 마스크를 같은 순서로 "색 대신 가중치"로 쌓는다
#   0 잔디(기본·과수원)  1 억새(eul)  2 곶자왈(forest, 고지대 절반)  3 송이(trail)
#   4 모래(cov·sand_zone, 모래 해저)  5 현무암 해안(cov·기타)  6 절벽(cliff·rim·분화구·고지대 절반)
#   7 자갈·젖은 바닥(현무암 해안 젖음, 바위 해저, 호수 바닥)
# ======================================================================================
def splat_weights(X, Z, h, slope):
    ss, wf = T.ss, W.wfbm
    r0d = np.hypot(X - HALLA[0], Z - HALLA[1])
    n2, n3, nh = wf(X, Z, 60.0, 4, 2), wf(X, Z, 1.6, 3, 3), wf(X, Z, 0.7, 2, 7)
    w = np.zeros(X.shape + (8,), np.float32)
    w[..., 0] = 1.0

    def put(m, layer_w):  # alb = lerp(alb, c, m) 와 같은 덮어쓰기
        nonlocal w
        m = np.clip(m, 0, 1)[..., None]
        w = w * (1 - m)
        for k, v in layer_w.items():
            w[..., k] += (m[..., 0] * v)

    forest = np.clip(ss(240, 200, r0d) * ss(70, 95, r0d) * (0.55 + 0.6 * n2), 0, 1)
    forest = np.maximum(forest, np.exp(-(((X + 380) / 95) ** 2 + ((Z - 20) / 70) ** 2)) * 0.9)
    put(forest, {2: 1.0})
    put(ss(150, 90, np.hypot(X - SAEBYEOL[0], Z - SAEBYEOL[1])) * (0.7 + 0.5 * n2), {1: 1.0})
    put(ss(95, 60, r0d), {2: 0.5, 6: 0.5})
    put(ss(30, 22, r0d), {6: 1.0})
    r1d = np.hypot(X - SEONGSAN[0], Z - SEONGSAN[1])
    cliff = ss(0.50, 0.78, slope)
    rim = ss(18, 30, r1d) * ss(60, 44, r1d)
    put(np.maximum(cliff, rim * ss(0.25, 0.55, slope + 0.35 * nh)), {6: 1.0})
    coast = ss(1.9, 1.0, h) * ss(-1.2, -0.2, h)
    sz = np.clip(W.beach_weight(X, Z) * 1.6 - 0.25, 0, 1)
    cov = np.maximum(coast, sz * ss(2.9, 2.2, h) * ss(-0.8, 0.0, h))
    w = w * (1 - cov[..., None]); w[..., 4] += cov * sz; w[..., 5] += cov * (1 - sz)
    put(ss(0.75, 0.15, h) * ss(-0.6, -0.1, h) * (1 - sz), {7: 1.0})
    trail = ss(1.08, 0.82, W.trail_dist(X, Z) + (n3 - 0.5) * 0.35) * ss(0.2, 0.6, h) * (1 - 0.35 * sz)
    put(trail, {3: 1.0})
    lake = (r0d < 30) & (h < LAKE_LEVEL)
    sea_m = np.where(lake, ss(LAKE_LEVEL - 0.1, LAKE_LEVEL - 0.6, h), ss(-0.15, -0.6, h))
    sea_sand = np.where(lake, 0.0, sz)
    w = w * (1 - sea_m[..., None]); w[..., 4] += sea_m * sea_sand; w[..., 7] += sea_m * (1 - sea_sand)
    return w


def weights_on_grid(x0, x1, z0, z1, nx, nz):
    """셀 중심 격자 (nz, nx) 의 레이어 가중치와 높이. 백록담 호수 바닥은 높이를 -1 로 돌려 '물 아래'로 취급."""
    tx, tz = (x1 - x0) / nx, (z1 - z0) / nz
    xs = x0 + (np.arange(nx) + 0.5) * tx
    wout = np.zeros((nz, nx, 8), np.float32)
    hout = np.zeros((nz, nx), np.float32)
    for r0 in range(0, nz, 256):
        rows = np.arange(r0 - 1, min(r0 + 256, nz) + 1)
        X, Z = np.meshgrid(xs, z0 + (rows + 0.5) * tz)
        h = jeju_height(X, Z)
        hz, hx = np.gradient(h, tz, tx)  # bake_region 과 같은 경사 정의
        sl = slice(1, -1)
        wout[r0:r0 + len(rows) - 2] = splat_weights(X[sl], Z[sl], h[sl], np.hypot(hx, hz)[sl])
        lake = (np.hypot(X[sl] - HALLA[0], Z[sl] - HALLA[1]) < 30) & (h[sl] < LAKE_LEVEL)
        hout[r0:r0 + len(rows) - 2] = np.where(lake, -1.0, h[sl])
    return wout, hout


def make_splats():
    w, h = weights_on_grid(X0, X1, Z0, Z1, NW - 1, NH - 1)
    q = np.round(w / np.maximum(w.sum(-1, keepdims=True), 1e-6) * 255).astype(np.int16)
    q[np.arange(q.shape[0])[:, None], np.arange(q.shape[1]), q.argmax(-1)] += 255 - q.sum(-1)  # 합 255 보정
    q = q.astype(np.uint8)
    Image.fromarray(q[..., :4], "RGBA").save(OUT / "splat0.png", optimize=False, compress_level=9)
    Image.fromarray(q[..., 4:], "RGBA").save(OUT / "splat1.png", optimize=False, compress_level=9)
    return q, h


# ======================================================================================
# A4 매크로: bake_region() 을 그대로 쓰되 2m 미만 스케일 노이즈(n3 1.6m, nh 0.7m)를 상수(0.5)로 바꾼다.
#   근경 질감은 레이어가 맡고 매크로는 원경 색만 맡는다. 출력 이름만 다르고 수식은 공유.
# ======================================================================================
def make_macro():
    tmp = SRC / "macro_bake"
    tmp.mkdir(parents=True, exist_ok=True)
    orig_wfbm, orig_tex = W.wfbm, W.TEX

    def low_only(x, z, scale, octaves, seed=0):
        return orig_wfbm(x, z, scale, octaves, seed) if scale >= 2.0 else np.full(np.shape(x), 0.5)

    W.wfbm, W.TEX = low_only, tmp
    try:
        W.bake_region("macro", X0, X1, Z0, Z1, W.TERRAIN_TEX, W.TERRAIN_TEX)
    finally:
        W.wfbm, W.TEX = orig_wfbm, orig_tex
    img = Image.open(tmp / "macro_albedo.png").convert("RGB")
    img.save(OUT / "macro_albedo.png", optimize=False, compress_level=9)


# ======================================================================================
# A3 레이어 8종: CC0 원본 -> 엔진 채널 규약
#   albedo(sRGB JPG)  normal(DirectX Y = +v = 월드 +Z, JPG)  orm = Poly Haven ARM 그대로(AO,Rough,Metal)
#   height(8비트 PNG, 엔진이 albedo 알파로 복사)
#   반복 완화: 타일 크기 1/16(가우스 σ) 이상 스케일의 밝기 얼룩을 85% 눌러 4x4 반복에서 큰 무늬가 덜 읽히게 한다.
#   색 맞춤: 엔진 출력 albedo*(0.5+0.5*AO) 의 평균을 기준 색(히어로 또는 매크로의 해당 레이어 영역)에 맞춘다.
# ======================================================================================
def fetch(layer_id, files):
    d = SRC / layer_id
    d.mkdir(parents=True, exist_ok=True)
    for f, md5 in files.values():
        p = d / f
        if not (p.exists() and hashlib.md5(p.read_bytes()).hexdigest() == md5):
            req = urllib.request.Request(DL.format(id=layer_id, f=f), headers={"User-Agent": "YunRealTerrainAssetTool/1.0"})
            p.write_bytes(urllib.request.urlopen(req, timeout=120).read())
        if hashlib.md5(p.read_bytes()).hexdigest() != md5:
            raise SystemExit(f"md5 불일치: {p} (원본이 바뀌었으면 LAYERS 표를 갱신)")
    return d


FLATTEN = 0.85


def flatten(alb):
    lum = alb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    lo = gaussian_filter(lum, LAYER_RES / 16, mode="wrap")
    return alb * ((lum.mean() / np.maximum(lo, 1e-4)) ** FLATTEN)[..., None]


def layer_targets():
    """레이어별 기준 색(선형): 매크로 전체와 히어로 패치에서 해당 레이어 가중치가 높고 물·파도 포말 띠 위(h>0.17,
    bake_region 의 foam 상한) 화소의 평균. 가중치 0.9 로 화소가 모자라면 0.5 로 낮춘다."""
    mac = load_lin(OUT / "macro_albedo.png")
    wm, hm = weights_on_grid(X0, X1, Z0, Z1, mac.shape[1], mac.shape[0])
    hero = load_lin(W.TEX / "hero_beach_albedo.png")
    wh, hh = weights_on_grid(*W.HERO_BOUNDS, hero.shape[1], hero.shape[0])
    out = {}
    for k in range(8):
        mm, mh = (wm[..., k] >= 0.9) & (hm > 0.17), (wh[..., k] >= 0.9) & (hh > 0.17)
        if mm.sum() <= 100:
            mm = (wm[..., k] >= 0.5) & (hm > 0.17)
        out[k] = dict(macro=mac[mm].mean(0).tolist() if mm.sum() > 100 else None, macro_px=int(mm.sum()),
                      hero=hero[mh].mean(0).tolist() if mh.sum() > 1000 else None, hero_px=int(mh.sum()))
    return out


def save_jpg(path, arr8):
    Image.fromarray(arr8).save(path, quality=90, subsampling=0, optimize=False)


def make_layers(targets):
    (OUT / "layers").mkdir(parents=True, exist_ok=True)
    stats = []
    for k, (name, pid, ref, files) in enumerate(LAYERS):
        d = fetch(pid, files)
        alb = load_lin(d / files["diff"][0])
        arm = np.asarray(Image.open(d / files["arm"][0]).convert("RGB"))
        nor = np.asarray(Image.open(d / files["nor"][0]).convert("RGB"))
        disp = np.asarray(Image.open(d / files["disp"][0]).convert("L"), np.float32)
        assert alb.shape[:2] == arm.shape[:2] == nor.shape[:2] == disp.shape == (LAYER_RES, LAYER_RES), pid
        ao = arm[..., 0].astype(np.float32) / 255.0
        if k == 0:  # 거칠기 패턴은 두고 평균만 L0_ROUGHNESS 로 옮긴다 (AO·금속도 그대로)
            g = arm[..., 1].astype(np.float64)
            arm = arm.copy()
            arm[..., 1] = np.clip(np.round(g - g.mean() + L0_ROUGHNESS * 255), 0, 255).astype(np.uint8)
        alb = flatten(alb)
        eff = (alb * (0.5 + 0.5 * ao)[..., None]).reshape(-1, 3).mean(0)
        tgt = np.array(targets[k][ref] or targets[k]["macro"], np.float32)
        alb = np.clip(alb * (tgt / eff), 0, 1)
        prefix = OUT / "layers" / f"L{k}_{name}"
        save_jpg(f"{prefix}_albedo.jpg", T._to8(T.linear_to_srgb(alb)))
        save_jpg(f"{prefix}_normal.jpg", nor)
        save_jpg(f"{prefix}_orm.jpg", arm)
        lo, hi = np.percentile(disp, [1, 99])
        Image.fromarray(T._to8(np.clip((disp - lo) / max(hi - lo, 1e-3), 0, 1)), "L").save(
            f"{prefix}_height.png", optimize=False, compress_level=9)
        # 실제 저장된(양자화된) 결과로 평균 색 다시 측정
        a2 = load_lin(f"{prefix}_albedo.jpg")
        got = (a2 * (0.5 + 0.5 * ao)[..., None]).reshape(-1, 3).mean(0)
        rough = float(np.asarray(Image.open(f"{prefix}_orm.jpg").convert("RGB"))[..., 1].mean() / 255)
        stats.append(dict(slot=k, name=name, source=pid, color_ref=ref, layer_mean_lin=got.tolist(), roughness_mean=rough,
                          de_vs_ref=de76(got, tgt),
                          de_vs_hero=de76(got, targets[k]["hero"]) if targets[k]["hero"] else None,
                          de_vs_macro=de76(got, targets[k]["macro"]) if targets[k]["macro"] else None))
    return stats


def write_terrain_json(hm):
    rel = "../assets/terrain/"
    comp = dict(heightmap=rel + "jeju_h05.r16", heightmap_width=NW, heightmap_height=NH, sample_spacing_m=SP,
                height_scale=round(hm["height_scale"], 6), height_offset=round(hm["height_offset"], 6),
                splatmaps=[rel + "splat0.png", rel + "splat1.png"],
                layers=[dict(albedo=f"{rel}layers/L{k}_{n}_albedo.jpg", normal=f"{rel}layers/L{k}_{n}_normal.jpg",
                             orm=f"{rel}layers/L{k}_{n}_orm.jpg", height=f"{rel}layers/L{k}_{n}_height.png",
                             tiling_m=TILING_M) for k, (n, *_r) in enumerate(LAYERS)],
                cliff_layer=CLIFF_LAYER, macro_albedo=rel + "macro_albedo.png", macro_tint_strength=MACRO_TINT,
                macro_normal=MACRO_NORMAL, steep_detail_tiling_m=STEEP_DETAIL_TILING_M,
                compress_layers=COMPRESS_LAYERS)
    doc = {"_note": "씬 Terrain 컴포넌트 값. Transform 은 position [X0, 0, Z0], 회전 없음, 스케일 1.",
           "transform_position": [X0, 0.0, Z0], "Terrain": comp}
    (OUT / "terrain.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ======================================================================================
# 확인 시트 (out/terrain_assets/)
# ======================================================================================
def make_sheets(splat_q, stats, targets):
    from PIL import ImageDraw, ImageFont
    SHEETS.mkdir(parents=True, exist_ok=True)
    try:
        font = ImageFont.truetype("malgun.ttf", 12)  # 한글 라벨 (Windows). 없으면 기본 글꼴
    except OSError:
        font = ImageFont.load_default()
    s = 256
    # 1) 레이어 미리보기: 원본 알베도 | 변환 알베도 | 노말 | ORM | 높이
    im = Image.new("RGB", (5 * s, 8 * (s + 14)), "white"); dr = ImageDraw.Draw(im)
    for k, (name, pid, _ref, files) in enumerate(LAYERS):
        p = OUT / "layers" / f"L{k}_{name}"
        tiles = [Image.open(SRC / pid / files["diff"][0]), Image.open(f"{p}_albedo.jpg"), Image.open(f"{p}_normal.jpg"),
                 Image.open(f"{p}_orm.jpg"), Image.open(f"{p}_height.png")]
        y = k * (s + 14)
        dr.text((2, y + 1), f"L{k} {name} ({pid})  원본 | 변환 알베도 | 노말 | ORM | 높이", fill="black", font=font)
        for i, t in enumerate(tiles):
            im.paste(t.convert("RGB").resize((s, s), Image.LANCZOS), (i * s, y + 14))
    im.save(SHEETS / "layers_preview.png")
    # 2) 반복 확인: 4x4 타일(= 8m x 8m) 원본 vs 변환, 엔진처럼 AO 절반 접음
    s2 = 384
    im = Image.new("RGB", (4 * s2, 4 * (s2 + 14)), "white"); dr = ImageDraw.Draw(im)
    for k, (name, pid, _ref, files) in enumerate(LAYERS):
        ao = np.asarray(Image.open(SRC / pid / files["arm"][0]).convert("RGB"), np.float32)[..., 0] / 255
        for j, src in enumerate([SRC / pid / files["diff"][0], OUT / "layers" / f"L{k}_{name}_albedo.jpg"]):
            a = load_lin(src) * (0.5 + 0.5 * ao)[..., None]
            t = Image.fromarray(T._to8(T.linear_to_srgb(np.tile(a, (4, 4, 1))))).resize((s2, s2), Image.LANCZOS)
            x, y = ((k % 2) * 2 + j) * s2, (k // 2) * (s2 + 14)
            im.paste(t, (x, y + 14)); dr.text((x + 2, y + 1), f"L{k} {name} {'원본' if j == 0 else '변환'} 4x4", fill="black", font=font)
    im.save(SHEETS / "tiling_check.png")
    # 3) 스플랫 지배 레이어 지도 + 매크로
    pal = np.array([[90, 150, 60], [200, 180, 90], [30, 80, 40], [170, 60, 40], [235, 220, 170], [40, 40, 45],
                    [150, 120, 100], [90, 110, 130]], np.uint8)
    dom = Image.fromarray(pal[splat_q.argmax(-1)]).resize((1700, 1040), Image.NEAREST)
    mac = Image.open(OUT / "macro_albedo.png").resize((1700, 1040), Image.LANCZOS)
    im = Image.new("RGB", (1700, 2080 + 30), "white"); im.paste(dom, (0, 30)); im.paste(mac, (0, 1070))
    dr = ImageDraw.Draw(im)
    for k, (name, *_r) in enumerate(LAYERS):
        dr.rectangle([k * 200 + 4, 6, k * 200 + 20, 22], fill=tuple(int(c) for c in pal[k]), outline="black")
        dr.text((k * 200 + 24, 8), f"L{k} {name}", fill="black", font=font)
    im.save(SHEETS / "splat_macro.png")
    (SHEETS / "color_match.json").write_text(json.dumps(dict(targets=targets, layers=stats), ensure_ascii=False, indent=1),
                                             encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheets", action="store_true", help="out/terrain_assets/ 에 확인 시트·색 비교 수치")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    SRC.mkdir(parents=True, exist_ok=True)
    hm = make_heightmap(); print("heightmap", hm, flush=True)
    q, _ = make_splats(); print("splats", flush=True)
    make_macro(); print("macro", flush=True)
    targets = layer_targets(); print("targets", flush=True)
    stats = make_layers(targets)
    for st in stats:
        print(f"L{st['slot']} {st['name']}: ΔE ref={st['de_vs_ref']:.2f} hero={st['de_vs_hero']} macro={st['de_vs_macro']} "
              f"rough={st['roughness_mean']:.3f}")
    write_terrain_json(hm)
    if a.sheets:
        make_sheets(q, stats, targets); print("sheets ->", SHEETS)


if __name__ == "__main__":
    main()
