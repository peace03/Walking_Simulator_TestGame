// 의존성 없는 8비트 RGB/RGBA PNG 디코더·인코더 (인터레이스 미지원: 엔진은 쓰지 않는다).
import zlib from "node:zlib";

const SIGNATURE = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);

/** @returns {{width:number,height:number,data:Buffer}} data 는 RGBA8 */
export function decodePng(file) {
    if (!file.subarray(0, 8).equals(SIGNATURE)) throw new Error("PNG 가 아닙니다.");
    let width = 0, height = 0, channels = 0;
    const idat = [];
    for (let at = 8; at < file.length; ) {
        const length = file.readUInt32BE(at);
        const type = file.toString("latin1", at + 4, at + 8);
        const body = file.subarray(at + 8, at + 8 + length);
        if (type === "IHDR") {
            width = body.readUInt32BE(0);
            height = body.readUInt32BE(4);
            channels = { 2: 3, 6: 4 }[body[9]];
            if (body[8] !== 8 || !channels || body[12] !== 0) throw new Error("지원하지 않는 PNG 형식입니다.");
        } else if (type === "IDAT") idat.push(body);
        else if (type === "IEND") break;
        at += length + 12;
    }
    const raw = zlib.inflateSync(Buffer.concat(idat));
    const stride = width * channels;
    const pixels = Buffer.alloc(stride * height);
    for (let y = 0; y < height; y++) {
        const filter = raw[y * (stride + 1)];
        const row = y * stride;
        for (let x = 0; x < stride; x++) {
            const a = x >= channels ? pixels[row + x - channels] : 0;
            const b = y > 0 ? pixels[row - stride + x] : 0;
            const c = x >= channels && y > 0 ? pixels[row - stride + x - channels] : 0;
            let predictor = 0;
            if (filter === 1) predictor = a;
            else if (filter === 2) predictor = b;
            else if (filter === 3) predictor = (a + b) >> 1;
            else if (filter === 4) {
                const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
                predictor = pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
            }
            pixels[row + x] = (raw[y * (stride + 1) + 1 + x] + predictor) & 255;
        }
    }
    if (channels === 4) return { width, height, data: pixels };
    const data = Buffer.alloc(width * height * 4, 255);
    for (let i = 0; i < width * height; i++) pixels.copy(data, i * 4, i * 3, i * 3 + 3);
    return { width, height, data };
}

export function encodePng({ width, height, data }) {
    const raw = Buffer.alloc((width * 4 + 1) * height);
    for (let y = 0; y < height; y++) data.copy(raw, y * (width * 4 + 1) + 1, y * width * 4, (y + 1) * width * 4);
    const chunk = (type, body) => {
        const out = Buffer.alloc(body.length + 12);
        out.writeUInt32BE(body.length, 0);
        out.write(type, 4, "latin1");
        body.copy(out, 8);
        out.writeUInt32BE(zlib.crc32(out.subarray(4, body.length + 8)), body.length + 8);
        return out;
    };
    const header = Buffer.alloc(13);
    header.writeUInt32BE(width, 0);
    header.writeUInt32BE(height, 4);
    header[8] = 8;
    header[9] = 6;
    return Buffer.concat([SIGNATURE, chunk("IHDR", header), chunk("IDAT", zlib.deflateSync(raw, { level: 9 })), chunk("IEND", Buffer.alloc(0))]);
}

/** 행(row)별 이미지 목록을 박스 필터로 cellW x cellH 로 줄여 격자 한 장으로 합친다. */
export function contactSheet(rows, cellW, cellH, gap = 4) {
    const cols = Math.max(...rows.map((r) => r.length));
    const width = cols * cellW + (cols - 1) * gap;
    const height = rows.length * cellH + (rows.length - 1) * gap;
    const data = Buffer.alloc(width * height * 4, 255);
    rows.forEach((row, r) =>
        row.forEach((img, c) => {
            for (let y = 0; y < cellH; y++) {
                const y0 = Math.floor((y * img.height) / cellH), y1 = Math.max(y0 + 1, Math.floor(((y + 1) * img.height) / cellH));
                for (let x = 0; x < cellW; x++) {
                    const x0 = Math.floor((x * img.width) / cellW), x1 = Math.max(x0 + 1, Math.floor(((x + 1) * img.width) / cellW));
                    const sum = [0, 0, 0];
                    for (let sy = y0; sy < y1; sy++)
                        for (let sx = x0; sx < x1; sx++)
                            for (let k = 0; k < 3; k++) sum[k] += img.data[(sy * img.width + sx) * 4 + k];
                    const at = ((r * (cellH + gap) + y) * width + c * (cellW + gap) + x) * 4;
                    for (let k = 0; k < 3; k++) data[at + k] = Math.round(sum[k] / ((x1 - x0) * (y1 - y0)));
                }
            }
        }),
    );
    return { width, height, data };
}
