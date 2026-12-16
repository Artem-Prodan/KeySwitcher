// This function is serialized into the active page. Keep it self-contained.
export async function convertActiveField(map) {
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
    const expected = value.slice(0, start) + converted + value.slice(end);

    // Respect application cancellation. Synthetic events are not trusted input;
    // this adapter is limited to ordinary input/textarea elements.
    if (!field.dispatchEvent(new InputEvent("beforeinput", {
        inputType: "insertReplacementText", data: converted, bubbles: true, cancelable: true, composed: true,
    }))) return "cancelled";
    if (!eligible() || field.value !== value || field.selectionStart !== start || field.selectionEnd !== end) return "changed";
    field.setRangeText(converted, start, end, "select");
    field.dispatchEvent(new InputEvent("input", {
        inputType: "insertReplacementText", data: converted, bubbles: true, composed: true,
    }));
    await new Promise(resolve => setTimeout(resolve, 0));
    return eligible() && field.value === expected ? "verified-dom" : "unverified";
}
