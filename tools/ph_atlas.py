"""2차 실사 교체: Poly Haven(CC0) 사진 지도로 잎·풀 아틀라스를 굽는다 (tools/polyhaven_fetch.py 가 부른다).

원본은 assets/ph/<id>/textures/ (git 제외). 결과는 assets/textures/ph_*.{png,jpg} (커밋, 1k).
- ph_grass   : grass_medium_01 아틀라스 그대로(알베도+알파) — 잔디 스캔 메시(assets/ph_opt/grass_medium_01.gltf) UV 와 같다
- ph_eulalia : 왼쪽 절반 = grass_medium_02 잎 3장(초록·마른·중간), 오른쪽 절반 = grass_medium_01 이삭 2개(은빛으로 보정)
               (jeju_props.eulalia_clump 의 u 구간과 같은 배치)
- ph_palm    : 왼쪽 절반 = grass_medium_02 초록 잎(야자 작은잎), 오른쪽 절반 = 마른 잎(잎자루·중심축)
- ph_citrus_leaf : island_tree_02 잎을 귤잎처럼 짙고 윤기 있게
- ph_tangerine_peel : food_lime_01 껍질 스캔의 색상을 귤색으로 옮김
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "assets" / "ph"
TEX = ROOT / "assets" / "textures"

# 2k 원본 좌표 (x0, y0, x1, y1)
G02_BLADES = [(1850, 240, 1970, 2020), (1630, 530, 1740, 1264), (736, 476, 836, 1484)]  # 초록 긴 잎, 마른 잎, 중간 잎
G01_PLUMES = [(1918, 455, 2030, 905), (1705, 15, 1800, 300)]                         # 깃털 이삭 2개 (다른 조각이 섞이지 않는 영역)
EULALIA_U = {"blades": [(0.0, 0.16), (0.17, 0.32), (0.33, 0.48)], "plumes": [(0.52, 0.75), (0.77, 0.99)]}
PALM_U = {"leaflet": (0.02, 0.48), "rachis": (0.55, 0.95)}


def _img(pid, name, mode="RGB"):
    return Image.open(RAW / pid / "textures" / name).convert(mode)


def _maps(pid):
    """2k 알베도(RGB float)·알파(L float)·노멀(RGB)·ARM(RGB float)."""
    alb = np.asarray(_img(pid, f"{pid}_diff_2k.jpg"), np.float32) / 255.0
    alpha = np.asarray(_img(pid, f"{pid}_alpha_2k.png", "L"), np.float32) / 255.0
    nor = _img(pid, f"{pid}_nor_gl_2k.jpg")
    arm = np.asarray(_img(pid, f"{pid}_arm_2k.jpg"), np.float32) / 255.0
    return alb, alpha, nor, arm


def _grade(rgb, gain=1.0, sat=1.0, tint=(1.0, 1.0, 1.0)):
    lum = rgb.mean(-1, keepdims=True)
    return np.clip((lum + (rgb - lum) * sat) * gain * np.asarray(tint, np.float32), 0, 1)


def _u8(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def _save_set(name, rgba, nor, mr, size):
    """RGBA 알베도는 png(알파), 노멀·MR 은 jpg."""
    TEX.mkdir(parents=True, exist_ok=True)
    Image.fromarray(_u8(rgba), "RGBA").resize(size, Image.LANCZOS).save(TEX / f"ph_{name}_albedo.png", optimize=True)
    Image.fromarray(_u8(nor) if nor.dtype != np.uint8 else nor).resize(size, Image.LANCZOS).save(TEX / f"ph_{name}_normal.jpg", quality=90)
    Image.fromarray(_u8(mr)).resize(size, Image.LANCZOS).save(TEX / f"ph_{name}_mr.jpg", quality=90)


def _bleed(rgb, alpha, iters=12):
    """알파 0 영역에 이웃 색을 번지게(밉맵에서 검은 테두리 방지)."""
    rgb = rgb.copy()
    known = alpha > 0.5
    for _ in range(iters):
        acc = np.zeros_like(rgb)
        cnt = np.zeros(alpha.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            k = np.roll(known, (dy, dx), (0, 1))
            acc += np.roll(rgb, (dy, dx), (0, 1)) * k[..., None]
            cnt += k
        fill = (~known) & (cnt > 0)
        rgb[fill] = acc[fill] / cnt[fill][:, None]
        known = known | fill
    return rgb


def _mr(arm, rough_scale=1.0):
    mr = arm.copy()
    mr[..., 0] = 1.0
    mr[..., 1] = np.clip(mr[..., 1] * rough_scale, 0.05, 1.0)
    return mr


def bake_grass():
    alb, alpha, nor, arm = _maps("grass_medium_01")
    rgb = _bleed(_grade(alb, gain=1.3, sat=0.85, tint=(1.08, 1.02, 0.85)), alpha)  # 겨울 제주 풀빛(지형과 맞춤)
    _save_set("grass", np.dstack([rgb, alpha]), np.asarray(nor), _mr(arm), (1024, 1024))


def _crop(a, box):
    x0, y0, x1, y1 = box
    return a[y0:y1, x0:x1]


def _paste(dst, src, u0, u1, H):
    """src(H',W',C) 를 dst 의 열 구간 [u0, u1) 에 세로 전체로 늘여 붙인다."""
    W = dst.shape[1]
    c0, c1 = int(round(u0 * W)), int(round(u1 * W))
    im = Image.fromarray(_u8(src) if src.dtype != np.uint8 else src)
    dst[:, c0:c1] = np.asarray(im.resize((c1 - c0, H), Image.LANCZOS), np.float32) / 255.0


def bake_eulalia(size=1024):
    a2, al2, n2, r2 = _maps("grass_medium_02")
    a1, al1, n1, r1 = _maps("grass_medium_01")
    rgba = np.zeros((size, size, 4), np.float32)
    nor = np.zeros((size, size, 3), np.float32) + [0.5, 0.5, 1.0]
    mr = np.zeros((size, size, 3), np.float32) + [1.0, 0.85, 0.0]
    n2f, n1f = np.asarray(n2, np.float32) / 255.0, np.asarray(n1, np.float32) / 255.0
    for box, (u0, u1), tone in zip(G02_BLADES, EULALIA_U["blades"], ((0.95, 0.85), (1.05, 0.8), (0.95, 0.8))):
        c = _grade(_crop(a2, box), gain=tone[0], sat=tone[1], tint=(1.04, 1.0, 0.88))
        _paste(rgba, np.dstack([c, _crop(al2, box)]), u0, u1, size)
        _paste(nor, _crop(n2f, box), u0, u1, size)
    for box, (u0, u1) in zip(G01_PLUMES, EULALIA_U["plumes"]):
        # 억새 이삭: 은백색·연한 갈색 (원본 풀 이삭을 밝히고 채도를 뺀다)
        raw = _crop(a1, box)
        lum = raw.mean(-1)
        keep = np.clip((lum - 0.12) / 0.15, 0, 1)            # 어두운 다른 조각(줄기 띠 그림자)은 지운다
        c = _grade(raw, gain=1.45, sat=0.3, tint=(1.08, 1.0, 0.86))
        _paste(rgba, np.dstack([c, np.clip(_crop(al1, box) * 1.25 * keep, 0, 1)]), u0, u1, size)
    rgba[..., :3] = _bleed(rgba[..., :3], rgba[..., 3])
    _save_set("eulalia", rgba, nor, mr, (size, size))


def bake_palm(size=(512, 1024)):
    a2, al2, n2, _ = _maps("grass_medium_02")
    W, H = size
    rgba = np.zeros((H, W, 4), np.float32)
    nor = np.zeros((H, W, 3), np.float32) + [0.5, 0.5, 1.0]
    mr = np.zeros((H, W, 3), np.float32) + [1.0, 0.85, 0.0]  # 거칠기 0.85 (0.6 이면 하늘을 비춰 푸르게 보임)
    n2f = np.asarray(n2, np.float32) / 255.0
    leaf = G02_BLADES[2]
    _paste(rgba, np.dstack([_grade(_crop(a2, leaf), gain=0.78, sat=1.25, tint=(0.92, 1.0, 0.78)), _crop(al2, leaf)]), *PALM_U["leaflet"], H)
    _paste(nor, _crop(n2f, leaf), *PALM_U["leaflet"], H)
    stem = G02_BLADES[1]
    _paste(rgba, np.dstack([_grade(_crop(a2, stem), gain=0.62, sat=1.3, tint=(1.0, 0.85, 0.62)), _crop(al2, stem)]), *PALM_U["rachis"], H)  # 마른 잎·잎자루 갈색
    rgba[..., :3] = _bleed(rgba[..., :3], rgba[..., 3], iters=40)
    c0, c1 = int(PALM_U["rachis"][0] * W), int(PALM_U["rachis"][1] * W)
    reg = rgba[:, c0:c1]
    solid = reg[..., 3] > 0.5
    reg[~solid, :3] = reg[solid, :3].mean(0)                  # 잎자루 띠는 불투명: 빈 곳은 마른 잎 평균색
    reg[..., 3] = 1.0
    _save_set("palm", rgba, nor, mr, size)


def bake_citrus_leaf():
    """island_tree_02 잎 8장 아틀라스(알파 포함 png). 귤잎처럼 짙고 윤기 있게. 잎 영역은 jeju_props.CITRUS_LEAVES."""
    pid = "island_tree_02"
    alb = np.asarray(_img(pid, f"{pid}_leaves_diff_1k.jpg"), np.float32) / 255.0
    arm = np.asarray(_img(pid, f"{pid}_leaves_arm_1k.jpg"), np.float32) / 255.0
    alpha = np.asarray(_img(pid, f"{pid}_leaves_alpha_1k.png", "L"), np.float32) / 255.0
    rgb = _grade(alb * (0.6 + 0.4 * arm[..., :1]), gain=0.95, sat=1.1, tint=(0.95, 1.0, 0.72))  # 귤잎(햇빛 받은 노란 기 도는 초록)
    rgb = _bleed(rgb, alpha, iters=48)
    Image.fromarray(_u8(np.dstack([rgb, alpha])), "RGBA").save(TEX / "ph_citrus_leaf_albedo.png", optimize=True)
    # 알파 밖 노멀은 평평하게, 잎 안도 절반만(먼 거리 밉맵에서 엉뚱한 노멀이 하늘을 반사해 하얗게 뜨던 문제)
    nor = np.asarray(_img(pid, f"{pid}_leaves_nor_gl_1k.jpg"), np.float32) / 255.0
    flat = np.array([0.5, 0.5, 1.0], np.float32)
    k = (np.clip(alpha, 0, 1) * 0.5)[..., None]
    Image.fromarray(_u8(flat + (nor - flat) * k)).save(TEX / "ph_citrus_leaf_normal.jpg", quality=90)
    mr = _mr(arm, 1.0)
    mr[..., 1] = np.where(alpha > 0.5, np.clip(0.35 + mr[..., 1] * 0.6, 0.6, 0.95), 0.9)  # 윤기는 약하게(거칠기 0.6~0.95)
    Image.fromarray(_u8(mr)).save(TEX / "ph_citrus_leaf_mr.jpg", quality=90)


def bake_tangerine_peel():
    pid = "food_lime_01"
    alb = Image.open(RAW / pid / "textures" / f"{pid}_diff_2k.jpg").convert("HSV")
    h, s, v = [np.asarray(c, np.float32) for c in alb.split()]
    # 라임(노랑~초록, H 약 40~70/255) -> 귤(주황, H 약 17/255). 원래 색상 편차의 1/3 만 남긴다
    h2 = 17.0 + (h - h.mean()) * 0.3
    s2 = np.clip(s * 1.15 + 40, 0, 255)
    v2 = np.clip(v * 1.05 + 10, 0, 255)
    rgb = Image.merge("HSV", [Image.fromarray(np.clip(c, 0, 255).astype(np.uint8)) for c in (h2, s2, v2)]).convert("RGB")
    rgb.resize((1024, 1024), Image.LANCZOS).save(TEX / "ph_tangerine_peel_albedo.jpg", quality=90)
    Image.open(RAW / pid / "textures" / f"{pid}_nor_gl_2k.jpg").convert("RGB").resize((1024, 1024), Image.LANCZOS).save(
        TEX / "ph_tangerine_peel_normal.jpg", quality=90)
    r = np.asarray(Image.open(RAW / pid / "textures" / f"{pid}_rough_2k.jpg").convert("L").resize((1024, 1024)), np.float32) / 255.0
    mr = np.stack([np.ones_like(r), np.clip(r * 0.9, 0.2, 1.0), np.zeros_like(r)], -1)
    Image.fromarray(_u8(mr)).save(TEX / "ph_tangerine_peel_mr.jpg", quality=90)


def bake_all():
    bake_grass()
    bake_eulalia()
    bake_palm()
    bake_citrus_leaf()
    bake_tangerine_peel()


if __name__ == "__main__":
    bake_all()
    print("ph_atlas done")
