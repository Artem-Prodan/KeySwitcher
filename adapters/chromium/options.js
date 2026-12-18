import { desktopSettings } from "./native-settings.mjs";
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
        `Desktop connected; delay ${result.settings.animation.delay_ms} ms. Desktop settings take priority.` :
        result.status === "disconnected" ? "Desktop disconnected; standalone settings are active." :
        "Native host unavailable; standalone settings are active.";
}
document.getElementById("connection").addEventListener("click", refreshConnection);
refreshConnection();
