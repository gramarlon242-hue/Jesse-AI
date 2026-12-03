const assert = require("node:assert/strict");
const { PassThrough } = require("node:stream");
const { once, EventEmitter } = require("node:events");
const { chromium } = require(require.main === module ? process.argv[2] : process.env.JESSE_TEST_PLAYWRIGHT);
const { search, serve } = require("../jesse/search_chrome.cjs");

const video = "A1234567890", newer = "B1234567890", older = "C1234567890";
const watch = id => "https://www.youtube.com/watch?v=" + id;
const card = (tag, id, label) => '<' + tag + '><h3><a href="/watch?v=' + id + '">' + label + '</a></h3></' + tag + '>';
function silentWav() {
  const data = Buffer.alloc(44 + 64000);
  data.write("RIFF"); data.writeUInt32LE(data.length - 8, 4); data.write("WAVEfmt ", 8);
  data.writeUInt32LE(16, 16); data.writeUInt16LE(1, 20); data.writeUInt16LE(1, 22);
  data.writeUInt32LE(8000, 24); data.writeUInt32LE(16000, 28); data.writeUInt16LE(2, 32);
  data.writeUInt16LE(16, 34); data.write("data", 36); data.writeUInt32LE(64000, 40);
  return data.toString("base64");
}
async function fixture(route) {
  const u = new URL(route.request().url());
  const q = u.searchParams.get("search_query");
  let body = "";
  if (u.pathname === "/results") {
    if (q === "Makers") body += '<ytd-channel-renderer><a href="/@Other">Makers Extra</a><a href="/@Makers">Makers</a></ytd-channel-renderer>';
    if (q === "Onbekend") body += '<ytd-channel-renderer><a href="/@Other">Onbekend Extra</a></ytd-channel-renderer>';
    body += '<ytd-ad-slot-renderer>' + card("ytd-video-renderer",older,"Advertentie") + '</ytd-ad-slot-renderer>' +
      '<ytd-video-renderer><h3><a href="/shorts/123">Short</a></h3></ytd-video-renderer>' +
      card("yt-lockup-view-model", video, "Fiets & trein") + card("ytd-video-renderer", newer, "Tweede fiets");
  } else if (u.pathname === "/watch") {
    body = `<div class="html5-video-player"><video class="html5-main-video" src="data:audio/wav;base64,${silentWav()}"></video>
      <button class="ytp-play-button" aria-label="Afspelen (k)" onclick="document.querySelector('video').play()">Afspelen</button></div>`;
  } else if (u.pathname.toLowerCase() === "/@makers/videos") {
    body = '<yt-chip-cloud-chip-renderer id="latest" role="button">Nieuwste</yt-chip-cloud-chip-renderer>' +
      '<yt-chip-cloud-chip-renderer selected>Populair</yt-chip-cloud-chip-renderer>' +
      '<ytd-rich-grid-renderer>' + card("ytd-rich-item-renderer",older,"Oude video") + '</ytd-rich-grid-renderer>' +
      '<script>latest.onclick=()=>{latest.setAttribute("selected","");setTimeout(()=>{let a=document.querySelector("h3 a");a.href="/watch?v=' +
      newer + '";a.textContent="Nieuwe video"},80)}</script>';
  }
  await route.fulfill({contentType:"text/html", body:'<meta charset="utf-8">' + body});
}

async function run() {
  const launch = () => chromium.launch({executablePath:process.argv[3],headless:true});
  const browser = await launch();
  try {
    const page = await browser.newPage();
    await page.route("**/*", fixture);
    const opened = [];
    page.on("framenavigated", frame => { if (frame === page.mainFrame()) opened.push(frame.url()); });
    const runSearch = (mode, query) => search(page, {mode, query});
    assert.equal(new URL((await runSearch("google", "fiets & trein / België")).url).searchParams.get("q"), "fiets & trein / België");
    const list = await runSearch("youtube_search", "fiets");
    assert.equal(list.kind, "results");
    assert.deepEqual(list.choices.map(item=>item.id), [video, newer]);
    assert.ok(!opened.some(u => u.includes("/watch?")));
    const selected = await search(page, {mode:"selected",query:list.choices[1].id,play:true});
    assert.equal(selected.url, watch(newer));
    assert.equal(selected.playing, true);
    const top = await runSearch("youtube", "fiets");
    assert.equal(top.title, "Fiets & trein");
    assert.equal(top.url, watch(video));
    assert.equal((await runSearch("youtube_newest","Makers")).url, watch(newer));
    assert.equal((await runSearch("youtube_newest","Onbekend")).kind, "no_channel");
    assert.ok(!opened.some(u => u.includes("/@Other/") || u.includes(older)));
    // A user resolves consent in the visible tab. The URL must then match the original search.
    // Playwright routing cannot intercept the network hop after an HTTP 302.
    // Send the initial navigation to the consent fixture, then resolve it in the real tab.
    let first = true;
    const consentPage = new Proxy(page, {get(target, prop) {
      if (prop === "goto") return (address, options) => {
        if (first) { first = false; address = "https://consent.google.com/test"; }
        return target.goto(address, options);
      };
      return typeof target[prop] === "function" ? target[prop].bind(target) : target[prop];
    }});
    let sawConsent = false;
    await search(consentPage, {mode:"google",query:"consent"}, async stage => {
      if (stage === "consent") {
        sawConsent = true;
        await page.goto("https://www.google.com/search?q=consent");
      }
    });
    assert.ok(sawConsent);
  } finally { await browser.close(); }

  const input = new PassThrough();
  const events = new EventEmitter();
  let starts = 0, owned, stages = [];
  const worker = {launch: async () => {
    starts++;
    owned = await launch();
    const context = await owned.newContext();
    await context.route("**/*", fixture);
    return owned;
  }};
  const send = packet => input.write(JSON.stringify(packet) + "\n");
  await serve(worker, input, msg => {
    if (msg.stage) {
      stages.push(msg.stage);
      if (msg.id === "stop" && msg.stage === "video") send({op:"cancel",id:msg.id});
      else send({op:"continue", id:msg.id, ticket:msg.ticket});
    } else events.emit(msg.id, msg);
  });
  async function ask(id, mode) {
    stages = [];
    const reply = once(events, id);
    send({id, op:"search", mode, query:"fiets", chrome:process.argv[3]});
    return (await reply)[0];
  }
  try {
    assert.equal((await ask("one","google")).result.kind, "results");
    assert.equal((await ask("stop","youtube")).error, "stopped");
    assert.equal((await ask("two","youtube")).result.url, watch(video));
    assert.equal(starts, 1);
    assert.equal(owned.contexts()[0].pages().length, 2);
    assert.ok(stages.includes("video"));
    await owned.close();
    assert.equal((await ask("three","google")).result.kind, "results");
    assert.equal(starts, 2);
  } finally {
    input.end();
    await owned?.close();
  }
}
module.exports.chromium = {launch: async options => {
  const browser = await chromium.launch(options);
  const context = await browser.newContext({locale:"nl-NL"});
  await context.route("**/*", fixture);
  return browser;
}};
if (require.main === module) run().catch(error => { console.error(error); process.exitCode = 1; });
