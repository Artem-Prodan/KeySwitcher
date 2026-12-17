// This function is serialized into the active page. Keep it self-contained.
export async function convertActiveField(map, delay = 25) {
    const field = document.activeElement;
    const eligible = () => {
        if (!document.hasFocus() || !field || !field.isConnected || document.activeElement !== field) return false;
        if (!(field instanceof HTMLTextAreaElement) &&
            !(field instanceof HTMLInputElement && ["text", "search"].includes(field.type))) return false;
        if (field.readOnly || field.disabled || field.matches(":disabled") ||
            field.closest('[aria-readonly="true"], [aria-disabled="true"], [inert]')) return false;
        const sensitive = /(?:password|one-time-code|cc-|webauthn|secret|token|otp|pin-code)/i;
        if (sensitive.test([field.autocomplete, field.name, field.id].join(" "))) return false;
        if (field.form && field.form.querySelector('input[type="password"]')) return false;
        return true;
    };
    if (!eligible()) return "unsupported";
    const start = field.selectionStart;
    const end = field.selectionEnd;
    if (!Number.isInteger(start) || !Number.isInteger(end) || end <= start) return "no-selection";
    const value = field.value;
    if (end > value.length || start < 0 || end - start > 4096) return "unsupported";
    const splitsSurrogate = i => i > 0 && i < value.length &&
        /[\uD800-\uDBFF]/.test(value[i - 1]) && /[\uDC00-\uDFFF]/.test(value[i]);
    if (splitsSurrogate(start) || splitsSurrogate(end)) return "unsupported";
    const original = value.slice(start, end);
    const converted = Array.from(original, c => Object.hasOwn(map, c) ? map[c] : c).join("");
    if (converted === original) return "unchanged";
    if (converted.length !== original.length) return "unsupported";
    if (!Number.isInteger(delay) || delay < 0 || delay > 150) return "unsupported";
    let expected = value, a = start, b = end, interrupted = false;
    const interrupt = event => { if (event.isTrusted) interrupted = true; };
    const events = ["keydown", "pointerdown", "beforeinput", "input", "focusout"];
    for (const name of events) document.addEventListener(name, interrupt, true);
    const valid = () => !interrupted && eligible() && field.value === expected && field.selectionStart === a && field.selectionEnd === b;
    try {
        for (let i = 0; i < original.length; i++) {
            if (original[i] === converted[i]) continue;
            if (!valid()) return "changed";
            a = start+i; b = a+1;
            field.setSelectionRange(a,b);
            await new Promise(resolve => setTimeout(resolve, delay));
            if (!valid()) return "changed";
            if (!field.dispatchEvent(new InputEvent("beforeinput", {
                inputType: "insertReplacementText", data: converted[i], bubbles: true, cancelable: true, composed: true,
            }))) return "cancelled";
            if (!valid()) return "changed";
            field.setRangeText(converted[i], a, b, "select");
            expected = expected.slice(0,a) + converted[i] + expected.slice(b);
            field.dispatchEvent(new InputEvent("input", {
                inputType: "insertReplacementText", data: converted[i], bubbles: true, composed: true,
            }));
            await new Promise(resolve => setTimeout(resolve, 0));
            if (!valid()) return "unverified";
        }
        field.setSelectionRange(start,end);
        return eligible() && field.value === expected ? "verified-dom" : "unverified";
    } finally {
        for (const name of events) document.removeEventListener(name, interrupt, true);
    }
}
