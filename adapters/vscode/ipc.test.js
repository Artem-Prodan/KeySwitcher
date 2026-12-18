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
