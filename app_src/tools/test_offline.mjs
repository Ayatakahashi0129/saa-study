// オフライン対応（sw.js と template.html 末尾）のテスト。実ブラウザ（Edge）で確かめる。
// 使い方: build.py を実行してから  node app_src/tools/test_offline.mjs
// サイトのコピーと使い捨てのプロファイルを使うので、手元の学習記録には触れない。Node 22 以降が必要。
import { spawn } from "node:child_process";
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";

const EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe";
const PORT = 8799, BASE = `http://localhost:${PORT}/saa-study/`, TITLE = "AWS SAA 試験対策";
const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
if (!fs.existsSync(EDGE)) throw new Error(`Edge が見つかりません: ${EDGE}`);

const site = fs.mkdtempSync(path.join(os.tmpdir(), "saa-site-"));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "saa-edge-"));
for (const f of ["index.html", "sw.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png"])
  fs.copyFileSync(path.join(repo, f), path.join(site, f));
fs.writeFileSync(path.join(site, "index.local.html"), "<!doctype html><title>LOCAL</title>");

const sleep = ms => new Promise(r => setTimeout(r, ms));

/* ---------- サーバー（GitHub Pages と同じく、ETag は「配信時刻-サイズ」） ---------- */
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".png": "image/png", ".webmanifest": "application/manifest+json" };
const socks = new Set();
let deploy = 1, server;
const serve = () => new Promise(done => {
  server = http.createServer((req, res) => {
    const f = path.join(site, path.basename(new URL(req.url, BASE).pathname.replace(/\/$/, "/index.html")));
    if (!fs.existsSync(f)) { res.writeHead(404); res.end(); return; }
    const body = fs.readFileSync(f), etag = `"${deploy}-${body.length.toString(16)}"`;
    const head = { "content-type": TYPES[path.extname(f)], etag, "cache-control": "max-age=600" };
    if (req.headers["if-none-match"] === etag) { res.writeHead(304, head); res.end(); return; }
    res.writeHead(200, head); res.end(body);
  }).on("connection", c => { socks.add(c); c.on("close", () => socks.delete(c)); }).listen(PORT, "127.0.0.1", done);
});
const stopServer = () => new Promise(done => { server.close(done); for (const c of socks) c.destroy(); });

/* ---------- ブラウザ（DevTools プロトコル） ---------- */
await serve();
const edge = spawn(EDGE, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
const wsUrl = await new Promise((ok, ng) => {
  let log = "";
  edge.stderr.on("data", d => { log += d; const m = log.match(/ws:\/\/\S+/); if (m) ok(m[0]); });
  setTimeout(() => ng(new Error("Edge が起動しません: " + log)), 15000).unref();
});
const ws = new WebSocket(wsUrl);
await new Promise(r => { ws.onopen = r; });
let seq = 0, page, dialogs = [], acceptDialog = true;
const waiting = new Map(), exceptions = [];
const send = (method, params = {}, sessionId = page) => new Promise((ok, ng) => {
  const id = ++seq, timer = setTimeout(() => ng(new Error("応答がありません: " + method)), 10000);
  waiting.set(id, m => { clearTimeout(timer); if (m.error) ng(new Error(m.error.message)); else ok(m.result); });
  ws.send(JSON.stringify({ id, method, params, sessionId }));
});
ws.onmessage = e => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)(m); waiting.delete(m.id); }
  if (m.method === "Runtime.exceptionThrown") exceptions.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
  if (m.method === "Page.javascriptDialogOpening") { dialogs.push(m.params.message); send("Page.handleJavaScriptDialog", { accept: acceptDialog }); }
};
const js = async code => {
  const r = await send("Runtime.evaluate", { expression: `(async()=>{${code}})()`, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description);
  return r.result.value;
};
// 条件が成り立つまで待つ。成り立たなければ最後の値を返し、check で失敗にする
const until = async (code, ms = 6000) => {
  const end = Date.now() + ms;
  for (;;) { const v = await js(code).catch(() => null); if (v || Date.now() > end) return v; await sleep(100); }
};
const open = async (p = "") => { await send("Page.navigate", { url: BASE + p }); await until(`return document.readyState==="complete"`, 10000); };
const BAR = `[...document.querySelectorAll("[role=status]")].pop()`;
const bar = () => js(`const b=${BAR}; return b.style.display==="none" ? "" : b.innerText`);
const barHas = word => until(`const b=${BAR}; return b.style.display!=="none" && b.innerText.includes(${JSON.stringify(word)})`);
const clickReload = () => js(`setTimeout(()=>${BAR}.querySelector("button").click(), 0)`);
const setOffline = async offline => {
  await (offline ? stopServer() : serve());
  await send("Network.emulateNetworkConditions", { offline, latency: 0, downloadThroughput: -1, uploadThroughput: -1 });
};
let failed = 0;
const check = (name, ok, got = "") => { if (!ok) failed++; console.log(ok ? "OK  " : "NG  ", name, ok ? "" : JSON.stringify(got)); };

try {
  const { targetId } = await send("Target.createTarget", { url: "about:blank" });
  page = (await send("Target.attachToTarget", { targetId, flatten: true })).sessionId;
  for (const d of ["Page", "Runtime", "Network"]) await send(d + ".enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 375, height: 812, deviceScaleFactor: 1, mobile: true });

  // アイコンが1つ欠けていても、オフライン機能は入る
  fs.renameSync(path.join(site, "apple-touch-icon.png"), path.join(site, "hidden.png"));
  await open();
  check("初回の表示で有効になる", await until(`return !!navigator.serviceWorker.controller`));
  fs.renameSync(path.join(site, "hidden.png"), path.join(site, "apple-touch-icon.png"));
  check("manifest にエラーがない", (await send("Page.getAppManifest")).errors.length === 0);
  const inst = (await send("Page.getInstallabilityErrors")).installabilityErrors;
  check("ホーム画面に追加できる", inst.length === 0, inst);
  check("ふだんはお知らせを出さない", await bar() === "", await bar());

  await setOffline(true);
  await open();
  check("オフラインで開く", await js(`return document.title`) === TITLE);
  check("オフラインのお知らせを出す", await barHas("オフライン中"));
  for (const v of ["home", "setup", "guide", "cards", "gloss", "record"])
    check("オフラインで開く画面: " + v, await js(`go("${v}"); return document.querySelector("#app").innerText.length`) > 100);
  await js(`startClf("rand"); session.i=session.list.findIndex(id=>QBY[id].a.length===1); renderQuiz(); document.querySelector(".choice").click()`);
  await open("index.html?x=1");
  check("解いた記録が残る", await js(`return Object.keys(S.ans).length`) === 1);
  const hidden = await js(`startMock(); let n=0; for (let i=0;i<session.list.length;i++) { session.i=i; renderQuiz(); scrollTo(0,0);
    const a=document.querySelector("#next").getBoundingClientRect(), b=${BAR}.getBoundingClientRect(); if (a.top<b.bottom && a.bottom>b.top) n++; } return n`);
  check("模擬試験の「次へ」にお知らせが重ならない", hidden === 0, hidden);
  await send("Page.navigate", { url: BASE + "index.local.html" });
  check("index.local.html を公開版で置き換えない", await js(`return document.title`) !== TITLE);
  await open();
  await js(`go("record")`);
  await until(`return SYNC.failed`);
  const over = await js(`const d=document.documentElement; return d.scrollWidth-d.clientWidth`);
  check("オフラインの「記録」が横にはみ出さない", over === 0, over);
  await setOffline(false);
  check("ログイン前でも、同期の準備に失敗したままなら知らせる", await barHas("同期が止まっています"));

  // 電波の表示はあるのに通信できない場所で起動した、ログイン済みの端末
  await open();
  check("ログインしていなければ同期のお知らせを出さない", await bar() === "", await bar());
  await send("Network.setBlockedURLs", { urls: ["*www.gstatic.com*"] });
  await js(`go("record"); startMock()`);
  check("「記録」から移った問題画面が、同期の失敗で置き換わらない", await until(`return SYNC.failed`) && await js(`return !!document.querySelector("#next")`));
  await js(`localStorage.setItem(KEY+"-fb", "1")`);
  await open();
  check("同期が止まったことを知らせる", await js(`return navigator.onLine`) && await barHas("同期が止まっています"));
  await send("Network.setBlockedURLs", { urls: [] });
  await clickReload();
  check("再読み込みで同期の準備ができる", await until(`return !!FB`, 10000));
  await js(`localStorage.removeItem(KEY+"-fb")`);

  deploy++;
  await open(); await sleep(1000);
  check("中身が同じ再配信では知らせない", await bar() === "", await bar());
  const html = path.join(site, "index.html");
  fs.writeFileSync(html, fs.readFileSync(html, "utf8").replace(`<title>${TITLE}`, `<title>NEW ${TITLE}`));
  deploy++;
  await open();
  check("新しい版があることを知らせる", await barHas("新しい版"));
  await js(`startMock(); document.querySelector(".choice").click()`);
  dialogs = []; acceptDialog = false;
  await clickReload(); await sleep(500);
  check("途中のテストがあれば確認し、やめれば解答が残る", dialogs.length === 1 && await js(`return Object.keys(session.pick).length`) === 1, dialogs);
  acceptDialog = true;
  await clickReload();
  check("再読み込みで新しい版になる", await until(`return document.title==="NEW ${TITLE}"`));
  check("更新後も記録が残る", await js(`return Object.keys(S.ans).length`) === 1);

  // オフラインでは、Firestore への送信は電波が戻るまで終わらない。サーバー役を置き、送信を待たせて確かめる
  await js(`globalThis.remote = {}; const online = new Promise(r => { globalThis.reconnect = r; });
    FB = { db:{}, F:{ doc:()=>({}), serverTimestamp:()=>0, getDoc:async()=>({ exists:()=>true, data:()=>remote }), setDoc:async(ref, d)=>{ globalThis.sending = true; await online; remote = d; } } };
    SYNC.user = { uid:"test" }; syncNow(false)`);
  await until(`return globalThis.sending`);
  await js(`for (const q of Q.slice(0, 5)) record(q, true); clearTimeout(SYNC.timer); reconnect()`);
  await until(`return !SYNC.busy`);
  const kept = await js(`return Q.slice(0, 5).filter(q => S.ans[q.id] && JSON.parse(localStorage.getItem(KEY)).ans[q.id]).length`);
  check("送信を待つ間に解いた記録が消えない", kept === 5, kept);
  check("待つ間に解いた分も、続けて送る", await until(`return Q.slice(0, 5).every(q => JSON.parse(remote.state).ans[q.id])`));

  check("処理されない例外がない", exceptions.length === 0, exceptions);
} catch (e) {
  failed++; console.error("テストが途中で止まりました：", e);
} finally {
  page = undefined; // ページではなくブラウザ全体へ送る
  await send("Browser.close").catch(() => edge.kill());
  await stopServer();
  await sleep(500);
  for (const d of [site, profile]) fs.rmSync(d, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
}
console.log(failed ? `失敗 ${failed}件` : "すべて通過");
process.exit(failed ? 1 : 0);
