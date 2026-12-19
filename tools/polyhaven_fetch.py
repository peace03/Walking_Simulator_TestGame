"""Poly Haven(CC0) 원본 내려받기 + 게임용 최적화본 굽기.

원본은 out/polyhaven_src/ (git 제외, 용량 큼)에 받고 md5 를 확인한다. 저장소에는 최적화본(assets/textures/ph_*, assets/ph/)과
이 스크립트·docs/PHOTOREAL_ASSETS.md 의 출처 표만 둔다.

    python tools/polyhaven_fetch.py            # 받기 + 굽기
출력:
    assets/textures/<이름>_{albedo,normal,mr}.jpg   (프롭 텍스처 대체: 알베도에 AO 를 약하게 곱함, 노말 GL, ARM 그대로 MR)
    assets/ph/<id>/  모델 glTF 1k 원본(bin·텍스처 jpg) — 생성기가 읽어 환경 glTF 로 합친다.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "out" / "polyhaven_src"
TEX_OUT = ROOT / "assets" / "textures"
MODEL_OUT = ROOT / "assets" / "ph"
API = "https://api.polyhaven.com/files/"
UA = {"User-Agent": "Mozilla/5.0 (JejuOlle asset pipeline)"}

# 프롭 텍스처: 게임 이름 -> (Poly Haven id, 해상도, AO 를 알베도에 곱하는 세기)
TEXTURES = {
    "basalt": ("rock_wall_08", "2k", 0.6),
    "thatch": ("thatch_roof_angled", "2k", 0.5, 1.75, 1.25),  # 2차: reed_roof_04(갈대 다발) -> 실제 짚 이엉 결
    "palm_bark": ("palm_bark", "2k", 0.6, 1.1, 0.9),            # 2차: 야자 줄기(섬유질 고리)
    "wood": ("weathered_planks", "2k", 0.5),
    "plaster": ("white_plaster_rough_01", "2k", 0.5),
    "bark": ("bark_brown_01", "2k", 0.6),
    "rockface": ("dark_rock_02", "2k", 0.5, 2.1, 0.7),
}
# 모델: id -> 해상도
MODELS = {"rock_07": "1k", "rock_moss_set_01": "1k", "ceramic_pot": "1k", "planter_pot_clay": "1k",
          "island_tree_01": "1k", "island_tree_02": "1k", "island_tree_03": "1k"}
# 스캔 모델 -> Blender 로 줄인 결과: (출력 이름, 목표 삼각형/오브젝트). tools/blender_decimate.py
DECIMATE = [("rock_07", "rock_07_lo", 320), ("rock_07", "rock_07_mid", 1600), ("rock_moss_set_01", "rock_moss_lo", 400),
            ("rock_moss_set_01", "rock_moss_mid", 1800), ("ceramic_pot", "ceramic_pot", 3000), ("planter_pot_clay", "planter_pot_clay", 2500)]
# 모델 텍스처(assets/textures/ph_*): (id, 밝기, 채도)
MODEL_TEX = [("rock_07", 0.62, 0.45), ("rock_moss_set_01", 0.8, 0.6), ("ceramic_pot", 1.0, 1.0), ("planter_pot_clay", 1.0, 1.0)]
# ---- 2차(PASS2): 잔디·억새·야자 잎·귤나무·해변 소품 ----
MODELS.update({"grass_medium_01": "1k", "grass_medium_02": "1k", "lambis_shell": "1k", "wicker_basket_02": "1k",
               "food_lime_01": "1k", "dead_tree_trunk_02": "1k"})
DECIMATE += [("lambis_shell", "lambis_shell", 1400), ("wicker_basket_02", "wicker_basket", 2600),
             ("food_lime_01", "lime", 160), ("dead_tree_trunk_02", "driftwood", 1600),
             ("grass_medium_01", "grass_medium_01", 100000)]  # 잔디는 줄이지 않고 위치·노말·UV 만 (잎 띠가 무너짐)
MODEL_TEX += [("lambis_shell", 1.05, 1.0), ("wicker_basket_02", 0.9, 0.85), ("dead_tree_trunk_02", 0.95, 0.6)]
# 알파가 필요한 잎·풀 지도 (2k png/jpg) : (id, 지도 키, 형식)
MAPS = [("grass_medium_01", "Diffuse", "jpg"), ("grass_medium_01", "Alpha", "png"), ("grass_medium_01", "nor_gl", "jpg"),
        ("grass_medium_01", "arm", "jpg"), ("grass_medium_02", "Diffuse", "jpg"), ("grass_medium_02", "Alpha", "png"),
        ("grass_medium_02", "nor_gl", "jpg"), ("grass_medium_02", "arm", "jpg"), ("food_lime_01", "Diffuse", "jpg"),
        ("food_lime_01", "nor_gl", "jpg"), ("food_lime_01", "Rough", "jpg"), ("island_tree_02", "leaves_alpha", "png", "1k")]
BLENDER = Path("C:/Program Files/Blender Foundation/Blender 5.2/blender.exe")


def get_json(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))


def download(url, dest: Path, md5=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (md5 is None or hashlib.md5(dest.read_bytes()).hexdigest() == md5):
        return dest
    data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300).read()
    if md5 and hashlib.md5(data).hexdigest() != md5:
        raise SystemExit(f"md5 불일치: {url}")
    dest.write_bytes(data)
    return dest


def fetch_texture(pid, res):
    f = get_json(API + pid)
    out = {}
    for key, slot in (("Diffuse", "diff"), ("nor_gl", "nor"), ("arm", "arm"), ("AO", "ao"), ("Rough", "rough")):
        if key not in f:
            continue
        e = f[key][res].get("jpg") or f[key][res]["png"]
        out[slot] = download(e["url"], SRC / pid / Path(e["url"]).name, e.get("md5"))
    return out


def bake_texture(name, pid, res, ao_strength, gain=1.0, sat=1.0):
    t = fetch_texture(pid, res)
    alb = np.asarray(Image.open(t["diff"]).convert("RGB"), np.float32) / 255.0
    if "arm" in t:
        arm = Image.open(t["arm"]).convert("RGB")
        ao = np.asarray(arm, np.float32)[..., 0:1] / 255.0
        mr = np.asarray(arm, np.float32) / 255.0
        mr[..., 0] = 1.0  # R 은 glTF MR 에서 안 쓴다
    else:
        ao = (np.asarray(Image.open(t["ao"]).convert("L"), np.float32) / 255.0)[..., None] if "ao" in t else np.ones((*alb.shape[:2], 1), np.float32)
        rough = np.asarray(Image.open(t["rough"]).convert("L"), np.float32) / 255.0
        mr = np.stack([np.ones_like(rough), rough, np.zeros_like(rough)], -1)
    alb = alb * (1.0 - ao_strength + ao_strength * ao)
    lum = alb.mean(-1, keepdims=True)
    alb = (lum + (alb - lum) * sat) * gain
    TEX_OUT.mkdir(parents=True, exist_ok=True)
    save = lambda a, suf: Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(TEX_OUT / f"{name}_{suf}.jpg", quality=90, optimize=True)
    save(alb, "albedo")
    Image.open(t["nor"]).convert("RGB").save(TEX_OUT / f"{name}_normal.jpg", quality=92, optimize=True)
    save(mr, "mr")
    return pid


def fetch_map(pid, key, fmt, res="2k"):
    e = get_json(API + pid)[key][res][fmt]
    return download(e["url"], MODEL_OUT / pid / "textures" / Path(e["url"]).name, e.get("md5"))


def fetch_model(pid, res):
    f = get_json(API + pid)["gltf"][res]["gltf"]
    root = MODEL_OUT / pid
    download(f["url"], root / f"{pid}.gltf", f.get("md5"))
    for rel, e in f["include"].items():
        download(e["url"], root / rel, e.get("md5"))
    return root / f"{pid}.gltf"


if __name__ == "__main__":
    lock = {}
    for name, (pid, res, ao, *adj) in TEXTURES.items():
        print("texture", name, pid)
        bake_texture(name, pid, res, ao, *adj)
        lock[name] = pid
    for pid, res in MODELS.items():
        print("model", pid)
        fetch_model(pid, res)
        lock[pid] = res
    sys.path.insert(0, str(ROOT / "tools"))
    import subprocess

    import jeju_ph as PH
    (ROOT / "assets" / "ph_opt").mkdir(exist_ok=True)
    (ROOT / "out" / "ph_trees").mkdir(parents=True, exist_ok=True)
    for src, dst, tris in DECIMATE:
        subprocess.run([str(BLENDER), "-b", "-P", str(ROOT / "tools" / "blender_decimate.py"), "--", str(MODEL_OUT / src / f"{src}.gltf"),
                        str(ROOT / "assets" / "ph_opt" / f"{dst}.gltf"), str(tris)], check=True, capture_output=True)
    for pid, gain, sat in MODEL_TEX:
        PH.ph_textures(pid, gain=gain, sat=sat)
    for pid, key, fmt, *res in MAPS:
        fetch_map(pid, key, fmt, *res)
    import ph_atlas
    ph_atlas.bake_all()
    for n in (1, 2, 3):
        pid = f"island_tree_0{n}"
        subprocess.run([str(BLENDER), "-b", "-P", str(ROOT / "tools" / "blender_tree.py"), "--", str(MODEL_OUT / pid / f"{pid}.gltf"),
                        str(ROOT / "out" / "ph_trees" / f"{pid}.gltf"), "6000", "30000"], check=True, capture_output=True)
        PH.ph_textures(pid, stem=pid, out=f"it{n}_trunk")
        PH.ph_textures(pid, stem=pid + "_branches", out=f"it{n}_twig")
        PH.ph_textures(pid, stem=pid + "_leaves", gain=1.45, sat=1.25, out=f"it{n}_leaf")
    print(json.dumps(lock))
