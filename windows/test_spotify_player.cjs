// A visible Chrome window on the Windows runner. Only the server response is a fixture.
const {chromium} = require(process.argv[2]);
const readline = require("node:readline");
(async () => {
  const browser = await chromium.launch({executablePath:process.argv[3],headless:false,
    args:["--force-renderer-accessibility"]});
  try {
    const page = await browser.newPage();
    await page.route("**/*", route => route.fulfill({contentType:"text/html", body:`
      <title>Spotify testspeler</title>
      <main><button aria-label="Next" onclick="document.title='Verkeerde knop'">Next</button></main>
      <section aria-label="Player controls" role="group">
      <button onclick="document.title='Vorig lied'">Previous</button>
      <button onclick="this.textContent=this.textContent==='Pause'?'Play':'Pause'">Pause</button>
      <button onclick="document.title='Tweede lied'">Next</button></section>`}));
    const input = readline.createInterface({input:process.stdin});
    for await (const hostname of input) {
      await page.goto("https://" + hostname + "/");
      await page.bringToFront();
      console.log("ready");
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
