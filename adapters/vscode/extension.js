"use strict";
const vscode = require("vscode");
const { convertSelection } = require("./conversion");
const { readDesktopSettings, routeRequest } = require("./ipc");
const { randomBytes } = require("node:crypto");
let busy = false;

function activate(context) {
    const desktopSettings = () => vscode.env.remoteName ? Promise.resolve(null) : readDesktopSettings();
    const client = randomBytes(16).toString("hex");
    let disposed = false, polling = false, timer;
    const snapshot = () => {
        const editor = vscode.window.activeTextEditor;
        if (!vscode.window.state.focused || !editor || editor.document.isClosed ||
            !["file", "untitled"].includes(editor.document.uri.scheme) || editor.selections.length !== 1 || editor.selection.isEmpty) return null;
        return {editor, version: editor.document.version, selection: editor.selection};
    };
    const same = state => !disposed && vscode.window.state.focused && vscode.window.activeTextEditor === state.editor &&
        !state.editor.document.isClosed && state.editor.document.version === state.version &&
        state.editor.selections.length === 1 && state.editor.selection.isEqual(state.selection);
    async function poll() {
        if (disposed || polling || busy || vscode.env.remoteName) return;
        const state = snapshot();
        if (!state) return;
        polling = true;
        let command = null, result = "stopped";
        try {
            const reply = await routeRequest("route_poll", client);
            if (reply?.status !== "command") return;
            command = reply.command;
            if (busy || !same(state)) return;
            busy = true;
            try {
                const guard = async () => !disposed && (await routeRequest("route_guard", client, command.id))?.status === "allowed";
                if (!await guard() || !same(state)) return;
                const outcome = await vscode.window.withProgress({location: vscode.ProgressLocation.Notification, title: "KeySwitcher", cancellable: true}, async (_, token) => {
                    if (!same(state)) return "Stopped before editing.";
                    return convertSelection(vscode, command.direction, command.delay_ms, token, guard, command.mode ?? "animated");
                });
                result = outcome === "Selection converted and verified." ? "verified" : "stopped";
                vscode.window.setStatusBarMessage(`KeySwitcher (Global): ${outcome}`, 4000);
            } finally { busy = false; }
        } catch (_) {
            vscode.window.showWarningMessage("KeySwitcher: global conversion stopped; inspect the document.");
        } finally {
            if (command) await routeRequest("route_finish", client, command.id, result);
            polling = false;
        }
    }
    if (!vscode.env.remoteName) timer = setInterval(() => { void poll(); }, 100);
    context.subscriptions.push({dispose() { disposed = true; clearInterval(timer); }});
    context.subscriptions.push(vscode.commands.registerCommand("keyswitcher.connectionStatus", async () => {
        const shared = await desktopSettings();
        vscode.window.showInformationMessage(shared
            ? `KeySwitcher: Desktop connected; mode ${shared.animation.mode ?? "animated"}; delay ${shared.animation.delay_ms} ms.`
            : "KeySwitcher: Desktop disconnected; standalone settings are active.");
    }));
    for (const [command, direction] of [
        ["keyswitcher.enToRu", "en_to_ru"],
        ["keyswitcher.ruToEn", "ru_to_en"],
    ]) {
        context.subscriptions.push(vscode.commands.registerCommand(command, async () => {
            if (busy) return;
            busy = true;
            try {
                // Do not redirect a command to a new editor while waiting for IPC.
                const editor = vscode.window.activeTextEditor;
                if (!editor || editor.selections.length !== 1 || editor.selection.isEmpty) return;
                const version = editor.document.version, selection = editor.selection;
                const shared = await desktopSettings();
                if (!vscode.window.state.focused || vscode.window.activeTextEditor !== editor || editor.document.isClosed ||
                    editor.document.version !== version || editor.selections.length !== 1 || !editor.selection.isEqual(selection)) return;
                if (shared && !shared.enabled[direction]) {
                    vscode.window.setStatusBarMessage("KeySwitcher: Direction disabled in Desktop settings.", 4000);
                    return;
                }
                const delay = shared ? shared.animation.delay_ms : vscode.workspace.getConfiguration("keyswitcher").get("animationDelayMs", 25);
                const mode = shared ? "Desktop" : "Standalone";
                const conversionMode = shared ? (shared.animation.mode ?? "animated") : "animated";
                const result = await vscode.window.withProgress({location: vscode.ProgressLocation.Notification, title: "KeySwitcher", cancellable: true}, (_, token) => convertSelection(vscode, direction, delay, token, null, conversionMode));
                vscode.window.setStatusBarMessage(`KeySwitcher (${mode}): ${result}`, 4000);
            } catch (_) {
                vscode.window.showWarningMessage("KeySwitcher: operation could not be verified. Inspect the document; do not retry automatically.");
            } finally {
                busy = false;
            }
        }));
    }
}
module.exports = { activate };
