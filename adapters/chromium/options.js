"use strict";
const delay = document.getElementById("delay");
const status = document.getElementById("status");
chrome.storage.local.get("delayMs").then(data => {delay.value = data.delayMs ?? 25;}).catch(() => {status.textContent = "Settings unavailable.";});
document.getElementById("save").addEventListener("click", async () => {
    if (!delay.reportValidity() || !Number.isInteger(delay.valueAsNumber)) return;
    try { await chrome.storage.local.set({delayMs: delay.valueAsNumber}); status.textContent = "Saved."; }
    catch (_) { status.textContent = "Could not save settings."; }
});
