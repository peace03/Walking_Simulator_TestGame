"""run.json -> 전/후 몽타주, 화면 정량 지표, REPORT.md (docs/experiments/exp_b_asset_factory/)."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
DOCS = HERE.parents[1] / "docs" / "experiments" / "exp_b_asset_factory"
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
        return {"pixels": int(mask.sum()), "gradient": 0.0, "edge_ratio": 0.0, "contrast": 0.0}
    return {"pixels": int(mask.sum()), "gradient": float(grad[mask].mean()),
            "edge_ratio": float((grad[mask] > 12).mean()), "contrast": float(y[mask].std())}


def font(size):
    for name in ("malgun.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def montage(rows, out, cell=(448, 252)):
    """rows: [(라벨, before 경로, after 경로)] -> 2열 비교 이미지."""
    w, h = cell
    sheet = Image.new("RGB", (w * 2 + 6, 26 + len(rows) * (h + 4)), (20, 20, 20))
    draw = ImageDraw.Draw(sheet)
    draw.text((8, 4), "BEFORE", fill=(255, 255, 255), font=font(16))
    draw.text((w + 14, 4), "AFTER", fill=(255, 255, 255), font=font(16))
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


def machine_checks(run):
    bound = [p for p in run["probes"] if p["bound"]]
    perf = run["performance"]["after"]
    return {
        "slots": len(bound) == len(run["probes"]) and not run["material_warnings"] and bool(run["negative_control_warnings"]),
        "fps": perf["frame_ms"]["p95"] <= run["budget_ms"],                    # 과제 기준: 전체 표본 p95
        "fps_every_view": perf["worst_view_p95"] <= run["budget_ms"],          # 보조(더 엄격): 모든 시점의 p95
        "vulkan": run["validation_layer_loaded"] and max(run["validation_errors"].values()) == 0 and not run["error_lines"],
    }


def render(run, metrics, checks, notes):
    ok = lambda v: "통과" if v else "**실패**"
    p = run["performance"]
    f = lambda s: f"{s['p50']:.2f} / {s['p95']:.2f} / {s['max']:.2f}"
    bound = sum(x["bound"] for x in run["probes"])
    lines = [
        "# 실험 B (경로 2): 에셋·재질 팩토리 — 돌하르방·초가집",
        "",
        "> `node tools/asset_factory/run.mjs --engine-root <YunReal>` 가 자동 생성한 리포트. "
        "'육안 판정' 절만 `tools/asset_factory/review_notes.md` (사람/에이전트가 원본 PNG 를 보고 쓴 글)를 붙인 것이다.",
        "",
        f"엔진 `{run['engine_commit']}`{' (추적 파일 변경 있음)' if run['engine_dirty'] else ' (추적 파일 변경 0)'} Release, "
        f"Vulkan SDK {run['vulkan_sdk']}, 실행 {run['stamp']} UTC, 소요 {run['seconds']}초.",
        "",
        "## 기계 판정",
        "",
        "| 기준 | 결과 | 실측 |",
        "| --- | --- | --- |",
        f"| `.yun.mat.json` 5종 슬롯 로드·반영 | {ok(checks['slots'])} | 슬롯 프로브 {bound}/{len(run['probes'])}, `--headless` 재질 경고 {len(run['material_warnings'])}건, 음성 대조군(없는 텍스처) 경고 {len(run['negative_control_warnings'])}건 |",
        f"| 60 FPS (p95 ≤ {run['budget_ms']}ms) | {ok(checks['fps'])} | After 전체 p95 {p['after']['frame_ms']['p95']:.2f}ms (Before {p['before']['frame_ms']['p95']:.2f}), 초과 표본 {p['after']['over_budget']}/{p['after']['n']} (Before {p['before']['over_budget']}) |",
        f"| (보조) 모든 시점이 각각 p95 ≤ {run['budget_ms']}ms | {ok(checks['fps_every_view'])} | 최악 시점 After {p['after']['worst_view_p95']:.2f}ms, Before {p['before']['worst_view_p95']:.2f}ms |",
        f"| Vulkan 에러 0 | {ok(checks['vulkan'])} | validation_errors before {run['validation_errors']['before']} / after {run['validation_errors']['after']}, 오류 로그 {len(run['error_lines'])}줄, 검증 레이어 로드 {run['validation_layer_loaded']} |",
        "",
        "## 스펙 전/후",
        "",
        "| 에셋 | 배치 수 | 삼각형/개 before → after | 재질 |",
        "| --- | --- | --- | --- |",
    ]
    for name, a in run["manifest"]["assets"].items():
        lines.append(f"| `{name}` | {a['instances']} | {a['triangles_before']:,} → {a['triangles_after']:,} | {', '.join(a['materials'])} |")
    total = lambda k: sum(a[k] * a["instances"] for a in run["manifest"]["assets"].values())
    lines += [f"| 합계(씬) | | {total('triangles_before'):,} → {total('triangles_after'):,} | |", "",
              "Before 의 질감은 반복 타일 3종(albedo·normal·MR, glTF 내장)이고 AO·emissive 맵이 없다(창은 단색 발광 계수). "
              "After 는 glTF 에 텍스처가 하나도 없고 전부 `.yun.mat.json` 에서 온다.", "",
              "| 재질 | albedo | normal | metallic_roughness | emissive | occlusion | 슬롯 프로브 (아래 정의) |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    def probe_text(x):
        label = x["slot"].replace("metallic_roughness", "MR")
        value = f"{x['value']:+.1f}" if x["slot"] == "occlusion" else f"{x['value'] * 100:.1f}%"
        return f"{label} {value}{'' if x['bound'] else ' ✗'}"

    for name, slots in run["manifest"]["materials"].items():
        size = lambda s: "x".join(map(str, slots[s]))
        probe = ", ".join(probe_text(x) for x in run["probes"] if x["material"] == name)
        lines.append(f"| {name} | {size('albedo')} | {size('normal')} | {size('metallic_roughness')} | {size('emissive')} | {size('occlusion')} | {probe} |")
    lines += ["", "프로브는 재질의 한 슬롯만 극단값 텍스처로 바꾼다. albedo = 그 재질이 차지한 화면 비율(점유 픽셀), "
              "normal·MR = 점유 픽셀 중 해당 AOV 가 변한 비율, emissive = 점유 픽셀 중 초록 발광 쪽으로 변한 비율, "
              "occlusion = 점유 픽셀의 평균 휘도 변화(0~255, 음수 = 어두워짐). "
              "`choga_rope` 는 `choga_thatch` 텍스처에 `base_color` 틴트를 준 재질이다. emissive 는 `choga_hanji` 외에는 검정(0)이다.",
              "", "## 프레임 (검증 레이어 OFF 인스턴스, "
              f"{run['size'][0]}x{run['size'][1]}, {len(p['after']['views'])}시점 × {run['samples_per_view']}표본 × {run['rounds']}회, 전/후 교차)",
              "", "| | n | frame_ms p50 / p95 / max | CPU p50 / p95 / max | GPU p50 / p95 / max | 16.67ms 초과 | FPS (p50 / p95) |",
              "| --- | --- | --- | --- | --- | --- | --- |"]
    for tag in ("before", "after"):
        s = p[tag]
        lines.append(f"| {tag} | {s['n']} | {f(s['frame_ms'])} | {f(s['cpu_ms'])} | {f(s['gpu_ms'])} | {s['over_budget']} | "
                     f"{1000 / s['frame_ms']['p50']:.0f} / {1000 / s['frame_ms']['p95']:.0f} |")
    heavy = sorted(p["after"]["passes"].items(), key=lambda kv: -kv[1])[:8]
    if heavy:
        lines += ["", "GPU 패스 중앙값(ms), 큰 순:", "", "| 패스 | before | after |", "| --- | --- | --- |"]
        lines += [f"| {k} | {p['before']['passes'].get(k, 0):.3f} | {v:.3f} |" for k, v in heavy]
    lines += ["", "## 6방위 정량 비교 (대상 투영 영역)", "",
              "'변화'는 전/후 다른 픽셀 비율, '노이즈'는 같은 After 재촬영 차이. 디테일 지표는 대상 픽셀의 평균 휘도 기울기와 "
              "경계 픽셀 비율이다. **지표는 디테일 양만 재고 아름다움은 판단하지 않는다.**", "",
              "| 대상 | 시점 | 변화 / 노이즈 | 기울기 before → after | 경계 비율 before → after |", "| --- | --- | --- | --- | --- |"]
    for m in metrics:
        lines.append(f"| {m['target']} | {m['view']} | {m['changed'] * 100:.1f}% / {m['noise'] * 100:.1f}% | "
                     f"{m['before']['gradient']:.1f} → {m['after']['gradient']:.1f} | "
                     f"{m['before']['edge_ratio'] * 100:.1f}% → {m['after']['edge_ratio'] * 100:.1f}% |")
    warn = sum(len(v["warnings"]) for t in ("before", "after") for views in run["captures"][t]["packs"].values() for v in views)
    lines += ["", f"review pack 노출 경고(전/후 합): {warn}건.", "",
              "![돌하르방: 눈높이 + 6방위](compare_hareubang.png)", "", "![초가집: 눈높이 + 6방위](compare_choga.png)", "",
              notes.strip(), ""]
    return "\n".join(lines)


def main(run_json):
    run = json.loads(Path(run_json).read_text(encoding="utf-8"))
    DOCS.mkdir(parents=True, exist_ok=True)
    cap = run["captures"]
    for target, eye in (("hareubang", "hareubang_face"), ("choga", "choga_front")):
        rows = [("눈높이", cap["before"]["eye"][eye], cap["after"]["eye"][eye])]
        rows += [(b["view"], b["path"], a["path"])
                 for b, a in zip(cap["before"]["packs"][target], cap["after"]["packs"][target])]
        montage(rows, DOCS / f"compare_{target}.png")
    metrics = collect_metrics(run)
    checks = machine_checks(run)
    notes_file = HERE / "review_notes.md"
    notes = notes_file.read_text(encoding="utf-8") if notes_file.exists() else "## 육안 판정\n\n(아직 작성하지 않았다.)"
    text = render(run, metrics, checks, notes)
    (DOCS / "REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    (Path(run_json).parent / "REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    (Path(run_json).parent / "metrics.json").write_text(json.dumps({"views": metrics, "checks": checks}, indent=2), encoding="utf-8")
    print(f"[report] {DOCS / 'REPORT.md'} checks={checks}")


if __name__ == "__main__":
    main(sys.argv[1])
