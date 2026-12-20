import { desktopSettings } from "./native-settings.mjs";
import { sitePattern } from "./route-channel.mjs";
"use strict";
const delay = document.getElementById("delay");
const status = document.getElementById("status");
chrome.storage.local.get("delayMs").then(data => {delay.value = data.delayMs ?? 25;}).catch(() => {status.textContent = "Settings unavailable.";});
document.getElementById("save").addEventListener("click", async () => {
    if (!delay.reportValidity() || !Number.isInteger(delay.valueAsNumber)) return;
    try { await chrome.storage.local.set({delayMs: delay.valueAsNumber}); status.textContent = "Saved."; }
    catch (_) { status.textContent = "Could not save settings."; }
});

const connectionStatus = document.getElementById("connection-status");
async function refreshConnection() {
    const result = await desktopSettings();
    connectionStatus.textContent = result.status === "connected" ?
        `Desktop connected; mode ${result.settings.animation.mode ?? "animated"}; delay ${result.settings.animation.delay_ms} ms. Desktop settings take priority. ${result.browserBound === true ? "Browser process verified." : "Browser process not verified; global routing may be unavailable."}` :
        result.status === "disconnected" ? "Desktop disconnected; standalone settings are active." :
        "Native host unavailable; standalone settings are active.";
}
document.getElementById("connection").addEventListener("click", refreshConnection);
refreshConnection();

const site = document.getElementById("site"), siteStatus = document.getElementById("site-status");
const ALL_WEB_ORIGINS = ["http://*/*", "https://*/*"];
async function listSites() {
    const permissions = await chrome.permissions.getAll();
    const all = await chrome.permissions.contains({origins: ALL_WEB_ORIGINS});
    document.getElementById("all-status").textContent = all ? "All HTTP/HTTPS websites permitted." : "All-site access is not granted; individual grants may apply.";
    document.getElementById("site-list").textContent = "Granted site patterns: " + ((permissions.origins || []).join(", ") || "None");
}
document.getElementById("grant").addEventListener("click", async () => {
    const pattern = sitePattern(site.value.trim());
    if (!pattern) { siteStatus.textContent = "Enter a valid HTTP or HTTPS site URL."; return; }
    try {
        const granted = await chrome.permissions.request({origins: [pattern]});
        siteStatus.textContent = granted ? `Granted: ${pattern}` : "Permission not granted.";
        await listSites();
    } catch (_) { siteStatus.textContent = "Permission request failed."; }
});
document.getElementById("revoke").addEventListener("click", async () => {
    const pattern = sitePattern(site.value.trim());
    if (!pattern) { siteStatus.textContent = "Enter a valid HTTP or HTTPS site URL."; return; }
    try {
        const removed = await chrome.permissions.remove({origins: [pattern]});
        siteStatus.textContent = removed ? `Revoked: ${pattern}` : "No matching grant removed.";
        await listSites();
    } catch (_) { siteStatus.textContent = "Could not remove permission."; }
});
void listSites().catch(() => { siteStatus.textContent = "Site permissions unavailable."; });

// Request broad optional permission only in response to an explicit user gesture.
document.getElementById("grant-all").addEventListener("click", async () => {
    try {
        const granted = await chrome.permissions.request({origins: ALL_WEB_ORIGINS});
        siteStatus.textContent = granted ? "All website access granted." : "Permission not granted.";
        await listSites();
    } catch (_) { siteStatus.textContent = "Permission request failed."; }
});
document.getElementById("revoke-all").addEventListener("click", async () => {
    try {
        const permissions = await chrome.permissions.getAll();
        const origins = permissions.origins || [];
        if (origins.length) await chrome.permissions.remove({origins});
        siteStatus.textContent = "Website grants removed; review the current permission list below.";
        await listSites();
    } catch (_) { siteStatus.textContent = "Could not remove website permissions."; }
});
