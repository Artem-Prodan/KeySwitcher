"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const net = require("node:net");
const {requestSettings, readDesktopSettings} = require("./ipc");
const token = "a".repeat(64);
const expected = {version:1,running:true,animation:{delay_ms:100},enabled:{en_to_ru:true,ru_to_en:false}};
async function fixture(t, response) {
    const server = net.createServer(socket => {
        socket.once("data", data => {
            assert.deepEqual(JSON.parse(data.toString()), {version:1,token,op:"settings"});
            socket.end(JSON.stringify(response) + "\n");
        });
    });
    await new Promise(resolve => server.listen(0,"127.0.0.1",resolve));
    t.after(() => new Promise(resolve => server.close(resolve)));
    return {version:1,token,port:server.address().port};
}
test("reads validated desktop settings", async t => assert.deepEqual(await requestSettings(await fixture(t,expected)), expected));
test("rejects invalid animation delay", async t => assert.equal(await requestSettings(await fixture(t,{...expected,animation:{delay_ms:151}})),null));
test("invalid descriptor never opens a connection", async () => assert.equal(await requestSettings({version:1,token:"bad",port:1234}),null));
test("missing descriptor returns standalone", async () => assert.equal(await readDesktopSettings(null),null));

test("routed IPC sends only validated metadata", async t => {
    const fs = require("node:fs/promises"), os = require("node:os"), path = require("node:path");
    const {routeRequest} = require("./ipc");
    const client = "b".repeat(32), id = "c".repeat(32);
    const folder = await fs.mkdtemp(path.join(os.tmpdir(),"ks-route-"));
    const file = path.join(folder,"ipc.json");
    const seen = [];
    const server = net.createServer(socket => {
        let data = "";
        socket.on("data", chunk => {
            data += chunk.toString();
            if (!data.endsWith("\n")) return;
            const m = JSON.parse(data); seen.push(m);
            const status = m.op === "route_poll" ? "command" : m.op === "route_guard" ? "allowed" : "finished";
            socket.end(JSON.stringify({version:1,status,...(status === "command" ? {command:{id,direction:"en_to_ru",delay_ms:25}} : {})})+"\n");
        });
    });
    await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
    t.after(async()=>{await new Promise(resolve=>server.close(resolve));await fs.rm(folder,{recursive:true,force:true});});
    await fs.writeFile(file,JSON.stringify({version:1,port:server.address().port,token}));
    assert.equal((await routeRequest("route_poll",client,undefined,undefined,file)).command.id,id);
    assert.equal((await routeRequest("route_guard",client,id,undefined,file)).status,"allowed");
    assert.equal((await routeRequest("route_finish",client,id,"verified",file)).status,"finished");
    assert.equal(await routeRequest("route_finish",client,id,"arbitrary text",file),null);
    assert.deepEqual(seen,[{version:1,token,op:"route_poll",family:"vscode",client},{version:1,token,op:"route_guard",family:"vscode",client,id},{version:1,token,op:"route_finish",family:"vscode",client,id,result:"verified"}]);
});

test("accepts instant settings and rejects unknown mode", async t => {
    const instant = {...expected, animation:{delay_ms:150, mode:"instant"}};
    assert.deepEqual(await requestSettings(await fixture(t,instant)), instant);
    assert.equal(await requestSettings(await fixture(t,{...instant,animation:{delay_ms:150,mode:"invalid"}})), null);
});