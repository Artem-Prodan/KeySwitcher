import { desktopSettings } from "./native-settings.mjs";
import { NativeRouteChannel, sitePattern } from "./route-channel.mjs";
import { layouts } from "./layouts.mjs";
import { convertActiveField } from "./convert-field.mjs";
const busy = new Set();
const messages = {
    "verified-dom": "Field updated and verified locally.",
    "instant-unsupported": "Instant conversion is not yet supported for this field; select Animated mode.",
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
        const mode = desktop.status === "connected" ? (desktop.settings.animation.mode ?? "animated") : "animated";
        const [current] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        const window = await chrome.windows.get(current?.windowId ?? active.windowId);
        if (current?.id !== id || !window.focused) {status = "changed"; return;}
        const results = await chrome.scripting.executeScript({
            target: { tabId: id }, func: convertActiveField, args: [layouts[command], delayMs, null, mode],
        });
        status = results[0]?.result ?? "error";
    } catch (_) {
        // Never log page content or retry an uncertain edit.
    } finally {
        busy.delete(id);
        await reportStatus(id, status);
    }
});

async function reportStatus(id, status) {
        try {
            await chrome.action.setBadgeText({ tabId: id, text: status === "verified-dom" ? "OK" : "!" });
            const diagnostic = typeof status === "string" && /^unverified:(?:command|interrupted|focus-or-eligibility|text|structure(?:-tree|-content|-class|-data(?:\[[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)(?:;[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)){0,3}\])?|-style|-attributes)?|caret)(?:,(?:command|interrupted|focus-or-eligibility|text|structure(?:-tree|-content|-class|-data(?:\[[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)(?:;[a-z][a-z0-9-]{0,31}\.data-[a-z0-9_-]{1,48}\.(?:added|removed|changed)){0,3}\])?|-style|-attributes)?|caret))*$/.test(status);
            const changedDiagnostic = typeof status === "string" && /^changed:(?:before-select|before-write)-(?:interrupted|focus-or-eligibility|text|structure|selection|guard|range)$/.test(status);
            const message = changedDiagnostic ? "Conversion stopped (" + status.slice(8) + "); inspect the field before retrying." : diagnostic ? "Edit not verified (" + status.slice(11) + "); inspect the field before retrying." : (messages[status] || messages.error);
            await chrome.action.setTitle({ tabId: id, title: "KeySwitcher: " + message });
        } catch (_) { /* Tab may have closed. */ }
}

const channel = new NativeRouteChannel();
let activeRoute = null, routePolling = false, routeTimer = null;

async function eligibleTab() {
    const [tab] = await chrome.tabs.query({active: true, lastFocusedWindow: true});
    if (!Number.isInteger(tab?.id) || !Number.isInteger(tab.windowId) || tab.pendingUrl || tab.incognito) return null;
    const window = await chrome.windows.get(tab.windowId);
    const pattern = sitePattern(tab.url);
    if (!window.focused || !pattern || !await chrome.permissions.contains({origins: [pattern]})) return null;
    return {id: tab.id, windowId: tab.windowId, url: tab.url, pattern};
}
const sameTab = (a,b) => !!a && !!b && a.id === b.id && a.windowId === b.windowId && a.url === b.url;

// Only the isolated top-frame script launched for this ticket can ask for guards.
chrome.runtime.onMessage.addListener((message, sender, respond) => {
    const route = activeRoute;
    if (!route || message?.type !== "keyswitcher-route-guard" || message.id !== route.command.id ||
        Object.keys(message).length !== 2 || sender.id !== chrome.runtime.id || sender.tab?.id !== route.tab.id ||
        sender.frameId !== 0 || sender.url !== route.tab.url || typeof sender.documentId !== "string") return false;
    if (route.documentId && route.documentId !== sender.documentId) { respond({allowed:false}); return false; }
    route.documentId = sender.documentId;
    (async () => {
        let allowed = false;
        try {
            if (activeRoute === route && sameTab(route.tab, await eligibleTab())) {
                const reply = await channel.request("route_guard", route.command.id);
                allowed = activeRoute === route && reply?.status === "allowed";
            }
        } catch (_) {}
        respond({allowed});
    })();
    return true;
});

async function pollRoute() {
    if (routePolling || activeRoute) return;
    routePolling = true;
    let command = null, target = null, status = "changed", locked = false;
    try {
        target = await eligibleTab();
        if (!target || busy.has(target.id)) return;
        const reply = await channel.request("route_poll");
        if (reply?.status !== "command") return;
        command = reply.command;
        if (busy.has(target.id) || !sameTab(target, await eligibleTab())) return;
        busy.add(target.id); locked = true;
        activeRoute = {command, tab: target, documentId: null};
        if ((await channel.request("route_guard", command.id))?.status !== "allowed" || !sameTab(target, await eligibleTab())) return;
        const result = await chrome.scripting.executeScript({
            target: {tabId: target.id, frameIds: [0]}, func: convertActiveField,
            args: [layouts[command.direction], command.delay_ms, command.id, command.mode ?? "animated"],
        });
        status = result[0]?.result ?? "error";
    } catch (_) { status = "error"; }
    finally {
        if (command) {
            activeRoute = null;
            await channel.request("route_finish", command.id, status === "verified-dom" ? "verified" : "stopped");
            if (target) await reportStatus(target.id, status);
        }
        if (locked) busy.delete(target.id);
        routePolling = false;
    }
}

// Keep the worker alive through the registered native port, not through broad page access.
// Wake on normal browser events as well, so registration/restart failures recover.
async function startRouting() {
    if (routeTimer !== null) return;
    routeTimer = setInterval(() => { void pollRoute(); }, 200);
    void pollRoute();
}
chrome.runtime.onStartup.addListener(startRouting);
chrome.runtime.onInstalled.addListener(startRouting);
chrome.tabs.onActivated.addListener(startRouting);
chrome.tabs.onUpdated.addListener((_id, change) => { if (change.status === "complete") void startRouting(); });
chrome.windows.onFocusChanged.addListener(startRouting);
chrome.permissions.onAdded.addListener(startRouting);
chrome.permissions.onRemoved.addListener(startRouting);
void startRouting();

// Export the orchestration entry point for isolated service-worker tests.
export { pollRoute };
