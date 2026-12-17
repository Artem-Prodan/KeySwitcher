import { layouts } from "./layouts.mjs";
import { convertActiveField } from "./convert-field.mjs";
const busy = new Set();
const messages = {
    "verified-dom": "Field updated and verified locally.",
    "unsupported": "Unsupported or protected field.",
    "no-selection": "Select text first.",
    "unchanged": "Text is unchanged.",
    "cancelled": "The page cancelled the edit; inspect for partial conversion.",
    "changed": "Field or selection changed; inspect for partial conversion.",
    "unverified": "Edit not verified; inspect the field before retrying.",
    "error": "Operation unavailable or not verified; inspect the field.",
};

chrome.commands.onCommand.addListener(async (command, tab) => {
    if (!Object.hasOwn(layouts, command) || !Number.isInteger(tab?.id) || busy.has(tab.id)) return;
    const id = tab.id;
    busy.add(id);
    let status = "error";
    try {
        const [active] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        if (active?.id !== id) return;
        const {delayMs = 25} = await chrome.storage.local.get("delayMs");
        const results = await chrome.scripting.executeScript({
            target: { tabId: id }, func: convertActiveField, args: [layouts[command], delayMs],
        });
        status = results[0]?.result ?? "error";
    } catch (_) {
        // Never log page content or retry an uncertain edit.
    } finally {
        busy.delete(id);
        try {
            await chrome.action.setBadgeText({ tabId: id, text: status === "verified-dom" ? "OK" : "!" });
            await chrome.action.setTitle({ tabId: id, title: "KeySwitcher: " + (messages[status] || messages.error) });
        } catch (_) { /* Tab may have closed. */ }
    }
});
