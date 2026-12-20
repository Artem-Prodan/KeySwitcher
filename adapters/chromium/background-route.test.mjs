import test from 'node:test';
import assert from 'node:assert/strict';

// Browser API and Native Messaging mocks; the production worker is imported unchanged.
test('global worker claims only focused permitted tabs and checks guard sender', async () => {
    const id = 'a'.repeat(32), url = 'https://example.test/editor';
    let permitted = false, focused = true, available = false, guardListener, conversions = 0;
    let editResult = "verified-dom", lastTitle;
    let onNativeMessage, onNativeDisconnect;
    const seen = [];
    const noEvent = {addListener() {}};
    const tab = {id: 5, windowId: 7, url};
    const runtime = {
        id: 'test-extension', onStartup:noEvent, onInstalled:noEvent,
        onMessage:{addListener(fn){guardListener=fn;}},
        connectNative() {
            return {
                onMessage:{addListener(fn){onNativeMessage=fn;}},
                onDisconnect:{addListener(fn){onNativeDisconnect=fn;}},
                postMessage(message){
                    seen.push(message);
                    let reply;
                    if (message.op==='route_poll') {
                        reply=available?{version:1,status:'command',command:{id,direction:'en_to_ru',delay_ms:25,mode:'instant'}}:{version:1,status:'idle'};
                        available=false;
                    } else reply={version:1,status:message.op==='route_guard'?'allowed':'finished'};
                    queueMicrotask(()=>onNativeMessage(reply));
                }, disconnect(){onNativeDisconnect?.();},
            };
        },
    };
    globalThis.chrome = {
        runtime, commands:{onCommand:noEvent},
        tabs:{query:async()=>[tab],onActivated:noEvent,onUpdated:noEvent},
        windows:{get:async()=>({focused}),onFocusChanged:noEvent},
        permissions:{contains:async()=>permitted,onAdded:noEvent,onRemoved:noEvent},
        action:{setBadgeText:async()=>{},setTitle:async({title})=>{lastTitle=title;}},
        scripting:{executeScript:async ({target,args})=>{
            conversions++;
            assert.deepEqual(target,{tabId:5,frameIds:[0]});
            assert.equal(args[1],25); assert.equal(args[2],id); assert.equal(args[3],"instant");
            const message={type:'keyswitcher-route-guard',id};
            const sender={id:runtime.id,tab,frameId:0,url,documentId:'doc'};
            assert.equal(guardListener(message,{...sender,tab:{id:99}},()=>assert.fail('wrong tab')),false);
            assert.equal(guardListener({...message,text:'wrong'},sender,()=>assert.fail('extra data')),false);
            const reply=await new Promise(resolve=>assert.equal(guardListener(message,sender,resolve),true));
            assert.equal(reply.allowed,true);
            const otherDoc=await new Promise(resolve=>guardListener(message,{...sender,documentId:'new-doc'},resolve));
            assert.equal(otherDoc.allowed,false);
            return [{result:editResult}];
        }},
    };
    const realInterval=globalThis.setInterval;
    globalThis.setInterval=(_callback, delay)=>{assert.equal(delay,200); return 1;};
    let worker;
    try {worker=await import('./background.mjs');} finally {globalThis.setInterval=realInterval;}
    await new Promise(resolve=>setImmediate(resolve));
    available=true;
    await worker.pollRoute(); assert.equal(seen.length,0); assert.equal(conversions,0);
    permitted=true; focused=false;
    await worker.pollRoute(); assert.equal(seen.length,0); assert.equal(conversions,0);
    focused=true;
    await worker.pollRoute();
    assert.equal(conversions,1);
    assert.deepEqual(seen.map(m=>m.op),['route_poll','route_guard','route_guard','route_finish']);
    assert.equal(seen.at(-1).result,'verified');
    await worker.pollRoute(); assert.equal(conversions,1); // No repeated ticket.
    available=true; editResult='changed:before-write-selection';
    await worker.pollRoute();
    assert.equal(conversions,2);
    assert.equal(seen.at(-1).result,'stopped');
    assert.match(lastTitle,/Conversion stopped \(before-write-selection\)/);
    available=true; editResult='changed:unexpected sensitive text';
    await worker.pollRoute();
    assert.equal(seen.at(-1).result,'stopped');
    assert.doesNotMatch(lastTitle,/sensitive text/);
    delete globalThis.chrome;
});
