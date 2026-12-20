export const HOST = 'com.keyswitcher.desktop';
export function validSettings(s) {
    return s?.version === 1 && s.running === true && Number.isInteger(s.animation?.delay_ms) &&
        s.animation.delay_ms >= 0 && s.animation.delay_ms <= 150 &&
        ["animated", "instant"].includes(s.animation?.mode === undefined ? "animated" : s.animation.mode) &&
        typeof s.enabled?.en_to_ru === 'boolean' && typeof s.enabled?.ru_to_en === 'boolean';
}
export async function desktopSettings(runtime = chrome.runtime) {
    let timer;
    try {
        const reply = await Promise.race([
            runtime.sendNativeMessage(HOST, {version: 1, op: 'settings'}),
            new Promise(resolve => {timer = setTimeout(() => resolve(null), 3000);})
        ]);
        if (reply?.version === 1 && reply.status === 'connected' && validSettings(reply.settings))
            return {status: 'connected', settings: reply.settings,
                ...(typeof reply.browser_bound === 'boolean' ? {browserBound: reply.browser_bound} : {})};
        if (reply?.version === 1 && reply.status === 'disconnected') return {status: 'disconnected'};
        return {status: 'unavailable'};
    } catch (_) { return {status: 'unavailable'}; }
    finally {clearTimeout(timer);}
}
