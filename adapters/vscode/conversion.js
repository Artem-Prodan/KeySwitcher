"use strict";
const layouts = require("./layouts.json");
// Zero delay still yields to the extension host without a timer wait.
const pause = ms => new Promise(resolve => ms === 0 ? setImmediate(resolve) : setTimeout(resolve, ms));
function convertText(text, direction) {
    if (!Object.hasOwn(layouts, direction)) throw new Error("Unsupported direction");
    const map = layouts[direction];
    return Array.from(text, char => Object.hasOwn(map, char) ? map[char] : char).join("");
}
async function convertSelection(vscode, direction, delay = 25, token = {isCancellationRequested: false}, routeGuard = null, mode = "animated") {
    if (!["animated", "instant"].includes(mode)) throw new Error("Invalid conversion mode");
    if (!Number.isInteger(delay) || delay < 0 || delay > 150) throw new Error("Invalid animation delay");
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.isClosed || !["file", "untitled"].includes(editor.document.uri.scheme)) return "No eligible editor.";
    if (editor.selections.length !== 1 || editor.selection.isEmpty) return "Select one text range.";
    const doc = editor.document, originalSelection = editor.selection;
    const original = doc.getText(originalSelection), converted = convertText(original, direction);
    if (!original || original.length > 4096 || converted.length !== original.length) return "Unsupported selection.";
    if (original === converted) return "Text is unchanged.";
    const base = doc.offsetAt(originalSelection.start);
    const steps = [];
    for (let i=0; i<original.length; i++) if (original[i] !== converted[i]) steps.push(i);
    let version = doc.version, expected = doc.getText(), selection = originalSelection, completed = 0;
    const valid = () => !token.isCancellationRequested && vscode.window.state.focused && vscode.window.activeTextEditor === editor && !doc.isClosed && doc.version === version && editor.selections.length === 1 && editor.selection.isEqual(selection);
    const stopped = () => `Stopped after ${completed} verified characters; inspect the document.`;
    if (!valid()) return stopped();
    if (mode === "instant") {
        if ((routeGuard && !await routeGuard()) || !valid() || doc.getText(originalSelection) !== original) return stopped();
        const applied = await editor.edit(builder => builder.replace(originalSelection, converted), {undoStopBefore: true, undoStopAfter: true});
        if (!applied) return stopped();
        expected = expected.slice(0,base) + converted + expected.slice(base+original.length);
        if (doc.version !== version+1 || doc.getText() !== expected) return "Edit not verified; inspect the document.";
        version = doc.version;
        completed = steps.length;
        const actual = editor.selection, end = originalSelection.end;
        if (editor.selections.length !== 1 || (!actual.isEqual(originalSelection) && !actual.isEqual(new vscode.Selection(end,end)))) return stopped();
        selection = actual;
        if (!valid() || (routeGuard && !await routeGuard()) || !valid()) return stopped();
        editor.selection = originalSelection;
        return "Selection converted and verified.";
    }
    for (const i of steps) {
        if (!valid() || (routeGuard && !await routeGuard()) || !valid()) return stopped();
        const start = doc.positionAt(base+i), end = doc.positionAt(base+i+1);
        selection = new vscode.Selection(start, end);
        editor.selection = selection;
        editor.revealRange(selection);
        await pause(delay);
        if (!valid() || (routeGuard && !await routeGuard()) || !valid() || doc.getText(selection) !== original[i]) return stopped();
        const applied = await editor.edit(builder => builder.replace(selection, converted[i]), {undoStopBefore: true, undoStopAfter: true});
        if (!applied) return stopped();
        expected = expected.slice(0,base+i) + converted[i] + expected.slice(base+i+1);
        if (doc.version !== version+1 || doc.getText() !== expected) return "Edit not verified; inspect the document.";
        version = doc.version;
        completed++;
        // VS Code may collapse the selection after an edit. Accept only the edited range or its end.
        const actual = editor.selection;
        if (editor.selections.length !== 1 || (!actual.isEqual(selection) && !actual.isEqual(new vscode.Selection(end,end)))) return stopped();
        selection = actual;
        if (!valid()) return stopped();
    }
    if (!valid() || (routeGuard && !await routeGuard()) || !valid()) return stopped();
    editor.selection = originalSelection;
    return "Selection converted and verified.";
}
module.exports = { convertText, convertSelection };
