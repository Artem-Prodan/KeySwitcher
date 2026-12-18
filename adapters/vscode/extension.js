"use strict";
const vscode = require("vscode");
const { convertSelection } = require("./conversion");
const { readDesktopSettings } = require("./ipc");
let busy = false;

function activate(context) {
    const desktopSettings = () => vscode.env.remoteName ? Promise.resolve(null) : readDesktopSettings();
    context.subscriptions.push(vscode.commands.registerCommand("keyswitcher.connectionStatus", async () => {
        const shared = await desktopSettings();
        vscode.window.showInformationMessage(shared
            ? `KeySwitcher: Desktop connected; delay ${shared.animation.delay_ms} ms.`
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
                const result = await vscode.window.withProgress({location: vscode.ProgressLocation.Notification, title: "KeySwitcher", cancellable: true}, (_, token) => convertSelection(vscode, direction, delay, token));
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
