// The managed driver uses a temporary Chrome profile for a single search.
const fs = require("node:fs");
const path = require("node:path");
async function search(page, site, query) {
  const youtube = site === "youtube";
  await page.goto(youtube ? "https://www.youtube.com/" : "https://www.google.com/", { waitUntil: "domcontentloaded" });
  const field = page.locator(youtube ? 'input[name="search_query"]' : 'textarea[name="q"],input[name="q"]').first();
  await field.fill(query);
  await field.press("Enter");
  await page.waitForURL(url => youtube
    ? url.hostname === "www.youtube.com" && url.pathname === "/results"
    : url.hostname === "www.google.com" && url.pathname === "/search");
  if (youtube) {
    const video = page.locator('a#video-title[href^="/watch?v="]').first();
    await video.waitFor({ state: "visible" });
    await video.click();
    await page.waitForURL(url => url.hostname === "www.youtube.com" && url.pathname === "/watch" && url.searchParams.has("v"));
    return page.url();
  }
  return page.url();
}
async function main() {
  const { chromium } = require(path.resolve(process.argv[2]));
  const input = JSON.parse(fs.readFileSync(0, "utf8"));
  const browser = await chromium.launch({ executablePath: input.chrome, headless: true, timeout: 8000 });
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(5000);
    process.stdout.write(JSON.stringify(await search(page, input.site, input.query)));
  } finally {
    await browser.close();
  }
}
module.exports = { search };
if (require.main === module) main().catch(() => { process.exitCode = 1; });
