// This function is serialized into the active page. Keep it self-contained.
export async function convertActiveField(map, delay = 25, routeId = null, mode = "animated") {
    if (!["animated", "instant"].includes(mode)) return "unsupported";
    // Route checks contain only a one-use ID; no field data leaves the page.
    const routeValid = async () => {
        if (routeId === null) return true;
        try {
            const reply = await chrome.runtime.sendMessage({type: "keyswitcher-route-guard", id: routeId});
            return reply?.allowed === true;
        } catch (_) { return false; }
    };
    const field = document.activeElement;
    async function convertActiveEditable(map, delay = 25) {
        const host = document.activeElement;
        const protectedSelector = '[contenteditable="false"], [aria-readonly="true"], [aria-disabled="true"], [inert], [role="password"], input, textarea, select, button, iframe, object, embed, img, video, audio, canvas, svg, [contenteditable="true"], [contenteditable="plaintext-only"]';
        const sensitive = /password|one-time-code|cc-|webauthn|secret|token|otp|pin-code/i;
        const eligible = () => document.hasFocus() && host instanceof HTMLElement && host.isConnected &&
            document.activeElement === host && host.isContentEditable &&
            ['true', 'plaintext-only', ''].includes(host.getAttribute('contenteditable')) &&
            !host.parentElement?.isContentEditable && !host.closest('[aria-readonly="true"], [aria-disabled="true"], [inert]') &&
            !sensitive.test([host.id, host.getAttribute('name'), host.getAttribute('autocomplete'), host.getAttribute('aria-label')].join(' ')) &&
            !host.closest('form')?.querySelector('input[type="password"]') && !host.querySelector(protectedSelector);
        if (!eligible() || !Number.isInteger(delay) || delay < 0 || delay > 150) return 'unsupported';
        if (!document.queryCommandSupported('insertText')) return 'unsupported';
        // Reject complex embedded widgets and preserve the original element tree and attributes.
        const proseMirror = host.classList.contains('ProseMirror');
        // Ignore only known transient placeholder/focus decorations, not styling or semantic attributes.
        const attributes = node => {
            const attrs = Array.from(node.attributes, a => [a.name, a.value]);
            if (!proseMirror || (node !== host && node.localName !== 'p')) return attrs.sort();
            const transient = new Set(node === host ? ['ProseMirror-focused'] : ['is-empty', 'is-editor-empty', 'placeholder']);
            return attrs.flatMap(([name,value]) => {
                if (name === 'data-placeholder') return [];
                // The ChatGPT composer toggles this root-level selection marker.
                // Ignore it only on a ProseMirror DIV host; actual selection is verified independently.
                if (name === 'data-has-range' && node === host && node.localName === 'div') return [];
                if (name !== 'class') return [[name,value]];
                const classes = value.split(/\s+/).filter(c => c && !transient.has(c)).sort();
                return classes.length ? [['class',classes.join(' ')]] : [];
            }).sort();
        };
        // Diagnostics disclose only the type of structural difference, never text or attribute values.
        const structureDifference = (before, after) => {
            const compare = (a,b) => {
                if (!a || !b || a[0] !== b[0]) return 'structure-tree';
                if (a[0] === '#text' || a[0] === '#other') return a[1] === b[1] ? null : 'structure-content';
                if (JSON.stringify(a[1]) !== JSON.stringify(b[1])) {
                    const names = new Set([...a[1].map(x=>x[0]), ...b[1].map(x=>x[0])]);
                    const aa = new Map(a[1]), bb = new Map(b[1]);
                    const changed = [...names].filter(n => aa.get(n) !== bb.get(n));
                    if (changed.every(n => n === 'class')) return 'structure-class';
                    if (changed.every(n => n.startsWith('data-'))) {
                        // Local diagnostic: attribute names and change kinds only, never values.
                        const tag = /^[a-z][a-z0-9-]{0,31}$/.test(a[0]) ? a[0] : 'element';
                        const details = changed.slice(0,4).map(n => {
                            const name = /^data-[a-z0-9_-]{1,48}$/.test(n) ? n : 'data-unknown';
                            const kind = !aa.has(n) ? 'added' : !bb.has(n) ? 'removed' : 'changed';
                            return tag + '.' + name + '.' + kind;
                        });
                        return 'structure-data[' + details.join(';') + ']';
                    }
                    if (changed.every(n => n === 'style')) return 'structure-style';
                    return 'structure-attributes';
                }
                if (a[2].length !== b[2].length) return 'structure-tree';
                for (let i=0;i<a[2].length;i++) { const d=compare(a[2][i],b[2][i]); if(d) return d; }
                return null;
            };
            return compare(JSON.parse(before),JSON.parse(after)) || 'structure';
        };
        const snapshot = (index = -1, replacement = "", length = 1) => {
            let base = 0;
            const shape = node => {
                if (node.nodeType === Node.TEXT_NODE) {
                    let value = node.data;
                    if (index >= base && index < base + value.length) {
                        const i = index - base;
                        value = value.slice(0, i) + replacement + value.slice(i + length);
                    }
                    base += node.length;
                    return ["#text", value];
                }
                if (node.nodeType !== Node.ELEMENT_NODE) return ["#other", node.nodeValue];
                const children = [];
                for (const child of node.childNodes) {
                    const part = shape(child);
                    if (part[0] === "#text") {
                        if (!part[1]) continue;
                        if (children.at(-1)?.[0] === "#text") {
                            children.at(-1)[1] += part[1];
                            continue;
                        }
                    }
                    children.push(part);
                }
                return [node.localName, attributes(node), children];
            };
            return JSON.stringify(shape(host));
        };
        const offset = (node, pos) => {
            if (!host.contains(node)) return -1;
            const r = document.createRange(); r.selectNodeContents(host); r.setEnd(node,pos);
            return r.toString().length;
        };
        const selection = () => {
            const s = document.getSelection();
            if (!s || s.rangeCount !== 1) return null;
            const r = s.getRangeAt(0);
            if (!host.contains(r.startContainer) || !host.contains(r.endContainer)) return null;
            return [offset(r.startContainer,r.startOffset), offset(r.endContainer,r.endOffset)];
        };
        const initial = selection();
        if (!initial || initial[0] >= initial[1]) return 'no-selection';
        const [start,end] = initial;
        let expected = host.textContent;
        if (expected.length > 65536 || end-start > 4096 || end > expected.length) return 'unsupported';
        const splits = i => i>0 && i<expected.length && /[\uD800-\uDBFF]/.test(expected[i-1]) && /[\uDC00-\uDFFF]/.test(expected[i]);
        if (splits(start) || splits(end)) return 'unsupported';
        const changes = [];
        for (let i=start;i<end;i++) if (Object.hasOwn(map,expected[i]) && map[expected[i]] !== expected[i]) {
            if (typeof map[expected[i]] !== 'string' || map[expected[i]].length !== 1) return 'unsupported';
            changes.push([i,map[expected[i]]]);
        }
        if (!changes.length) return 'unchanged';
        let structure = snapshot();
        const rangeAt = i => {
            const walker = document.createTreeWalker(host,NodeFilter.SHOW_TEXT);
            let n, base=0;
            while ((n=walker.nextNode())) {
                if (i < base+n.length) {
                    const r=document.createRange(); r.setStart(n,i-base); r.setEnd(n,i-base+1); return r;
                }
                base+=n.length;
            }
            return null;
        };
        let interrupted=false, editing=false, a=start,b=end;
        const interrupt = e => {
            if (e.isTrusted && !(editing && (e.type==='input'||e.type==='beforeinput') && e.target===host)) interrupted=true;
        };
        const events=['keydown','pointerdown','beforeinput','input','focusout','compositionstart','paste','cut','drop'];
        for (const event of events) document.addEventListener(event,interrupt,true);
        const invalidReason = () => {
            if (interrupted) return 'interrupted';
            if (!eligible()) return 'focus-or-eligibility';
            if (host.textContent !== expected) return 'text';
            if (snapshot() !== structure) return 'structure';
            const s = selection();
            if (s?.[0] !== a || s?.[1] !== b) return 'selection';
            return null;
        };
        const check = async stage => {
            let reason = invalidReason();
            if (reason) return 'changed:' + stage + '-' + reason;
            if (routeId !== null && !await routeValid()) return 'changed:' + stage + '-guard';
            reason = invalidReason();
            return reason ? 'changed:' + stage + '-' + reason : null;
        };
        const spanAt = (from, to) => {
            const first = rangeAt(from), last = rangeAt(to - 1);
            if (!first || !last || first.startContainer !== last.endContainer) return null;
            const range = document.createRange();
            range.setStart(first.startContainer, first.startOffset);
            range.setEnd(last.endContainer, last.endOffset);
            return range.toString() === expected.slice(from, to) ? range : null;
        };
        try {
            let edits = changes.map(([i, replacement]) => [i, i + 1, replacement]);
            if (mode === 'instant') {
                // One native operation per contiguous changed run within a text node.
                // Never reinsert block boundaries, line breaks, or untouched whitespace.
                // Preflight the entire plan, then rebuild each range after previous edits.
                const selected = document.getSelection()?.getRangeAt(0);
                if (!selected || selected.toString() !== expected.slice(start, end))
                    return 'instant-unsupported';
                const whole = spanAt(start, end);
                const original = expected.slice(start, end);
                const replacement = Array.from(original, c => Object.hasOwn(map,c) ? map[c] : c).join('');
                if (whole && !/[\r\n\t]/.test(original) && !/[\r\n\t]/.test(replacement) && replacement.length === end-start) {
                    edits = [[start, end, replacement]];
                } else {
                    edits = [];
                    let lastNode = null;
                    for (const [i, value] of changes) {
                        if (/[\r\n\t]/.test(value) || /[\r\n\t]/.test(expected[i])) return 'instant-unsupported';
                        const node = rangeAt(i)?.startContainer;
                        if (!node) return 'instant-unsupported';
                        const last = edits.at(-1);
                        if (last && last[1] === i && node === lastNode) {
                            last[1] = i + 1;
                            last[2] += value;
                        } else edits.push([i, i + 1, value]);
                        lastNode = node;
                    }
                }
                if (!edits.every(([from,to,value]) => value.length === to-from && spanAt(from,to))) return 'instant-unsupported';
            }
            for (const [from,to,replacement] of edits) {
                const initialError = await check('before-select');
                if (initialError) return initialError;
                const range = spanAt(from,to);
                if (!range) return 'changed:before-select-range';
                const sel = document.getSelection();
                sel.removeAllRanges(); sel.addRange(range); a=from; b=to;
                if (mode === 'animated') await new Promise(resolve => setTimeout(resolve,delay));
                const selectError = await check('before-write');
                if (selectError) return selectError;
                const finalReason = invalidReason();
                if (finalReason) return 'changed:before-write-' + finalReason;
                // Check the fresh selected text and node boundaries after the guard.
                const actualRange = document.getSelection()?.getRangeAt(0);
                if (!actualRange || actualRange.toString() !== expected.slice(from,to)) return 'changed:before-write-range';
                const desiredStructure = snapshot(from, replacement, to-from);
                const desired = expected.slice(0,from)+replacement+expected.slice(to);
                editing = true;
                let applied;
                try { applied = document.execCommand('insertText',false,replacement); }
                finally { editing = false; }
                await new Promise(resolve => setTimeout(resolve,0));
                const failures = [];
                if (!applied) failures.push('command');
                if (interrupted) failures.push('interrupted');
                if (!eligible()) failures.push('focus-or-eligibility');
                if (host.textContent !== desired) failures.push('text');
                const actualStructure = snapshot();
                if (actualStructure !== desiredStructure) failures.push(structureDifference(desiredStructure, actualStructure));
                const actual = selection();
                if (actual?.[0] !== to || actual?.[1] !== to) failures.push('caret');
                if (failures.length) return 'unverified:' + failures.join(',');
                expected = desired; structure = desiredStructure; a=b=to;
            }
            return 'verified-dom';
        } finally {
            for (const event of events) document.removeEventListener(event,interrupt,true);
        }
    }
    if (field?.isContentEditable) return convertActiveEditable(map, delay);
    const eligible = () => {
        if (!document.hasFocus() || !field || !field.isConnected || document.activeElement !== field) return false;
        if (!(field instanceof HTMLTextAreaElement) &&
            !(field instanceof HTMLInputElement && ["text", "search", "url"].includes(field.type))) return false;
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
    let editing = false;
    const interrupt = event => {
        if (event.isTrusted && !(editing && (event.type === "input" || event.type === "beforeinput") && event.target === field)) interrupted = true;
    };
    const events = ["keydown", "pointerdown", "beforeinput", "input", "focusout"];
    for (const name of events) document.addEventListener(name, interrupt, true);
    const valid = () => !interrupted && eligible() && field.value === expected && field.selectionStart === a && field.selectionEnd === b;
    try {
        if (!document.queryCommandSupported("insertText")) return mode === "instant" ? "instant-unsupported" : "unsupported";
        if (mode === "instant") {
            if (!valid() || (routeId !== null && !await routeValid()) || !valid()) return "changed";
            // Respect the same cancelable pre-edit event as the animated path.
            if (!field.dispatchEvent(new InputEvent("beforeinput", {
                inputType: "insertReplacementText", data: converted, bubbles: true, cancelable: true, composed: true,
            }))) return "cancelled";
            if (!valid()) return "changed";
            // Native edit preserves browser undo where the host supports it. Never retry.
            let applied;
            editing = true;
            try { applied = document.execCommand("insertText", false, converted); }
            finally { editing = false; }
            expected = value.slice(0,start) + converted + value.slice(end);
            a = b = start + converted.length;
            await new Promise(resolve => setTimeout(resolve, 0));
            if (!applied || !valid()) return "unverified";
            if (routeId !== null && !await routeValid()) return "changed";
            if (!valid()) return "changed";
            field.setSelectionRange(start,end);
            return eligible() && field.value === expected && field.selectionStart === start && field.selectionEnd === end ? "verified-dom" : "unverified";
        }
        for (let i = 0; i < original.length; i++) {
            if (original[i] === converted[i]) continue;
            if (!valid() || (routeId !== null && !await routeValid()) || !valid()) return "changed";
            a = start+i; b = a+1;
            field.setSelectionRange(a,b);
            await new Promise(resolve => setTimeout(resolve, delay));
            if (!valid() || (routeId !== null && !await routeValid()) || !valid()) return "changed";
            if (!field.dispatchEvent(new InputEvent("beforeinput", {
                inputType: "insertReplacementText", data: converted[i], bubbles: true, cancelable: true, composed: true,
            }))) return "cancelled";
            if (!valid()) return "changed";
            // Native edit, not setRangeText: programmatic value changes are not
            // reliably recorded in the browser's Undo history. Do not retry.
            let applied;
            editing = true;
            try { applied = document.execCommand("insertText", false, converted[i]); }
            finally { editing = false; }
            expected = expected.slice(0,a) + converted[i] + expected.slice(b);
            a = b = start + i + 1;
            await new Promise(resolve => setTimeout(resolve, 0));
            if (!applied || !valid()) return "unverified";
        }
        if (!valid() || (routeId !== null && !await routeValid()) || !valid()) return "changed";
        field.setSelectionRange(start,end);
        return eligible() && field.value === expected ? "verified-dom" : "unverified";
    } finally {
        for (const name of events) document.removeEventListener(name, interrupt, true);
    }
}
