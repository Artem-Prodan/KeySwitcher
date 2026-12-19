import test from 'node:test';
import assert from 'node:assert/strict';
import {desktopSettings, HOST} from './native-settings.mjs';
const settings = {version:1,running:true,animation:{delay_ms:0},enabled:{en_to_ru:true,ru_to_en:false}};
test('reads only settings', async () => {
    const result = await desktopSettings({sendNativeMessage: async (host, request) => {
        assert.equal(host, HOST); assert.deepEqual(request,{version:1,op:'settings'});
        return {version:1,status:'connected',settings};
    }});
    assert.deepEqual(result,{status:'connected',settings});
});
test('disconnected', async () => assert.equal((await desktopSettings({sendNativeMessage:async()=>({version:1,status:'disconnected'})})).status,'disconnected'));
test('invalid response', async () => assert.equal((await desktopSettings({sendNativeMessage:async()=>({version:1,status:'connected',settings:{}})})).status,'unavailable'));
test('host absent', async () => assert.equal((await desktopSettings({sendNativeMessage:async()=>{throw Error();}})).status,'unavailable'));
test('reports native browser binding without changing synchronized settings', async () => {
    for (const browser_bound of [true,false]) {
        const result = await desktopSettings({sendNativeMessage:async()=>({version:1,status:'connected',settings,browser_bound})});
        assert.deepEqual(result,{status:'connected',settings,browserBound:browser_bound});
    }
});
