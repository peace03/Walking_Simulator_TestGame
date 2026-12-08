"""run.json -> 실험 B(기준점)/C 몽타주, 화면 정량 지표, REPORT.md (docs/experiments/exp_c_asset_polish/)."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import swap  # noqa: E402

DOCS = HERE.parents[1] / "docs" / "experiments" / "exp_c_asset_polish"
# 눈 근접 화면에서 석상 얼굴이 빈틈없이 덮는 사각형: 이 안에 뒤 배경이 보이면 메시의 구멍이다.
FACE_RECT = (480, 240, 800, 620)
FOV_DEG = 55.0  # scenes/main.yun.scene.json main_camera


def project_bbox(pose, bounds_min, bounds_max, width, height, fov_deg=FOV_DEG):
    """월드 AABB 의 화면 사각형 (x0, y0, x1, y1). 카메라 -Z 전방, R = Ry(yaw)*Rx(pitch)."""
    pitch, yaw = (math.radians(a) for a in pose.get("rotation_euler_deg", pose.get("rotation", [0, 0, 0]))[:2])
    ry = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    rx = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    corners = np.array([[x, y, z] for x in (bounds_min[0], bounds_max[0]) for y in (bounds_min[1], bounds_max[1])
                        for z in (bounds_min[2], bounds_max[2])])
    cam = (corners - np.array(pose["position"])) @ (ry @ rx)
    if np.any(cam[:, 2] > -0.05):
        return 0, 0, width, height
    f = height / 2 / math.tan(math.radians(fov_deg) / 2)
    xs = width / 2 + f * cam[:, 0] / -cam[:, 2]
    ys = height / 2 - f * cam[:, 1] / -cam[:, 2]
    return (max(0, int(xs.min())), max(0, int(ys.min())), min(width, int(math.ceil(xs.max()))),
            min(height, int(math.ceil(ys.max()))))


def luma(path):
    return np.asarray(Image.open(path).convert("RGB"), np.float32)


def asset_metrics(img, hidden, box):
    """대상 픽셀(숨김 촬영과 다른 곳, 투영 사각형 안)의 디테일 지표."""
    x0, y0, x1, y1 = box
    a, b = img[y0:y1, x0:x1], hidden[y0:y1, x0:x1]
    mask = np.abs(a - b).max(-1) > 12
    y = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    gy, gx = np.gradient(y)
    grad = np.hypot(gx, gy)
    if mask.sum() < 50:
        return {"pixels": int(mask.sum()), "gradient": 0.0, "edge_ratio": 0.0, "contrast": 0.0, "dark": 0.0, "mean": 0.0}
    return {"pixels": int(mask.sum()), "gradient": float(grad[mask].mean()),
            "edge_ratio": float((grad[mask] > 12).mean()), "contrast": float(y[mask].std()),
            "dark": float(np.percentile(y[mask], 10)), "mean": float(y[mask].mean())}


def font(size):
    for name in ("malgun.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def montage(rows, out, cell=(448, 252), titles=("실험 B", "실험 C")):
    """rows: [(라벨, before 경로, after 경로)] -> 2열 비교 이미지."""
    w, h = cell
    sheet = Image.new("RGB", (w * 2 + 6, 26 + len(rows) * (h + 4)), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 3), titles[0], fill=(255, 255, 255), font=font(16))
    draw.text((w + 14, 3), titles[1], fill=(255, 255, 255), font=font(16))
    for i, (label, before, after) in enumerate(rows):
        y = 26 + i * (h + 4)
        for k, path in enumerate((before, after)):
            sheet.paste(Image.open(path).convert("RGB").resize((w, h), Image.LANCZOS), (k * (w + 6), y))
        draw.text((6, y + 4), label, fill=(255, 240, 0), font=font(14), stroke_width=2, stroke_fill=(0, 0, 0))
    sheet.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG).save(out, optimize=True)


def collect_metrics(run):
    rows = []
    for target in run["packs"]:
        name = target["name"]
        for k, view in enumerate(run["captures"]["before"]["packs"][name]):
            paths = {tag: run["captures"][tag]["packs"][name][k]["path"] for tag in ("before", "after", "after_repeat", "hidden")}
            imgs = {tag: luma(p) for tag, p in paths.items()}
            h, w = imgs["before"].shape[:2]
            box = project_bbox(view["pose"], target["bounds_min"], target["bounds_max"], w, h)
            x0, y0, x1, y1 = box
            crop = lambda t: imgs[t][y0:y1, x0:x1]
            rows.append({
                "target": name, "view": view["view"],
                "before": asset_metrics(imgs["before"], imgs["hidden"], box),
                "after": asset_metrics(imgs["after"], imgs["hidden"], box),
                "changed": float((np.abs(crop("before") - crop("after")).max(-1) > 12).mean()),
                "noise": float((np.abs(crop("after") - crop("after_repeat")).max(-1) > 12).mean()),
            })
    return rows


def see_through_pixels(shot, hidden, rect=FACE_RECT):
    """얼굴 사각형 안에서 알베도와 노멀이 '석상을 숨긴 화면'과 모두 같은 픽셀 = 구멍으로 뒤가 비친 픽셀.
    알베도만 보면 뒤의 어두운 나무줄기와 현무암 색이 우연히 같아 오탐이 난다. shot/hidden: {albedo, normal} 경로."""
    x0, y0, x1, y1 = rect
    same = True
    for aov in ("albedo", "normal"):
        a, b = (np.asarray(Image.open(p[aov]).convert("RGB"), np.float32)[y0:y1, x0:x1] for p in (shot, hidden))
        same = same & (np.abs(a - b).max(-1) <= 4)
    return int(same.sum())


def eye_compare(before, after, out):
    """눈 근접 B/C: 위는 화면 그대로, 아래는 실험 B 에서 밝은 점이 보인 자리의 8배 확대."""
    sheet = Image.new("RGB", (1286, 26 + 360 + 6 + 360), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    for k, (title, path) in enumerate((("실험 B", before), ("실험 C", after))):
        img = Image.open(path).convert("RGB")
        x = k * 646
        draw.text((x + 8, 3), title, fill=(255, 255, 255), font=font(16))
        sheet.paste(img.resize((640, 360), Image.LANCZOS), (x, 26))
        sheet.paste(img.crop((560, 340, 640, 385)).resize((640, 360), Image.NEAREST), (x, 392))
    sheet.save(out, optimize=True)


def machine_checks(run, extra):
    bound = [p for p in run["probes"] if p["bound"]]
    return {
        "slots": len(bound) == len(run["probes"]) and not run["material_warnings"] and bool(run["negative_control_warnings"]),
        "vram": extra["vram"]["after"] < extra["vram"]["before"],
        "eye_hole": extra["holes"]["after"] == 0,
        "fps": run["performance"]["after"]["pass"],
        "fps_every_view": run["performance"]["after"]["worst_view_p95"] <= run["budget_ms"],
        "vulkan": run["validation_layer_loaded"] and max(run["validation_errors"].values()) == 0 and not run["error_lines"],
    }


def render(run, metrics, checks, extra, notes):
    ok = lambda v: "통과" if v else "**실패**"
    p = run["performance"]
    mib = lambda b: b / 2 ** 20
    bound = sum(x["bound"] for x in run["probes"])
    vb, va = extra["vram"]["before"], extra["vram"]["after"]
    prof = run["profiler"]
    bench = prof["benchmark"]
    after = p["after"]
    lines = [
        "# 실험 C: 제주 에셋 시각 결함 마감 — 돌하르방·초가집",
        "",
        "> `node tools/asset_factory/run.mjs --engine-root <YunReal>` 가 자동 생성한 리포트. "
        "'육안 판정' 이후만 `tools/asset_factory/review_notes.md` (에이전트가 원본 PNG 를 보고 쓴 글)를 붙인 것이다. "
        f"'B' 는 커밋 `{run['baseline']['commit']}` 의 소스로 같은 실행에서 다시 만든 에셋이다.",
        "",
        f"엔진 `{run['engine_commit']}`{' (추적 파일 변경 있음)' if run['engine_dirty'] else ' (추적 파일 변경 0)'} Release, "
        f"Vulkan SDK {run['vulkan_sdk']}, 실행 {run['stamp']} UTC, 전체 소요 {run['seconds']}초.",
        "",
        "## 기계 판정",
        "",
        "| 기준 | 결과 | 실측 |",
        "| --- | --- | --- |",
        f"| 재질 슬롯 반영, `--headless` 재질 경고 0 | {ok(checks['slots'])} | 슬롯 프로브 {bound}/{len(run['probes'])}, 경고 {len(run['material_warnings'])}건, 음성 대조군(없는 텍스처) {len(run['negative_control_warnings'])}건 |",
        f"| 검정 emissive 제거(VRAM 절감) | {ok(checks['vram'])} | 추정 {mib(vb):.1f} → {mib(va):.1f} MiB ({mib(va - vb):+.1f}) |",
        f"| 눈 근접의 뚫린 픽셀 0 | {ok(checks['eye_hole'])} | 얼굴 영역에서 뒤 배경이 비친 픽셀 B {extra['holes']['before']} → C {extra['holes']['after']} |",
        f"| 60 FPS (전체 p95 ≤ {run['budget_ms']}ms) | {ok(checks['fps'])} | C 16.6ms 초과 {after['over_budget']}/{after['n']} ({after['over_budget'] / after['n'] * 100:.1f}%, 5% 이하면 전체 p95 ≤ 16.6ms), 시점별 p95 최댓값 {after['frame_ms']['p95_max']:.2f}ms |",
        f"| (보조) 모든 시점의 p95 ≤ {run['budget_ms']}ms | {ok(checks['fps_every_view'])} | 최악 시점 C {after['worst_view_p95']:.2f}ms, B {p['before']['worst_view_p95']:.2f}ms |",
        f"| Vulkan 에러 0 | {ok(checks['vulkan'])} | validation_errors B {run['validation_errors']['before']} / C {run['validation_errors']['after']}, 오류 로그 {len(run['error_lines'])}줄, 검증 레이어 로드 {run['validation_layer_loaded']} |",
        "",
        "## 스펙 B → C",
        "",
        "| 에셋 | 배치 수 | 삼각형/개 B → C |",
        "| --- | --- | --- |",
    ]
    before_assets = extra["before_assets"]
    for name, a in run["manifest"]["assets"].items():
        lines.append(f"| `{name}` | {a['instances']} | {before_assets[name]['triangles_after']:,} → {a['triangles_after']:,} |")
    total = lambda assets: sum(a["triangles_after"] * a["instances"] for a in assets.values())
    lines += [f"| 합계(씬) | | {total(before_assets):,} → {total(run['manifest']['assets']):,} |", "",
              "텍스처 메모리는 엔진이 재질 텍스처를 RGBA8 비압축 + 전체 mip 으로 올리는 것(`runtime_renderer.cpp` "
              "`create_texture_mips`)을 근거로 고유 파일마다 계산한 **추정치**다(VRAM 실측 아님).", "",
              "| 재질 | 슬롯 수 | 슬롯 프로브 (albedo = 화면 점유, normal·MR·emissive = 점유 중 변한 비율, occlusion = 휘도 변화) |",
              "| --- | --- | --- |"]
    def probe_text(x):
        label = x["slot"].replace("metallic_roughness", "MR")
        value = f"{x['value']:+.1f}" if x["slot"] == "occlusion" else f"{x['value'] * 100:.1f}%"
        return f"{label} {value}{'' if x['bound'] else ' ✗'}"

    for name, slots in run["manifest"]["materials"].items():
        probe = ", ".join(probe_text(x) for x in run["probes"] if x["material"] == name)
        lines.append(f"| {name} | {len(slots)} | {probe} |")
    lines += ["", f"## 프레임 (검증 레이어 OFF, {run['size'][0]}x{run['size'][1]}, {len(after['views'])}시점 × "
              f"{run['samples_per_view']}프레임 × {run['rounds']}회, B/C 교차)", "",
              "`render.profile_frame` 다중 프레임은 묶음별 p50/p95/max/초과 수만 돌려주고 원시 표본이 없다. 그래서 "
              "p50 은 묶음 p50 의 중앙값, p95 는 묶음 p95 의 중앙값과 **상한**(전체 표본의 p95 는 이 값을 넘을 수 없다)이다. "
              "프레임 시간은 파이프라인 연속 프레임의 벽시계 시간이라 실험 B 리포트의 값(1프레임 max(cpu,gpu))과 직접 비교할 수 없다. "
              "B/C 는 같은 방식으로 같은 실행에서 쟀다.", "",
              "| | n | p50 | p95 (중앙값 / 상한) | max | 16.6ms 초과 | FPS (p50 / p95 상한) | GPU p50 |",
              "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for tag, label in (("before", "B"), ("after", "C")):
        m = p[tag]["frame_ms"]
        lines.append(f"| {label} | {p[tag]['n']} | {m['p50']:.2f} | {m['p95_median']:.2f} / {m['p95_max']:.2f} | {m['max']:.2f} | "
                     f"{p[tag]['over_budget']} | {1000 / m['p50']:.0f} / {1000 / m['p95_max']:.0f} | {p[tag]['gpu_ms']['p50']:.2f} |")
    worst = sorted(after["views"], key=lambda v: -v["p95"])[:3]
    lines += ["", "C 에서 p95 가 큰 시점: " + ", ".join(f"`{v['view']}` {v['p95']:.2f}ms (GPU {v['gpu']:.2f})" for v in worst) + "."]
    heavy = sorted(after["passes"].items(), key=lambda kv: -kv[1])[:8]
    if heavy:
        lines += ["", "GPU 패스 중앙값(ms), 큰 순:", "", "| 패스 | B | C |", "| --- | --- | --- |"]
        lines += [f"| {k} | {p['before']['passes'].get(k, 0):.3f} | {v:.3f} |" for k, v in heavy]
    schema = (prof.get("schema") or {}).get("properties", {}).get("frames", {})
    lines += ["", "## 프로파일링 시간", "",
              f"`tools/list` 의 `render.profile_frame.frames`: 기본 {schema.get('default')}, 최대 {schema.get('maximum')}. "
              f"사용한 방식: {', '.join(after['modes'])}.", "",
              "| 항목 | 값 |", "| --- | --- |",
              f"| 같은 시점 {bench['samples']}표본: 다중 프레임 1회 | {bench['multi_seconds']:.2f}초 |",
              f"| 같은 시점 {bench['samples']}표본: 1프레임 × {bench['samples']}회(폴백 방식) | {bench['single_seconds']:.2f}초 ({bench['single_seconds'] / bench['multi_seconds']:.1f}배) |",
              f"| 프레임 측정 단계 전체(B/C, {p['before']['n'] + after['n']}프레임, 시점 전환 `{prof['view_switch']}`) | {prof['perf_seconds']:.0f}초 |",
              f"| 파이프라인 전체(촬영·빌드·프로브 포함) | {run['seconds']}초 (실험 B 리포트 1840초) |",
              f"| 측정 중 호스트 CPU 점유율 | {prof['host_cpu_busy'] * 100:.0f}% |", "",
              "전체 시간은 시점 수·촬영 구성·엔진 커밋이 실험 B 와 달라 참고값이다. 같은 조건의 비교는 위 두 행이다."]
    lines += ["", "## 6방위 정량 비교 (대상 투영 영역)", "",
              "'어두운 10%' 는 대상 픽셀 휘도의 10번째 백분위(0~255, 그늘면 지표). 기울기·경계는 디테일 **양**만 잰다.", "",
              "| 대상 | 시점 | 변화 / 노이즈 | 어두운 10% B → C | 평균 휘도 B → C | 기울기 B → C |", "| --- | --- | --- | --- | --- | --- |"]
    for m in metrics:
        b, a = m["before"], m["after"]
        lines.append(f"| {m['target']} | {m['view']} | {m['changed'] * 100:.1f}% / {m['noise'] * 100:.1f}% | "
                     f"{b['dark']:.0f} → {a['dark']:.0f} | {b['mean']:.0f} → {a['mean']:.0f} | {b['gradient']:.1f} → {a['gradient']:.1f} |")
    warn = sum(len(v["warnings"]) for t in ("before", "after") for views in run["captures"][t]["packs"].values() for v in views)
    lines += ["", f"review pack 노출 경고(B/C 합): {warn}건.", "",
              "![눈 근접](compare_eyes.png)", "", "![돌하르방: 눈높이·스폰 + 6방위](compare_hareubang.png)", "",
              "![초가집: 눈높이·원경·벽 + 6방위](compare_choga.png)", "", notes.strip(), ""]
    return "\n".join(lines)


def main(run_json):
    run = json.loads(Path(run_json).read_text(encoding="utf-8"))
    DOCS.mkdir(parents=True, exist_ok=True)
    cap = run["captures"]
    for target, eyes in (("hareubang", (("눈높이", "hareubang_face"), ("스폰", "spawn"))),
                         ("choga", (("눈높이", "choga_front"), ("원경", "choga_far"), ("벽", "choga_wall")))):
        rows = [(label, cap["before"]["eye"][e], cap["after"]["eye"][e]) for label, e in eyes]
        rows += [(b["view"], b["path"], a["path"])
                 for b, a in zip(cap["before"]["packs"][target], cap["after"]["packs"][target])]
        montage(rows, DOCS / f"compare_{target}.png")
    eye_compare(cap["before"]["eye"]["hareubang_eyes"], cap["after"]["eye"]["hareubang_eyes"], DOCS / "compare_eyes.png")

    base = Path(run["baseline"]["dir"])
    base_docs = [swap.read_json(f) for f in sorted((base / "materials" / "asset_factory").glob("*.yun.mat.json"))]
    extra = {
        "vram": {"before": swap.texture_bytes(base_docs, base / "scenes"), "after": run["manifest"]["texture_bytes"]},
        "holes": {tag: see_through_pixels(cap[tag]["eyes"], cap["hidden"]["eyes"]) for tag in ("before", "after")},
        "before_assets": swap.read_json(base / "out" / "asset_factory" / "build_manifest.json")["assets"],
    }
    metrics = collect_metrics(run)
    checks = machine_checks(run, extra)
    notes_file = HERE / "review_notes.md"
    notes = notes_file.read_text(encoding="utf-8") if notes_file.exists() else "## 육안 판정\n\n(아직 작성하지 않았다.)"
    text = render(run, metrics, checks, extra, notes)
    (DOCS / "REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    (Path(run_json).parent / "REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    (Path(run_json).parent / "metrics.json").write_text(
        json.dumps({"views": metrics, "checks": checks, "vram": extra["vram"], "holes": extra["holes"]}, indent=2), encoding="utf-8")
    print(f"[report] {DOCS / 'REPORT.md'} checks={checks}")


if __name__ == "__main__":
    main(sys.argv[1])
