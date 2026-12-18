import { desktopSettings } from "./native-settings.mjs";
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
    "direction-disabled": "Direction disabled in Desktop settings.",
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
        const local = await chrome.storage.local.get("delayMs");
        const desktop = await desktopSettings();
        if (desktop.status === "connected" && !desktop.settings.enabled[command]) {
            status = "direction-disabled"; return;
        }
        const delayMs = desktop.status === "connected" ? desktop.settings.animation.delay_ms : (local.delayMs ?? 25);
        const [current] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        const window = await chrome.windows.get(current?.windowId ?? active.windowId);
        if (current?.id !== id || !window.focused) {status = "changed"; return;}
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
            const diagnostic = typeof status === "string" && /^unverified:(?:command|interrupted|focus-or-eligibility|text|structure(?:-tree|-content|-class|-data(?:\[[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)(?:;[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)){0,3}\])?|-style|-attributes)?|caret)(?:,(?:command|interrupted|focus-or-eligibility|text|structure(?:-tree|-content|-class|-data(?:\[[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)(?:;[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)){0,3}\])?|-style|-attributes)?|caret))*$/.test(status);
            const message = diagnostic ? "Edit not verified (" + status.slice(11) + "); inspect the field before retrying." : (messages[status] || messages.error);
            await chrome.action.setTitle({ tabId: id, title: "KeySwitcher: " + message });
        } catch (_) { /* Tab may have closed. */ }
    }
});
