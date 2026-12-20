import { HOST } from "./native-settings.mjs";
const idPattern = /^[a-f0-9]{32}$/;
export const newClientId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, "0")).join("");

export function sitePattern(value) {
    try {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || !url.hostname || url.hostname.includes("*")) return null;
        return `${url.protocol}//${url.hostname}/*`;
    } catch (_) { return null; }
}

export function validRouteReply(value, op) {
    if (!value || value.version !== 1) return false;
    if (value.status === "unavailable") return true;
    if (op === "route_poll" && value.status === "command") {
        const c = value.command;
        return c && typeof c.id === "string" && idPattern.test(c.id) && ["en_to_ru", "ru_to_en"].includes(c.direction) &&
            Number.isInteger(c.delay_ms) && c.delay_ms >= 0 && c.delay_ms <= 150 &&
            ["animated", "instant"].includes(c.mode === undefined ? "animated" : c.mode);
    }
    return ({route_poll: ["idle"], route_guard: ["allowed", "cancelled"], route_finish: ["finished", "ignored"]}[op] || []).includes(value.status);
}

// A persistent native port avoids launching a Python process for each character.
// Exactly one request may be outstanding; uncertain replies are never retried.
export class NativeRouteChannel {
    constructor(runtime = chrome.runtime, client = newClientId()) {
        this.runtime = runtime;
        this.client = client;
        this.port = null;
        this.pending = null;
        this.retryAt = 0;
    }
    open() {
        if (this.port) return true;
        if (Date.now() < this.retryAt) return false;
        try {
            const port = this.runtime.connectNative(HOST);
            this.port = port;
            port.onMessage.addListener(value => {
                if (this.port !== port || !this.pending) return;
                const p = this.pending;
                if (!validRouteReply(value, p.op)) { this.close(); return; }
                this.pending = null;
                clearTimeout(p.timer);
                p.resolve(value.status === "unavailable" ? null : value);
            });
            port.onDisconnect.addListener(() => {
                // Reading lastError prevents Chrome from reporting an unchecked error.
                void this.runtime.lastError;
                if (this.port === port) this.close(false);
            });
            return true;
        } catch (_) { this.close(); return false; }
    }
    close(disconnect = true) {
        const port = this.port, p = this.pending;
        this.retryAt = Date.now() + 1000;
        this.port = null; this.pending = null;
        if (p) { clearTimeout(p.timer); p.resolve(null); }
        if (port && disconnect) { try { port.disconnect(); } catch (_) {} }
    }
    request(op, id, result) {
        if (this.pending || !["route_poll", "route_guard", "route_finish"].includes(op) || !idPattern.test(this.client)) return Promise.resolve(null);
        const message = {version: 1, op, client: this.client};
        if (op !== "route_poll") {
            if (typeof id !== "string" || !idPattern.test(id)) return Promise.resolve(null);
            message.id = id;
        }
        if (op === "route_finish") {
            if (!["verified", "stopped"].includes(result)) return Promise.resolve(null);
            message.result = result;
        }
        if (!this.open()) return Promise.resolve(null);
        return new Promise(resolve => {
            this.pending = {op, resolve, timer: setTimeout(() => this.close(), 2500)};
            try { this.port.postMessage(message); } catch (_) { this.close(); }
        });
    }
}
