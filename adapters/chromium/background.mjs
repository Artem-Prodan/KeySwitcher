import { layouts } from "./layouts.mjs";
import { convertActiveField } from "./convert-field.mjs";
const busy = new Set();
const messages = {
    "verified-dom": "Field updated and verified locally.",
    "unsupported": "Unsupported or protected field.",
    "no-selection": "Select text first.",
    "unchanged": "Text is unchanged.",
    "cancelled": "The page cancelled the edit.",
    "changed": "Field or selection changed; cancelled.",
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
        const results = await chrome.scripting.executeScript({
            target: { tabId: id }, func: convertActiveField, args: [layouts[command]],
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
