// Runs in the background. Once a day (and when Chrome starts, if a day was
// missed) it fetches each Blinkit report from Seller Hub and sends it to the app.
import { getLink, pushFile, log } from "./common.js";
import { REPORTS, FILE_HOST, SELLER_HUB, clickByText } from "./reports.js";

const DAY_MS = 24 * 60 * 60 * 1000;
let running = false;

function next7am() {
  const t = new Date();
  t.setHours(7, 0, 0, 0);
  if (t <= new Date()) t.setDate(t.getDate() + 1);
  return t.getTime();
}

async function schedule() {
  await chrome.alarms.create("daily-sync", { when: next7am(), periodInMinutes: 24 * 60 });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function waitForTabLoad(tabId, timeoutMs = 30000) {
  return new Promise((resolve) => {
    const done = () => { chrome.tabs.onUpdated.removeListener(onUpd); clearTimeout(t); resolve(); };
    const onUpd = (id, info) => { if (id === tabId && info.status === "complete") done(); };
    const t = setTimeout(done, timeoutMs);
    chrome.tabs.onUpdated.addListener(onUpd);
  });
}

// Resolves with the next Seller Hub report download, or null after the timeout.
function nextReportDownload(timeoutMs = 60000) {
  return new Promise((resolve) => {
    const onCreated = (item) => {
      const url = item.finalUrl || item.url;
      // Reports come from Seller Hub's S3 link; also accept any download Seller Hub starts.
      if (!FILE_HOST.test(url) && !(item.referrer || "").startsWith(SELLER_HUB)) return;
      chrome.downloads.onCreated.removeListener(onCreated);
      clearTimeout(t);
      resolve(item);
    };
    const t = setTimeout(() => { chrome.downloads.onCreated.removeListener(onCreated); resolve(null); }, timeoutMs);
    chrome.downloads.onCreated.addListener(onCreated);
  });
}

async function fetchReport(report, tabId) {
  await chrome.tabs.update(tabId, { url: report.page });
  await waitForTabLoad(tabId);
  await sleep(2000);  // let the page draw its buttons
  const download = nextReportDownload();
  for (const c of report.clicks) {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId }, func: clickByText, args: [c.text, 20000],
    });
    if (result.loggedOut) throw new Error("logged out of Seller Hub: please log in again");
    if (!result.ok) throw new Error(`couldn't find the "${c.text}" button`);
    await sleep(800);
  }
  const item = await download;
  if (!item) throw new Error("Seller Hub didn't produce the file in time");
  const res = await fetch(item.finalUrl || item.url);
  if (!res.ok) throw new Error(`couldn't fetch the file (${res.status})`);
  const data = new Uint8Array(await res.arrayBuffer());
  // We have our own copy, so take Chrome's copy out of Downloads.
  try { await chrome.downloads.cancel(item.id); } catch (e) {}
  try { await chrome.downloads.removeFile(item.id); } catch (e) {}
  try { await chrome.downloads.erase({ id: item.id }); } catch (e) {}
  return data;
}

export async function syncAll() {
  if (running) return { ok: false, message: "A sync is already running." };
  const link = await getLink();
  if (!link) return { ok: false, message: "Not linked to the app yet." };
  running = true;
  // Chrome stops idle background workers after ~30 seconds; a small call
  // every 20 seconds keeps this one awake while it waits for Seller Hub.
  const keepAwake = setInterval(() => chrome.runtime.getPlatformInfo(), 20000);
  const done = [], failed = [];
  const today = new Date().toISOString().slice(0, 10);
  let tab;
  try {
    tab = await chrome.tabs.create({ url: "about:blank", active: false, pinned: true });
    for (const r of REPORTS) {
      try {
        const data = await fetchReport(r, tab.id);
        await pushFile(link, r.filename(today), data);
        done.push(r.name);
      } catch (e) {
        failed.push(`${r.name}: ${e.message}`);
        if (/logged out/.test(e.message)) break;  // no point trying the rest
      }
    }
  } finally {
    if (tab) chrome.tabs.remove(tab.id).catch(() => {});
    clearInterval(keepAwake);
    running = false;
  }
  await chrome.storage.local.set({ lastSync: Date.now(), lastOk: failed.length === 0 });
  chrome.action.setBadgeText({ text: failed.length ? "!" : "" });
  chrome.action.setBadgeBackgroundColor({ color: "#a33" });
  const message = (done.length ? `Sent: ${done.join(", ")}. ` : "") +
                  (failed.length ? `Problems: ${failed.join("; ")}.` : "");
  await log(message || "Nothing to send.");
  return { ok: failed.length === 0, message };
}

chrome.runtime.onInstalled.addListener(schedule);
chrome.runtime.onStartup.addListener(async () => {
  await schedule();
  const { lastSync = 0 } = await chrome.storage.local.get("lastSync");
  if (Date.now() - lastSync > DAY_MS) syncAll();  // Chrome was closed at 7 AM
});
chrome.alarms.onAlarm.addListener((a) => { if (a.name === "daily-sync") syncAll(); });
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg === "sync-now") { syncAll().then(reply); return true; }
});
