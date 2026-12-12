"""PBR 5종 텍스처 베이크 (numpy + Pillow, 결정론적).

채널 규약 (YunReal shaders/pbr/gbuffer.slang):
  albedo sRGB / normal 선형, ts = normalize(-df/du, -df/dv, 1) (v 는 이미지 행 방향 = DirectX 식)
  metallic_roughness 선형 (G=roughness, B=metallic) / emissive sRGB / occlusion 선형 R

원본: 현무암 결·노멀·ARM 은 저장소의 `assets/terrain/layers/L5_basalt_*` (Poly Haven "Seaside Rock",
Dimitrios Savva, CC0 — assets/terrain/THIRD_PARTY.md). 나머지는 전부 이 파일의 수식이다.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
import jeju_textures as T  # noqa: E402
from swap import SLOT_EXT  # noqa: E402
from geometry import PROFILE_LENGTH, face_relief, noise3, profile_at, sculpt, ss, worley3  # noqa: E402

SOURCE_LAYERS = HERE.parents[1] / "assets" / "terrain" / "layers"


def box_blur(a, radius):
    """주기 경계 상자 블러 (3회 반복 = 가우시안 근사)."""
    r = max(1, int(radius))
    for _ in range(3):
        for axis in (0, 1):
            pad = np.take(a, range(-r - 1, a.shape[axis] + r), axis=axis, mode="wrap")
            c = np.cumsum(pad, axis=axis, dtype=np.float64)
            hi = np.take(c, range(2 * r + 1, a.shape[axis] + 2 * r + 1), axis=axis)
            lo = np.take(c, range(0, a.shape[axis]), axis=axis)
            a = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return a


def normal_from_height(h, du, dv):
    """h(m), 텍셀 크기 du(m, 행별 배열 가능)·dv(m)."""
    dhdu = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / (2 * np.maximum(du, 1e-5))
    dhdv = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / (2 * dv)
    n = np.stack([-dhdu, -dhdv, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def cavity_ao(h, texels_per_m, scales=((0.008, 0.004, 0.45), (0.03, 0.014, 0.40))):
    """주변보다 낮은 곳을 어둡게: (블러 반경 m, 완전 차폐 깊이 m, 세기)."""
    ao = np.ones_like(h)
    for radius, depth, strength in scales:
        ao *= 1.0 - strength * np.clip((box_blur(h, radius * texels_per_m) - h) / depth, 0, 1)
    return np.clip(ao, 0.15, 1.0)


def write_set(out: Path, name: str, albedo_lin, normal, rough, ao, emissive_lin=None, metal=None):
    out.mkdir(parents=True, exist_ok=True)
    h, w = rough.shape
    metal = np.zeros((h, w), np.float32) if metal is None else metal
    maps = {
        "albedo": T.linear_to_srgb(np.clip(albedo_lin, 0, 1)),
        "normal": normal * 0.5 + 0.5,
        "metallic_roughness": np.dstack([np.zeros((h, w)), np.clip(rough, 0.04, 1), metal]),
        "occlusion": np.repeat(np.clip(ao, 0, 1)[..., None], 3, 2),
    }
    # 발광이 없는 재질은 emissive 를 굽지 않는다(재질에서도 슬롯 생략): 검정 맵은 VRAM 낭비다.
    if emissive_lin is not None:
        maps["emissive"] = T.linear_to_srgb(np.clip(emissive_lin, 0, 1))
    (out / f"{name}_emissive.{SLOT_EXT['emissive']}").unlink(missing_ok=True)
    files = {}
    for slot, data in maps.items():
        path = out / f"{name}_{slot}.{SLOT_EXT[slot]}"
        options = {"compress_level": 6} if SLOT_EXT[slot] == "png" else {"quality": 92, "subsampling": 0}
        Image.fromarray(T._to8(data), "RGB").save(path, **options)
        files[slot] = path
    return files


def _basalt_source(res):
    def load(kind):
        img = Image.open(SOURCE_LAYERS / f"L5_basalt_{kind}.jpg").convert("RGB").resize((res, res), Image.LANCZOS)
        return np.asarray(img, np.float32) / 255.0

    alb, nor, arm = load("albedo"), load("normal"), load("orm")
    lum = (alb ** 2.2) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    return lum / lum.mean(), nor * 2 - 1, arm


def _triplanar(img, p, n, metres):
    """객체 공간 삼면 투영 샘플 (UV 이음새 없음)."""
    res = img.shape[0]
    w = np.abs(n) ** 4
    w /= w.sum(-1, keepdims=True)
    out = 0.0
    for axis, (a, b) in enumerate(((2, 1), (0, 2), (0, 1))):
        i = np.mod((p[..., a] / metres * res).astype(np.int64), res)
        j = np.mod((-p[..., b] / metres * res).astype(np.int64), res)
        out = out + img[j, i] * w[..., axis]
    return out


# --------------------------------------------------------------------------------------
# 돌하르방: 메시와 같은 sculpt() 를 UV 격자에서 평가해 굽는다
# --------------------------------------------------------------------------------------
def bake_hareubang(out: Path, res=2048):
    u = (np.arange(res) + 0.5) / res
    v = (np.arange(res) + 0.5) / res
    theta = u * 2 * math.pi - math.pi
    s = (1.0 - v) * PROFILE_LENGTH
    P = np.zeros((res, res, 3), np.float32)
    N = np.zeros((res, res, 3), np.float32)
    relief = np.zeros((res, res), np.float32)
    fine = np.zeros((res, res), np.float32)
    pores = np.zeros((res, res), np.float32)
    for r0 in range(0, res, 128):                      # 메모리 절약용 행 묶음
        sl = slice(r0, r0 + 128)
        TH, S = np.meshgrid(theta, s[sl])
        base, n0, d = sculpt(TH, S)
        p = (base + n0 * d[..., None]).astype(np.float32)
        P[sl], N[sl], relief[sl] = p, n0, d
        # 현무암 기공: 큰 기공(1.8cm 격자)과 잔 기공(0.7cm 격자)
        f1, rid = worley3(p, 0.019, 31)
        big = ss(0.42, 0.18, f1) * (rid > 0.62)
        f2, rid2 = worley3(p, 0.0075, 32)
        small = ss(0.45, 0.2, f2) * (rid2 > 0.55)
        pores[sl] = np.maximum(big, small * 0.7)
        fine[sl] = (-0.0035 * big - 0.0014 * small + 0.0022 * (noise3(p, 0.012, 33) - 0.5)
                    + 0.0009 * (noise3(p, 0.0045, 34) - 0.5)).astype(np.float32)

    radius = np.maximum(profile_at(s)[0], 0.03)[:, None]
    du = 2 * math.pi * radius / res
    dv = PROFILE_LENGTH / res
    normal = normal_from_height(fine, du, dv)
    tpm = res / PROFILE_LENGTH
    y = P[..., 1]
    ao = cavity_ao(relief + fine, tpm, ((0.006, 0.004, 0.40), (0.028, 0.018, 0.50), (0.08, 0.06, 0.30)))
    ao *= 1.0 - 0.45 * np.exp(-((y - 1.725) / 0.030) ** 2)          # 챙 밑
    ao *= 1.0 - 0.30 * np.exp(-((y - 1.19) / 0.040) ** 2)           # 턱 밑
    ao *= 0.55 + 0.45 * ss(0.0, 0.14, y)                            # 지면 접촉

    lum, _, _ = _basalt_source(1024)
    grain = np.zeros((res, res), np.float32)
    blotch = np.zeros((res, res), np.float32)
    lichen = np.zeros((res, res), np.float32)
    moss = np.zeros((res, res), np.float32)
    for r0 in range(0, res, 128):
        sl = slice(r0, r0 + 128)
        p, n = P[sl], N[sl]
        grain[sl] = _triplanar(lum, p, n, 0.9)
        blotch[sl] = noise3(p, 0.21, 35) * 0.65 + noise3(p, 0.07, 36) * 0.35
        patch = noise3(p, 0.13, 37) * 0.6 + noise3(p, 0.035, 38) * 0.3 + noise3(p, 0.01, 39) * 0.1
        lichen[sl] = ss(0.66, 0.76, patch)
        moss[sl] = ss(0.46, 0.66, noise3(p, 0.09, 40) * 0.6 + noise3(p, 0.02, 41) * 0.4) * ss(0.48, 0.05, p[..., 1])

    # 그늘면이 죽지 않게: 알베도 하한을 두고, 차폐는 주로 occlusion 맵에만 싣는다(알베도에 이중으로 굽지 않는다).
    # 하늘빛 그늘이 파랗게 뜨므로 바탕색은 약간 따뜻한 회갈색이다.
    albedo = T.lerp(np.array([0.100, 0.097, 0.092]), np.array([0.200, 0.193, 0.180]), blotch)
    albedo = albedo * np.clip(grain, 0.6, 1.55)[..., None] ** 0.7
    albedo = albedo * (1.0 - 0.40 * pores)[..., None]
    worn = np.clip((relief + fine - box_blur(relief + fine, 0.02 * tpm)) / 0.012, 0, 1)   # 손때·마모된 모서리
    albedo = albedo * (1.0 + 0.22 * worn)[..., None]
    albedo = albedo * (0.74 + 0.26 * ao)[..., None]
    albedo = np.maximum(albedo, np.array([0.062, 0.058, 0.052]))
    albedo = T.lerp(albedo, np.array([0.33, 0.34, 0.28]), lichen * (1 - pores) * 0.40)
    albedo = T.lerp(albedo, np.array([0.070, 0.095, 0.030]), moss * 0.80)
    ao = 0.42 + 0.58 * ao
    rough = 0.86 + 0.08 * pores + 0.06 * lichen + 0.06 * moss - 0.08 * worn + 0.05 * (blotch - 0.5)
    return write_set(out, "hareubang", albedo, normal, rough, ao)


# --------------------------------------------------------------------------------------
# 타일링 재질
# --------------------------------------------------------------------------------------
def bake_stone(out: Path, res=1024):
    """초가 돌벽 현무암 (1m 타일): Poly Haven 결 + 기공."""
    rng = np.random.default_rng(41)
    lum, nor, arm = _basalt_source(res)
    f1, _, cid = T.worley(res, res, 72, rng)
    pick = np.random.default_rng(42).random(72 * 72)
    pores = (ss(0.40, 0.16, f1) * (pick[cid] > 0.6)).astype(np.float32)
    blotch = T.fbm(res, res, 4, 4, rng)
    # 밭담·석등(assets/textures/basalt_*: 회흑색 0.14~0.22 + 검은 기공)과 같은 톤. 실험 C 는 30% 어둡고 푸르렀다.
    albedo = T.lerp(np.array([0.105, 0.102, 0.098]), np.array([0.215, 0.208, 0.196]), blotch)
    albedo = albedo * np.clip(lum, 0.55, 1.7)[..., None] ** 0.8 * (1 - 0.62 * pores)[..., None]
    lichen = ss(0.62, 0.72, T.fbm(res, res, 6, 5, rng))
    albedo = T.lerp(albedo, np.array([0.24, 0.24, 0.20]), lichen * 0.35)
    pore_n = normal_from_height(-0.004 * pores.astype(np.float32), 1.0 / res, 1.0 / res)
    n = np.stack([nor[..., 0] * 1.2 + pore_n[..., 0], nor[..., 1] * 1.2 + pore_n[..., 1], nor[..., 2] * pore_n[..., 2]], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    ao = arm[..., 0] * (1 - 0.45 * pores)
    rough = np.clip(arm[..., 1] * 0.5 + 0.45 + 0.1 * pores, 0.6, 0.98)
    return write_set(out, "choga_stone", albedo, n, rough, ao)


def bake_thatch(out: Path, res=1024):
    """이엉 (2m 타일): 아래(+v)로 흐르는 짚단(같은 방향·색의 가닥 뭉치)을 층층이 겹쳐 그린다."""
    rng = np.random.default_rng(43)
    big = res * 2
    px = big / 2.0                                   # 픽셀/미터
    height = Image.new("F", (big, big), 0.0)
    tone = Image.new("F", (big, big), 0.35)
    dh, dt = ImageDraw.Draw(height), ImageDraw.Draw(tone)
    bundles = 1150
    for k in range(bundles):
        bx, by = rng.uniform(0, big), rng.uniform(0, big)
        angle = rng.normal(0, 0.16)
        bundle_tone = float(np.clip(rng.normal(0.5, 0.2), 0, 1))
        base = 0.10 + 0.70 * k / bundles
        for _ in range(int(rng.integers(10, 22))):
            x, y = bx + rng.normal(0, 0.022 * px), by + rng.normal(0, 0.07 * px)
            length = rng.uniform(0.12, 0.42) * px
            a = angle + rng.normal(0, 0.05)
            dx, dy = math.sin(a) * length, math.cos(a) * length
            width = max(1, int(rng.uniform(0.0030, 0.0060) * px))
            level = min(1.0, base + rng.uniform(0.0, 0.22))
            shade = float(np.clip(bundle_tone + rng.normal(0, 0.13), 0, 1))
            for ox in (-big, 0, big):
                for oy in (-big, 0, big):
                    p0, p1 = (x + ox, y + oy), (x + ox + dx, y + oy + dy)
                    if min(p0[0], p1[0]) > big or max(p0[0], p1[0]) < 0 or p0[1] > big or p1[1] < 0:
                        continue
                    dh.line([p0, p1], fill=level, width=width)
                    dt.line([p0, p1], fill=shade, width=width)
    h = np.asarray(height.resize((res, res), Image.BILINEAR), np.float32)
    shade = np.asarray(tone.resize((res, res), Image.BILINEAR), np.float32)
    weather = T.fbm(res, res, 3, 5, rng)
    damp = T.fbm(res, res, 5, 4, rng)
    # 묵은 새(띠) 지붕: 밝은 노랑이 아니라 햇볕에 바랜 황갈색 + 회갈색 + 젖어 검어진 자리
    # 원경(밉 평균)이 어둡지 않게 바탕을 밝히고, 밉에서도 남는 큰 얼룩(바랜 자리·새로 덮은 자리)으로 면을 나눈다.
    albedo = T.lerp(np.array([0.200, 0.145, 0.070]), np.array([0.490, 0.370, 0.180]), shade)
    albedo = T.lerp(albedo, np.array([0.300, 0.262, 0.190]), ss(0.45, 0.75, weather) * 0.40)
    albedo = T.lerp(albedo, np.array([0.120, 0.095, 0.060]), ss(0.62, 0.86, damp) * 0.30)
    albedo = albedo * (0.68 + 0.45 * h)[..., None]
    broad = box_blur(h, res * 0.02)
    normal = normal_from_height((h * 0.007 + broad * 0.016).astype(np.float32), 2.0 / res, 2.0 / res)
    ao = np.clip(0.62 + 0.50 * h - 0.5 * np.clip(box_blur(h, res * 0.008) - h, 0, 1), 0.45, 1.0)
    rough = 0.95 - 0.05 * h + 0.04 * (weather - 0.5)
    return write_set(out, "choga_thatch", albedo, normal, rough, ao)


def bake_wood(out: Path, res=1024):
    """풍화 목재 (1m 타일, 결은 v 방향): 나이테 줄무늬 + 갈라진 틈 + 옹이."""
    rng = np.random.default_rng(44)
    u = (np.arange(res) + 0.5) / res
    U, V = np.meshgrid(u, u)
    warp = T.fbm(res, res, 4, 4, rng, aspect=0.5)
    knots = np.zeros_like(U, np.float32)
    bend = np.zeros_like(U, np.float32)
    for _ in range(7):
        cx, cy, r = rng.random(), rng.random(), rng.uniform(0.012, 0.03)
        dx = (U - cx + 0.5) % 1 - 0.5
        dy = (V - cy + 0.5) % 1 - 0.5
        q = np.hypot(dx / r, dy / (r * 2.4))
        knots = np.maximum(knots, ss(1.2, 0.4, q))
        bend += np.sign(dx) * r * 1.1 * np.exp(-(q / 2.2) ** 2)
    rings = 0.5 + 0.5 * np.sin(2 * math.pi * ((U + bend) * 23 + warp * 3.2))
    fiber = T.fbm(res, res, 180, 3, rng, aspect=0.04)
    crack = ss(0.80, 0.90, T.fbm(res, res, 90, 3, rng, aspect=0.05))
    grey = T.fbm(res, res, 3, 4, rng)
    # 비바람에 바랜 회갈색 목재. 실험 C 는 채도가 높은 주황(0.19, 0.105, 0.048)이라 기둥·문이 주황 얼룩처럼 보였다.
    albedo = T.lerp(np.array([0.060, 0.045, 0.032]), np.array([0.180, 0.135, 0.095]), rings * 0.28 + fiber * 0.72)
    albedo = T.lerp(albedo, np.array([0.165, 0.150, 0.132]), ss(0.30, 0.70, grey) * 0.75)
    albedo = albedo * (1 - 0.60 * crack)[..., None]
    albedo = T.lerp(albedo, np.array([0.040, 0.030, 0.022]), knots * 0.80)
    h = (0.0016 * rings + 0.0022 * fiber - 0.0050 * crack + 0.0015 * knots).astype(np.float32)
    normal = normal_from_height(h, 1.0 / res, 1.0 / res)
    ao = cavity_ao(h, res, ((0.006, 0.003, 0.55), (0.02, 0.006, 0.25)))
    rough = 0.68 + 0.16 * grey + 0.14 * crack - 0.06 * rings
    return write_set(out, "choga_wood", albedo, normal, rough, ao)


def bake_hanji(out: Path, res=1024):
    """창호지 (창 1칸 = UV 0..1): 닥섬유 + 안쪽 등잔빛 발광."""
    rng = np.random.default_rng(45)
    u = (np.arange(res) + 0.5) / res
    U, V = np.meshgrid(u, u)
    mottled = T.fbm(res, res, 7, 5, rng)
    fibres = Image.new("F", (res, res), 0.0)
    draw = ImageDraw.Draw(fibres)
    for _ in range(2600):
        x, y, a, length = rng.uniform(0, res), rng.uniform(0, res), rng.uniform(0, math.pi), rng.uniform(8, 55)
        draw.line([(x, y), (x + math.cos(a) * length, y + math.sin(a) * length)], fill=float(rng.uniform(0.3, 1.0)),
                  width=1 + int(rng.random() > 0.85))
    f = np.asarray(fibres, np.float32)
    albedo = T.lerp(np.array([0.48, 0.38, 0.23]), np.array([0.66, 0.56, 0.37]), mottled) * (1 - 0.22 * f)[..., None]
    edge = np.minimum(np.minimum(U, 1 - U), np.minimum(V, 1 - V))
    ao = (0.55 + 0.45 * ss(0.0, 0.09, edge)).astype(np.float32)
    lamp = np.exp(-(((U - 0.46) / 0.42) ** 2 + ((V - 0.66) / 0.40) ** 2))
    glow = (0.20 + 0.80 * lamp) * (0.72 + 0.56 * mottled) * (1 - 0.35 * f) * ao
    emissive = np.array([1.0, 0.47, 0.13]) * np.clip(glow, 0, 1)[..., None]
    normal = normal_from_height((0.0006 * f + 0.0012 * mottled).astype(np.float32), 0.9 / res, 0.8 / res)
    rough = 0.88 - 0.12 * f
    return write_set(out, "choga_hanji", albedo, normal, rough, ao, emissive_lin=emissive)


def bake_all(out: Path, scale=1.0):
    """머티리얼 이름 -> 슬롯별 파일. scale < 1 은 테스트용 저해상도."""
    r = lambda n: max(64, int(n * scale))
    return {"hareubang": bake_hareubang(out, r(2048)), "choga_stone": bake_stone(out, r(1024)),
            "choga_thatch": bake_thatch(out, r(1024)), "choga_wood": bake_wood(out, r(1024)),
            "choga_hanji": bake_hanji(out, r(1024))}
