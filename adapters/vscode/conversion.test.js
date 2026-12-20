"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { convertText, convertSelection } = require("./conversion");
const layouts = require("./layouts.json");

function fixture(text, start, end, accept = true) {
    let value = text;
    class Selection { constructor(start,end) { Object.assign(this,{start,end,isEmpty:start===end}); } isEqual(other) {return this.start===other.start && this.end===other.end;} }
    const selection = new Selection(start,end);
    const document = { uri: {scheme: "file"}, version: 1, isClosed: false, getText(range) { return range ? value.slice(range.start, range.end) : value; }, offsetAt(p){return p;}, positionAt(p){return p;} };
    let calls = 0;
    const editor = { document, selection, get selections(){return this.extra || [this.selection];}, revealRange(){}, async edit(callback, options) {
        calls++;
        assert.deepEqual(options, {undoStopBefore: true, undoStopAfter: true});
        let pending;
        callback({ replace(range, replacement) { pending = {range, replacement}; }});
        if (!accept) return false;
        value = value.slice(0, pending.range.start) + pending.replacement + value.slice(pending.range.end);
        document.version++;
        return true;
    }};
    return { vscode: {Selection,window: {activeTextEditor: editor,state:{focused:true}}}, editor, value: () => value, calls: () => calls };
}

test("all physical layout keys round trip", () => {
    const en = Object.keys(layouts.en_to_ru).join("");
    const ru = Object.keys(layouts.ru_to_en).join("");
    assert.equal(en.length, 94);
    assert.equal(ru.length, 94);
    assert.equal(convertText(convertText(en, "en_to_ru"), "ru_to_en"), en);
    assert.equal(convertText(convertText(ru, "ru_to_en"), "en_to_ru"), ru);
});
test("multiline conversion preserves surrounding text and emoji", async () => {
    const input = "START\r\nghbdtn 😊\r\n\r\nvbh\r\nEND";
    const selected = "ghbdtn 😊\r\n\r\nvbh";
    const f = fixture(input, 7, 7 + selected.length);
    assert.equal(await convertSelection(f.vscode, "en_to_ru"), "Selection converted and verified.");
    assert.equal(f.value(), "START\r\nпривет 😊\r\n\r\nмир\r\nEND");
    assert.equal(f.calls(), 9);
    assert.equal(await convertSelection(f.vscode, "ru_to_en"), "Selection converted and verified.");
    assert.equal(f.value(), input);
});
test("empty selection is not edited", async () => {
    const f = fixture("ghbdtn", 2, 2);
    assert.equal(await convertSelection(f.vscode, "en_to_ru"), "Select one text range.");
    assert.equal(f.calls(), 0);
});
test("rejected edit does not retry", async () => {
    const f = fixture("ghbdtn", 0, 6, false);
    assert.equal(await convertSelection(f.vscode, "en_to_ru"), "Stopped after 0 verified characters; inspect the document.");
    assert.equal(f.calls(), 1);
    assert.equal(f.value(), "ghbdtn");
});
test("multiple selections and unsupported documents are not edited", async () => {
    const f = fixture("ghbdtn", 0, 6);
    f.editor.extra = [f.editor.selection,f.editor.selection];
    assert.equal(await convertSelection(f.vscode, "en_to_ru"), "Select one text range.");
    delete f.editor.extra;
    f.editor.document.uri.scheme = "vscode-remote";
    assert.equal(await convertSelection(f.vscode, "en_to_ru"), "No eligible editor.");
    assert.equal(f.calls(), 0);
});

test("cancelled operation does not edit", async () => {
    const f = fixture("ghbdtn", 0, 6);
    await convertSelection(f.vscode, "en_to_ru", 0, {isCancellationRequested:true});
    assert.equal(f.calls(), 0);
});
test("focus change during animation prevents edit", async () => {
    const f = fixture("ghbdtn", 0, 6);
    const pending = convertSelection(f.vscode, "en_to_ru", 10);
    f.vscode.window.state.focused = false;
    await pending;
    assert.equal(f.calls(), 0);
});

test("routed edit is cancelled before first character if Desktop revokes permission", async () => {
    const f = fixture("ghbdtn", 0, 6);
    await convertSelection(f.vscode, "en_to_ru", 0, {isCancellationRequested:false}, async () => false);
    assert.equal(f.value(), "ghbdtn");
    assert.equal(f.calls(), 0);
});
test("routed edit stops after one verified character on guard revocation", async () => {
    const f = fixture("ghbdtn", 0, 6);
    let guards = 0;
    await convertSelection(f.vscode, "en_to_ru", 0, {isCancellationRequested:false}, async () => ++guards <= 2);
    assert.equal(f.value(), "пhbdtn");
    assert.equal(f.calls(), 1);
});

// The fast path must still yield and detect intervening focus changes.
test("zero delay yields before editing and checks focus again", async () => {
    const f = fixture("ghbdtn", 0, 6);
    const pending = convertSelection(f.vscode, "en_to_ru", 0);
    f.vscode.window.state.focused = false;
    await pending;
    assert.equal(f.calls(), 0);
    assert.equal(f.value(), "ghbdtn");
});

test("zero delay preserves per-character editing and final verification", async () => {
    const f = fixture("ghbdtn", 0, 6);
    assert.equal(await convertSelection(f.vscode, "en_to_ru", 0), "Selection converted and verified.");
    assert.equal(f.calls(), 6);
    assert.equal(f.value(), "привет");
});

test("instant converts multiline selection in one edit, ignoring delay", async () => {
    const original = "A ghbdtn 😊\r\nvbh Z";
    const f = fixture(original, 2, original.length-2);
    assert.equal(await convertSelection(f.vscode, "en_to_ru", 150, {isCancellationRequested:false}, null, "instant"), "Selection converted and verified.");
    assert.equal(f.value(), "A привет 😊\r\nмир Z");
    assert.equal(f.calls(), 1);
    assert.equal(await convertSelection(f.vscode, "ru_to_en", 150, {isCancellationRequested:false}, null, "instant"), "Selection converted and verified.");
    assert.equal(f.value(), original);
    assert.equal(f.calls(), 2);
});
test("instant revoked guard never edits", async () => {
    const f = fixture("ghbdtn", 0, 6);
    await convertSelection(f.vscode, "en_to_ru", 0, {isCancellationRequested:false}, async () => false, "instant");
    assert.equal(f.calls(), 0);
});
test("instant rejected edit is never retried", async () => {
    const f = fixture("ghbdtn", 0, 6, false);
    await convertSelection(f.vscode, "en_to_ru", 0, {isCancellationRequested:false}, null, "instant");
    assert.equal(f.calls(), 1);
    assert.equal(f.value(), "ghbdtn");
});