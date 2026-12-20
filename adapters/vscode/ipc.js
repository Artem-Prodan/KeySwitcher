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
        ["animated", "instant"].includes(value.animation?.mode === undefined ? "animated" : value.animation.mode) &&
        typeof value.enabled?.en_to_ru === "boolean" && typeof value.enabled?.ru_to_en === "boolean";
}
function request(descriptor, fields, validate, timeout = 1000) {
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
        socket.on("connect", () => socket.write(JSON.stringify({version: VERSION, token: descriptor.token, ...fields}) + "\n"));
        socket.on("data", chunk => {
            if (done) return;
            if (chunks.length + chunk.length > 1024) return finish(null);
            chunks = Buffer.concat([chunks, chunk]);
            const end = chunks.indexOf(10);
            if (end < 0) return;
            if (end !== chunks.length - 1) return finish(null);
            try {
                const value = JSON.parse(chunks.subarray(0, end).toString("utf8"));
                finish(validate(value) ? value : null);
            } catch (_) { finish(null); }
        });
        socket.on("error", () => finish(null));
        socket.on("end", () => finish(null));
        socket.on("close", () => finish(null));
    });
}
function requestSettings(descriptor, timeout = 1000) {
    return request(descriptor, {op: "settings"}, validSettings, timeout);
}
async function readDesktopSettings(file = defaultEndpoint()) {
    if (!file) return null;
    try {
        const data = await fs.readFile(file, "utf8");
        if (data.length > 1024) return null;
        return await requestSettings(JSON.parse(data));
    } catch (_) { return null; }
}
const validId = value => typeof value === "string" && /^[a-f0-9]{32}$/.test(value);
function validRouteResponse(value, op) {
    if (!value || value.version !== 1) return false;
    if (op === "route_poll" && value.status === "command") {
        const c = value.command;
        return c && validId(c.id) && ["en_to_ru", "ru_to_en"].includes(c.direction) &&
            Number.isInteger(c.delay_ms) && c.delay_ms >= 0 && c.delay_ms <= 150 &&
            ["animated", "instant"].includes(c.mode === undefined ? "animated" : c.mode);
    }
    return ({route_poll: ["idle"], route_guard: ["allowed", "cancelled"], route_finish: ["finished", "ignored"]}[op] || []).includes(value.status);
}
async function routeRequest(op, client, id, result, file = defaultEndpoint()) {
    if (!file || !validId(client) || !["route_poll", "route_guard", "route_finish"].includes(op)) return null;
    const fields = {op, family: "vscode", client};
    if (op !== "route_poll") {
        if (!validId(id)) return null;
        fields.id = id;
    }
    if (op === "route_finish") {
        if (!["verified", "stopped"].includes(result)) return null;
        fields.result = result;
    }
    try {
        const data = await fs.readFile(file, "utf8");
        if (data.length > 1024) return null;
        return await request(JSON.parse(data), fields, value => validRouteResponse(value, op));
    } catch (_) { return null; }
}
module.exports = {readDesktopSettings, requestSettings, routeRequest, validRouteResponse};
