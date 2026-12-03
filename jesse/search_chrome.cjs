// Only the four search operations below can be requested by Jesse.
const path = require("node:path");
const readline = require("node:readline");
const { randomUUID } = require("node:crypto");

function channelHandle(address) {
  const match = new URL(address, "https://www.youtube.com").pathname.match(/^\/@([^/]+)\/?$/);
  if (!match) return "";
  try {
    const handle = decodeURIComponent(match[1]);
    return /^[\p{L}\p{M}\p{N}_.-]{1,60}$/u.test(handle) ? "@" + handle : "";
  } catch { return ""; }
}

function samePage(address, expected) {
  const u = new URL(address), wanted = new URL(expected);
  return u.origin === wanted.origin && u.pathname === wanted.pathname &&
    [...wanted.searchParams].every(([key, value]) => u.searchParams.get(key) === value);
}

function key(text) {
  return text.toLowerCase().normalize("NFKC").replace(/[^\p{L}\p{N}]+/gu, "");
}

async function navigate(page, address, step) {
  await step("navigate");
  const response = await page.goto(address, { waitUntil: "domcontentloaded", timeout: 15000 });
  const url = new URL(page.url());
  if (["consent.youtube.com", "consent.google.com"].includes(url.hostname) ||
      url.hostname === "www.google.com" && url.pathname.startsWith("/sorry/")) {
    await step("consent");
    try { await page.waitForURL(u => samePage(u.href, address), { timeout: 45000, waitUntil: "domcontentloaded" }); }
    catch { throw new Error("consent"); }
  } else if (response && response.status() >= 400) {
    throw new Error("unavailable");
  }
  if (!samePage(page.url(), address)) throw new Error("changed");
}

async function openVideo(page, id, label, play, step) {
  const url = "https://www.youtube.com/watch?v=" + id;
  await navigate(page, url, step);
  const title = label || (await page.title()).replace(/ - YouTube$/, "");
  const result = {kind:"video", url, title, playing:false};
  if (!play) return result;
  await step("play");
  if (!samePage(page.url(), url)) throw new Error("changed");
  const player = page.locator(".html5-video-player:not(.ad-showing):not(.ad-interrupting)");
  const video = player.locator("video.html5-main-video").first();
  try {
    await video.waitFor({state:"attached", timeout:2200});
    const {paused, before} = await video.evaluate(el => ({paused:el.paused, before:el.currentTime}));
    if (paused) {
      const button = player.locator("button.ytp-play-button:visible").first();
      const label = await button.getAttribute("aria-label", {timeout:800});
      if (!/^(play|afspelen)\b/i.test(label || "")) return result;
      await step("play");
      if (!samePage(page.url(), url)) throw new Error("changed");
      await button.click({timeout:1000});
    }
    await page.waitForFunction(time => {
      const el = document.querySelector(".html5-video-player:not(.ad-showing):not(.ad-interrupting) video.html5-main-video");
      return el && !el.paused && !el.ended && el.readyState >= 2 && el.currentTime > time + 0.05;
    }, before, {timeout:2200});
    result.playing = true;
  } catch (error) {
    if (error.message === "stopped" || error.message === "changed" || page.isClosed()) throw error;
  }
  if (!samePage(page.url(), url)) throw new Error("changed");
  return result;
}

async function search(page, request, step = async () => {}) {
  const { mode, query, handle = "" } = request;
  if (mode === "selected" && /^[a-zA-Z0-9_-]{11}$/.test(query)) {
    return openVideo(page, query, "", request.play, step);
  }
  if (!["google", "youtube_search", "youtube", "youtube_newest"].includes(mode) ||
      typeof query !== "string" || !query.trim() || query.length > 500) throw new Error("invalid");
  const google = mode === "google", latest = mode === "youtube_newest";
  const results = new URL(google ? "https://www.google.com/search" : "https://www.youtube.com/results");
  results.searchParams.set(google ? "q" : "search_query", query);
  let channel = "";
  if (handle && channelHandle("/" + handle) === handle) channel = handle;
  let source = results.href;
  if (latest && !channel) {
    await navigate(page, source, step);
    await step("channel");
    const channels = page.locator("ytd-channel-renderer a[href*='/@'], ytd-video-renderer ytd-channel-name a[href*='/@'], yt-lockup-view-model .yt-content-metadata-view-model__metadata-row a[href*='/@']");
    await channels.first().waitFor({state:"attached", timeout:5000}).catch(() => {});
    const entries = await channels.evaluateAll(nodes => nodes.slice(0, 100).map(a => [a.href, a.textContent.trim()]));
    const hits = new Map();
    for (const [href, label] of entries) {
      if (new URL(href).origin !== results.origin) continue;
      const found = channelHandle(href);
      if (found && [found, label].some(name => key(name) === key(query))) hits.set(found.toLowerCase(), found);
    }
    if (!samePage(page.url(), source)) throw new Error("changed");
    if (hits.size !== 1) return {kind:"no_channel", url:source};
    channel = [...hits.values()][0];
  }
  if (channel && !google && mode !== "youtube_search") {
    source = "https://www.youtube.com/" + encodeURI(channel) + "/videos";
  }
  await navigate(page, source, step);
  if (google) return {kind:"results", url:source};

  await step("video");
  const cards = page.locator(channel ? "ytd-rich-grid-renderer ytd-rich-item-renderer" :
    "ytd-video-renderer, yt-lockup-view-model, .yt-lockup-view-model, .yt-lockup-view-model-wiz");
  const anchors = cards.locator('a#video-title[href], a#video-title-link[href], a.yt-lockup-metadata-view-model__title[href], a.yt-lockup-metadata-view-model-wiz__title[href], h3 a[href]');
  await anchors.first().waitFor({state:"attached", timeout:5000}).catch(() => {});
  if (!samePage(page.url(), source)) throw new Error("changed");
  if (latest) {
    const chips = page.locator("yt-chip-cloud-chip-renderer, chip-cloud-chip-renderer");
    if (await chips.count()) {
      const newest = chips.filter({hasText:/^\s*(nieuwste|latest|recentste|most recent)\s*$/i}).first();
      const selected = el => el.hasAttribute("selected") || el.getAttribute("aria-selected") === "true" || !!el.querySelector('[aria-selected=true],[aria-pressed=true]');
      if (!await newest.count()) return {kind:"no_video", url:source};
      if (!await newest.evaluate(selected)) {
        const previous = await anchors.evaluateAll(nodes => nodes.slice(0, 5).map(a => a.href).join(" "));
        await step("sort");
        if (!samePage(page.url(), source)) throw new Error("changed");
        await newest.click({timeout:3000});
        // The sort button can update before the video grid does.
        const until = Date.now() + 4500;
        let changed = false;
        while (Date.now() < until) {
          const order = await anchors.evaluateAll(nodes => nodes.slice(0, 5).map(a => a.href).join(" "));
          if (order && order !== previous && await newest.evaluate(selected)) { changed = true; break; }
          await new Promise(resolve => setTimeout(resolve, 100));
        }
        if (!changed) return {kind:"no_video", url:source};
      }
    }
  }
  if (!samePage(page.url(), source)) throw new Error("changed");
  const choices = await anchors.evaluateAll(nodes => {
    const found = [];
    for (const a of nodes.slice(0, 100)) {
      if (!a.getClientRects().length || a.closest("ytd-ad-slot-renderer,ytd-promoted-video-renderer,ytd-reel-shelf-renderer,ytd-shelf-renderer")) continue;
      const u = new URL(a.href), id = u.searchParams.get("v");
      if (u.origin !== "https://www.youtube.com" || u.pathname !== "/watch" || !/^[\w-]{11}$/.test(id || "")) continue;
      const title = (a.getAttribute("title") || a.textContent || a.getAttribute("aria-label") || "").trim();
      if (title && !found.some(video => video.id === id)) found.push({id, title:title.slice(0, 160)});
      if (found.length === 5) break;
    }
    return found;
  });
  if (mode === "youtube_search") return {kind:"results", url:source, choices};
  const [video] = choices;
  if (!video) return {kind:"no_video", url:source};
  return openVideo(page, video.id, video.title, request.play, step);
}

// A checkpoint must be acknowledged by the app before a navigation starts. Each
// request owns one new tab; stopping it leaves other tabs and personal Chrome alone.
async function serve(chromium, input = process.stdin, send = msg => process.stdout.write(JSON.stringify(msg) + "\n")) {
  const lines = readline.createInterface({input});
  const jobs = new Map();
  let browser, active, closing = false, chain = Promise.resolve();
  async function run(cmd, job) {
    if (closing || job.stopped) return;
    active = job;
    const step = stage => new Promise((resolve, reject) => {
      if (job.stopped) return reject(new Error("stopped"));
      const ticket = randomUUID();
      job.gate = {ticket, resolve, reject};
      send({id:cmd.id, stage, ticket});
    });
    try {
      await step("chrome");
      if (!browser?.isConnected()) browser = await chromium.launch({executablePath:cmd.chrome, headless:false, timeout:12000});
      if (job.stopped) throw new Error("stopped");
      if (!browser.contexts().length) await browser.newContext({locale:"nl-NL",acceptDownloads:false});
      job.page = await browser.contexts()[0].newPage();
      if (job.stopped) throw new Error("stopped");
      await job.page.bringToFront();
      const result = await search(job.page, cmd, step);
      send({id:cmd.id, result});
    } catch (e) {
      const known = ["invalid","consent","changed","unavailable","stopped"];
      send({id:cmd.id, error:known.includes(e.message) ? e.message : job.page?.isClosed() ? "closed" : "unavailable"});
    } finally {
      if (job.stopped) await job.page?.close().catch(() => {});
      active = null;
    }
  }
  function stop(job) {
    if (!job) return;
    job.stopped = true;
    job.gate?.reject(new Error("stopped"));
    job.page?.close().catch(() => {});
  }
  lines.on("line", line => {
    let cmd;
    try { cmd = JSON.parse(line); } catch { return; }
    if (cmd.op === "search") {
      const job = {id:cmd.id, stopped:false, page:null, gate:null};
      jobs.set(cmd.id, job);
      chain = chain.then(() => run(cmd, job)).finally(() => jobs.delete(cmd.id));
    }
    if (cmd.op === "cancel") stop(jobs.get(cmd.id));
    if (cmd.id !== active?.id) return;
    if (cmd.op === "continue" && active.gate?.ticket === cmd.ticket) {
      active.gate.resolve(); active.gate = null;
    }
  });
  lines.on("close", async () => { closing = true; jobs.forEach(stop); await chain; await browser?.close(); });
}
module.exports = {search, serve};
if (require.main === module) serve(require(path.resolve(process.argv[2])).chromium);
