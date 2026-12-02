// Real Chrome and Playwright interacting with deterministic search pages.
const assert = require("node:assert/strict");
const { chromium } = require(process.argv[2]);
const { search } = require("../jesse/search_chrome.cjs");
async function run() {
  const browser = await chromium.launch({executablePath: process.argv[3], headless: true});
  try {
    const page = await browser.newPage();
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      let body = "";
      if (url.pathname === "/") {
        body = url.hostname === "www.google.com"
          ? '<form action="/search"><input name="q"></form>'
          : '<form action="/results"><input name="search_query"></form>';
      } else if (url.pathname === "/results") {
        body = '<a id="video-title" href="/watch?v=abcdefghijk">Video</a>';
      }
      return route.fulfill({contentType:"text/html", body});
    });
    assert.equal(new URL(await search(page, "google", "fiets & trein")).searchParams.get("q"), "fiets & trein");
    assert.equal(await search(page, "youtube", "video"), "https://www.youtube.com/watch?v=abcdefghijk");
  } finally { await browser.close(); }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
