"use strict";
const vscode = require("vscode");
const { convertSelection } = require("./conversion");
let busy = false;

function activate(context) {
    for (const [command, direction] of [
        ["keyswitcher.enToRu", "en_to_ru"],
        ["keyswitcher.ruToEn", "ru_to_en"],
    ]) {
        context.subscriptions.push(vscode.commands.registerCommand(command, async () => {
            if (busy) return;
            busy = true;
            try {
                const delay = vscode.workspace.getConfiguration("keyswitcher").get("animationDelayMs", 25);
                const result = await vscode.window.withProgress({location: vscode.ProgressLocation.Notification, title: "KeySwitcher", cancellable: true}, (_, token) => convertSelection(vscode, direction, delay, token));
                vscode.window.setStatusBarMessage(`KeySwitcher: ${result}`, 4000);
            } catch (_) {
                vscode.window.showWarningMessage("KeySwitcher: operation could not be verified. Inspect the document; do not retry automatically.");
            } finally {
                busy = false;
            }
        }));
    }
}
module.exports = { activate };
