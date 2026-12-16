"use strict";
const layouts = require("./layouts.json");

function convertText(text, direction) {
    if (!Object.hasOwn(layouts, direction)) throw new Error("Unsupported direction");
    const map = layouts[direction];
    return Array.from(text, char => Object.hasOwn(map, char) ? map[char] : char).join("");
}

async function convertSelection(vscode, direction) {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.isClosed || !["file", "untitled"].includes(editor.document.uri.scheme)) {
        return "No eligible editor.";
    }
    if (editor.selections.length !== 1 || editor.selection.isEmpty) return "Select one text range.";
    const document = editor.document;
    const selection = editor.selection;
    const version = document.version;
    const original = document.getText(selection);
    if (!original || original.length > 4096) return "Selection exceeds limits or is empty.";
    const converted = convertText(original, direction);
    if (converted === original) return "Text is unchanged.";
    if (converted.length !== original.length) return "Unexpected conversion length; cancelled.";
    if (vscode.window.activeTextEditor !== editor || document.isClosed || document.version !== version ||
            editor.selections.length !== 1 || !editor.selection.isEqual(selection) ||
            document.getText(selection) !== original) return "Editor or selection changed; cancelled.";

    // One editor-owned edit transaction, with one undo step. No synthetic keys.
    const applied = await editor.edit(builder => builder.replace(selection, converted), {
        undoStopBefore: true, undoStopAfter: true,
    });
    if (!applied) return "Editor rejected the edit.";
    if (document.isClosed || document.getText(selection) !== converted) {
        return "Edit submitted but verification failed; inspect the document.";
    }
    return "Selection converted and verified.";
}
module.exports = { convertText, convertSelection };
