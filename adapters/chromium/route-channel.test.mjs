import test from 'node:test';
import assert from 'node:assert/strict';
import {sitePattern, validRouteReply, NativeRouteChannel} from './route-channel.mjs';
const client = 'a'.repeat(32), id = 'b'.repeat(32);
const command = {version:1,status:'command',command:{id,direction:'en_to_ru',delay_ms:25}};
test('specific HTTP(S) permission patterns only', () => {
    assert.equal(sitePattern('https://chatgpt.com/c/123'), 'https://chatgpt.com/*');
    assert.equal(sitePattern('http://127.0.0.1:8765/test'), 'http://127.0.0.1/*');
    for (const bad of ['chrome://settings', 'file:///test', 'https://*', 'https://name:pass@example.com', '']) assert.equal(sitePattern(bad),null);
});
test('validate command metadata', () => {
    assert.ok(validRouteReply(command,'route_poll'));
    assert.ok(!validRouteReply({...command,command:{...command.command,delay_ms:151}},'route_poll'));
    assert.ok(!validRouteReply(command,'route_guard'));
});
function fixture(reply) {
    let message, disconnected, sent = [];
    const port = {onMessage:{addListener:fn=>{message=fn;}},onDisconnect:{addListener:fn=>{disconnected=fn;}},
        postMessage(value){sent.push(value);queueMicrotask(()=>message(reply(value)));},disconnect(){disconnected?.();}};
    return {runtime:{connectNative(){return port;}},sent,disconnect:()=>disconnected?.()};
}
test('same native port for poll, guard, finish', async () => {
    const f=fixture(m=>m.op==='route_poll'?command:{version:1,status:m.op==='route_guard'?'allowed':'finished'});
    const c=new NativeRouteChannel(f.runtime,client);
    assert.deepEqual(await c.request('route_poll'),command);
    assert.equal((await c.request('route_guard',id)).status,'allowed');
    assert.equal((await c.request('route_finish',id,'verified')).status,'finished');
    assert.deepEqual(f.sent,[{version:1,op:'route_poll',client},{version:1,op:'route_guard',client,id},{version:1,op:'route_finish',client,id,result:'verified'}]);
    c.close();
});
test('unavailable and malformed responses fail closed', async () => {
    let f=fixture(()=>({version:1,status:'unavailable'}));
    let c=new NativeRouteChannel(f.runtime,client);
    assert.equal(await c.request('route_poll'),null); c.close();
    f=fixture(()=>({version:1,status:'command',command:{id:'wrong'}}));
    c=new NativeRouteChannel(f.runtime,client);
    assert.equal(await c.request('route_poll'),null); assert.equal(c.port,null);
});

test('instant route mode accepted; unknown mode rejected', () => {
    const instant = {...command, command:{...command.command, mode:'instant'}};
    assert.equal(validRouteReply(instant, 'route_poll'), true);
    assert.equal(validRouteReply({...instant,command:{...instant.command,mode:'unknown'}}, 'route_poll'), false);
});