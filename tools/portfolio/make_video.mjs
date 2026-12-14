// raw_highlight.mp4 에서 지역·시간대·미니게임·드론 투어 장면만 잘라 1~2분 하이라이트로 합친다 (구간은 record_highlight 의 clip 시각 기준, 녹화 시작 앞 여유 1.5초 포함).
//   node tools/portfolio/make_video.mjs  → <PORTFOLIO_OUT>/jeju_highlight.mp4
import { spawnSync } from "node:child_process";
const OUT = process.env.PORTFOLIO_OUT || "C:/project/game/portfolio_out";
const FFMPEG = process.env.FFMPEG || "C:/project/game/portfolio_out/tools/ffmpeg-master-latest-win64-gpl/bin/ffmpeg.exe";
const LEAD = 1.5, FADE = 0.25;
const SEG = [[0, 19], [29, 41], [47, 54.8], [55, 64], [73, 77.4], [77.9, 84.6], [88, 92.3], [93, 99.5], [103.5, 107.9], [114, 120.7], [124, 133.1], [137.6, 144.8], [148.9, 153.4], [153.4, 165], [167.6, 173]];
let total = 0, f = "", ins = "";
SEG.forEach(([a, b], i) => {
  const d = b - a; total += d;
  f += `[0:v]trim=start=${a + LEAD}:end=${b + LEAD},setpts=PTS-STARTPTS,fade=t=in:st=0:d=${FADE},fade=t=out:st=${d - FADE}:d=${FADE}[v${i}];`; ins += `[v${i}]`;
});
f += `${ins}concat=n=${SEG.length}:v=1:a=0[out]`;
const r = spawnSync(FFMPEG, ["-hide_banner", "-loglevel", "error", "-i", `${OUT}/raw_highlight.mp4`, "-filter_complex", f, "-map", "[out]", "-r", "30", "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", `${OUT}/jeju_highlight.mp4`], { stdio: "inherit" });
console.log("segments", SEG.length, "expected seconds", total.toFixed(1), "exit", r.status);
