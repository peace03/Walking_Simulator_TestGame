// render.capture_review_pack 의 6방위 포즈 공식(engine/ai_bridge review_pack.cpp)과 동일한 계산.
// 포즈를 직접 계산하는 이유: 엔진의 camera_transform_pointer 는 /entities/<index> 를 고정한 채
// 뷰마다 월드를 다시 만드는데, 재구성 때 엔티티 순서가 바뀌어 다른 엔티티가 옮겨진다(실측).
const ANGLES = {
    hero: [35, -25],
    orbit_front: [0, -15],
    orbit_right: [90, -15],
    orbit_back: [180, -15],
    orbit_left: [-90, -15],
    top_down: [0, -90],
};

export function reviewPose(boundsMin, boundsMax, view) {
    const [yawDeg, pitchDeg] = ANGLES[view];
    const center = boundsMin.map((v, i) => (v + boundsMax[i]) / 2);
    const radius = Math.max(Math.hypot(...boundsMin.map((v, i) => (boundsMax[i] - v) / 2)), 0.5);
    const distance = (radius / Math.sin(Math.PI / 6)) * 1.1;
    const yaw = (yawDeg * Math.PI) / 180, pitch = (pitchDeg * Math.PI) / 180;
    const forward = [-Math.cos(pitch) * Math.sin(yaw), Math.sin(pitch), -Math.cos(pitch) * Math.cos(yaw)];
    return { position: center.map((c, i) => Math.fround(c - distance * forward[i])), rotation_euler_deg: [pitchDeg, yawDeg, 0] };
}
