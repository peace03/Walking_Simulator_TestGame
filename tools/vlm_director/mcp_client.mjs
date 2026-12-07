// yunreal_player --mcp 에 붙는 최소 JSON-RPC 2.0 stdio 클라이언트.
import { spawn } from "node:child_process";

export class McpClient {
    /** @param {(line: string) => void} onLog  JSON-RPC 이외의 출력(엔진 로그) */
    constructor(command, args, { cwd, env, onLog = () => {}, timeoutMs = 600000 } = {}) {
        this.pending = new Map();
        this.nextId = 1;
        this.timeoutMs = timeoutMs;
        this.child = spawn(command, args, { cwd, env, stdio: ["pipe", "pipe", "pipe"], windowsHide: true });
        const lines = (stream, handle) => {
            let buffer = "";
            stream.setEncoding("utf8");
            stream.on("data", (chunk) => {
                const parts = (buffer + chunk).split("\n");
                buffer = parts.pop();
                parts.forEach((p) => handle(p.replace(/\r$/, "")));
            });
            stream.on("end", () => buffer && handle(buffer));
        };
        lines(this.child.stdout, (line) => {
            let msg;
            try {
                msg = line.startsWith("{") ? JSON.parse(line) : undefined;
            } catch {
                msg = undefined;
            }
            const waiter = msg?.jsonrpc === "2.0" ? this.pending.get(msg.id) : undefined;
            if (!waiter) return onLog(line);
            this.pending.delete(msg.id);
            clearTimeout(waiter.timer);
            if (msg.error) waiter.reject(new Error(`${waiter.what}: ${msg.error.message}`));
            else waiter.resolve(msg.result);
        });
        lines(this.child.stderr, onLog);
        this.exited = new Promise((resolve) => {
            const fail = (why) => {
                for (const w of this.pending.values()) {
                    clearTimeout(w.timer);
                    w.reject(new Error(`${w.what}: ${why}`));
                }
                this.pending.clear();
            };
            this.child.on("error", (e) => {
                fail(e.message);
                resolve(-1);
            });
            this.child.on("close", (code) => {
                fail(`yunreal_player 종료 (exit ${code})`);
                resolve(code);
            });
        });
    }

    request(method, params, what = method) {
        const id = this.nextId++;
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                this.pending.delete(id);
                reject(new Error(`${what}: ${this.timeoutMs}ms 안에 응답 없음`));
            }, this.timeoutMs);
            this.pending.set(id, { resolve, reject, timer, what });
            this.child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
        });
    }

    /** tools/call 후 text 콘텐츠를 JSON으로 돌려준다. 도구 오류는 예외. */
    async call(name, args = {}) {
        const result = await this.request("tools/call", { name, arguments: args }, name);
        const text = result?.content?.[0]?.text ?? "";
        if (result?.isError) throw new Error(`${name}: ${text}`);
        return JSON.parse(text);
    }

    async close() {
        this.child.stdin.end();
        const timer = setTimeout(() => this.child.kill(), 30000);
        const code = await this.exited;
        clearTimeout(timer);
        return code;
    }
}
