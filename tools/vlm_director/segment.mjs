// 카메라 포즈 + 높이맵 광선 행진으로 화면 픽셀을 하늘/얕은 바다/깊은 바다/백사장/기타 지면으로 나눈다.
// 색에 의존하지 않으므로 패치로 조명·색이 바뀌어도 같은 픽셀을 비교한다. 소품(가림)은 무시한다.
import fs from "node:fs";
import path from "node:path";

export const CLASS = { SKY: 0, SHALLOW: 1, DEEP: 2, SAND: 3, LAND: 4 };
export const CLASS_NAMES = ["sky", "shallow_water", "deep_water", "sand", "land"];
const SHALLOW_MIN_M = 0.15, SHALLOW_MAX_M = 3.0, SAND_MAX_Y_M = 2.4;

export function loadTerrain(sceneDoc, sceneDir) {
    const entity = sceneDoc.entities.find((e) => e.components.Terrain);
    const t = entity.components.Terrain;
    const raw = fs.readFileSync(path.resolve(sceneDir, t.heightmap));
    const [ox, oy, oz] = entity.components.Transform.position;
    const heightAt = (x, z) => {
        const col = Math.round((x - ox) / t.sample_spacing_m);
        const row = Math.round((z - oz) / t.sample_spacing_m);
        if (col < 0 || row < 0 || col >= t.heightmap_width || row >= t.heightmap_height) return -16;
        return oy + t.height_offset + (raw.readUInt16LE((row * t.heightmap_width + col) * 2) / 65535) * t.height_scale;
    };
    return { heightAt };
}

/** @returns {{width:number,height:number,classes:Uint8Array,distance:Float32Array}} */
export function segmentView(terrain, pose, { fovDeg = 55, width = 320, height = 180, seaLevel = 0, far = 2400 } = {}) {
    const classes = new Uint8Array(width * height);
    const distance = new Float32Array(width * height);
    const [px, py, pz] = pose.position;
    const pitch = (pose.rotation_euler_deg[0] * Math.PI) / 180;
    const yaw = (pose.rotation_euler_deg[1] * Math.PI) / 180;
    // R = Ry(yaw) * Rx(pitch), 카메라 전방 = -Z
    const f = [-Math.cos(pitch) * Math.sin(yaw), Math.sin(pitch), -Math.cos(pitch) * Math.cos(yaw)];
    const r = [Math.cos(yaw), 0, -Math.sin(yaw)];
    const u = [Math.sin(pitch) * Math.sin(yaw), Math.cos(pitch), Math.sin(pitch) * Math.cos(yaw)];
    const tanV = Math.tan((fovDeg * Math.PI) / 360);
    const tanH = (tanV * width) / height;
    for (let y = 0; y < height; y++) {
        const sy = (1 - (2 * (y + 0.5)) / height) * tanV;
        for (let x = 0; x < width; x++) {
            const sx = ((2 * (x + 0.5)) / width - 1) * tanH;
            const d = [0, 1, 2].map((k) => f[k] + r[k] * sx + u[k] * sy);
            const len = Math.hypot(...d);
            const i = y * width + x;
            classes[i] = CLASS.SKY;
            distance[i] = far;
            for (let t = 1; t < far; t += Math.max(0.5, t * 0.01)) {
                const wx = px + (d[0] / len) * t, wy = py + (d[1] / len) * t, wz = pz + (d[2] / len) * t;
                if (d[1] > 0 && wy > 200) break;
                const ground = terrain.heightAt(wx, wz);
                if (wy > Math.max(ground, seaLevel)) continue;
                if (ground < seaLevel) {
                    const depth = seaLevel - ground;
                    classes[i] = depth >= SHALLOW_MIN_M && depth <= SHALLOW_MAX_M ? CLASS.SHALLOW : CLASS.DEEP;
                } else {
                    classes[i] = ground <= SAND_MAX_Y_M ? CLASS.SAND : CLASS.LAND;
                }
                distance[i] = t;
                break;
            }
        }
    }
    return { width, height, classes, distance };
}
