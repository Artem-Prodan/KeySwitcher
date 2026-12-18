"use strict";
const fs = require("node:fs/promises");
const path = require("node:path");
const net = require("node:net");
const VERSION = 1;

function defaultEndpoint() {
    return process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, "KeySwitcher", "ipc-v1.json") : null;
}
function validDescriptor(value) {
    return value && value.version === VERSION && Number.isInteger(value.port) && value.port >= 1 && value.port <= 65535 &&
        typeof value.token === "string" && /^[a-f0-9]{64}$/.test(value.token);
}
function validSettings(value) {
    return value && value.version === VERSION && value.running === true &&
        Number.isInteger(value.animation?.delay_ms) && value.animation.delay_ms >= 0 && value.animation.delay_ms <= 150 &&
        typeof value.enabled?.en_to_ru === "boolean" && typeof value.enabled?.ru_to_en === "boolean";
}
function requestSettings(descriptor, timeout = 1000) {
    if (!validDescriptor(descriptor)) return Promise.resolve(null);
    return new Promise(resolve => {
        let done = false, chunks = Buffer.alloc(0);
        const socket = net.createConnection({host: "127.0.0.1", port: descriptor.port});
        const timer = setTimeout(() => finish(null), timeout);
        function finish(value) {
            if (done) return;
            done = true;
            clearTimeout(timer);
            socket.destroy();
            resolve(value);
        }
        socket.on("connect", () => socket.write(JSON.stringify({version: VERSION, token: descriptor.token, op: "settings"}) + "\n"));
        socket.on("data", chunk => {
            if (done) return;
            if (chunks.length + chunk.length > 1024) return finish(null);
            chunks = Buffer.concat([chunks, chunk]);
            const end = chunks.indexOf(10);
            if (end < 0) return;
            if (end !== chunks.length - 1) return finish(null);
            try {
                const value = JSON.parse(chunks.subarray(0, end).toString("utf8"));
                finish(validSettings(value) ? value : null);
            } catch (_) { finish(null); }
        });
        socket.on("error", () => finish(null));
        socket.on("end", () => finish(null));
        socket.on("close", () => finish(null));
    });
}
async function readDesktopSettings(file = defaultEndpoint()) {
    if (!file) return null;
    try {
        const data = await fs.readFile(file, "utf8");
        if (data.length > 1024) return null;
        return await requestSettings(JSON.parse(data));
    } catch (_) { return null; }
}
module.exports = {readDesktopSettings, requestSettings};
