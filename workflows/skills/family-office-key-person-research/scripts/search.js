// Browser search utility for family office research
// Usage in node_repl:
//   const { search, readPage, setupBrowser } = await import("...scripts/search.js");

let _browser = null;
let _tab = null;

export async function setupBrowser() {
  const { setupBrowserRuntime } = await import("/Users/x/.codex/plugins/cache/openai-bundled/browser/26.611.61753/scripts/browser-client.mjs");
  await setupBrowserRuntime({ globals: globalThis });
  _browser = await agent.browsers.get("iab");
}

export async function _ensureBrowser() {
  if (!_browser) await setupBrowser();
}

export async function search(query, opts = {}) {
  await _ensureBrowser();
  _tab = await _browser.tabs.new();
  var hl = opts.lang || "en";
  var url = "https://www.google.com/search?q=" + encodeURIComponent(query) + "&hl=" + hl;
  await _tab.goto(url);
  await _tab.playwright.waitForLoadState({ state: "domcontentloaded" });
  await _tab.playwright.waitForTimeout(2000);
  return await _tab.playwright.locator("body").innerText();
}

// Search in Chinese
export async function searchCN(query) {
  return await search(query, { lang: "zh-CN" });
}

// Read a specific page (Wikipedia, official site, etc)
export async function readPage(url) {
  await _ensureBrowser();
  if (!_tab) _tab = await _browser.tabs.new();
  await _tab.goto(url);
  await _tab.playwright.waitForLoadState({ state: "domcontentloaded" });
  await _tab.playwright.waitForTimeout(2000);
  return await _tab.playwright.locator("body").innerText();
}

// Format source citation
export function cite(name, url, type, confidence) {
  return { name, url, type, confidence };
}
