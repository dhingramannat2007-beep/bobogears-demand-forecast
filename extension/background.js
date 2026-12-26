// Runs in the background. Once a day (and when Chrome starts, if a day was
// missed) it fetches each Blinkit report and sends it to the app.
import { getLink, pushFile, log } from "./common.js";
import { REPORTS } from "./reports.js";

const DAY_MS = 24 * 60 * 60 * 1000;

function next7am() {
  const t = new Date();
  t.setHours(7, 0, 0, 0);
  if (t <= new Date()) t.setDate(t.getDate() + 1);
  return t.getTime();
}

async function schedule() {
  await chrome.alarms.create("daily-sync", { when: next7am(), periodInMinutes: 24 * 60 });
}

export async function syncAll() {
  const link = await getLink();
  if (!link) return { ok: false, message: "Not linked to the app yet." };
  const done = [], skipped = [];
  for (const r of REPORTS) {
    if (!r.ready) { skipped.push(`${r.name} (not set up yet)`); continue; }
    try {
      const { filename, data } = await r.fetch();
      await pushFile(link, filename, data);
      done.push(r.name);
    } catch (e) {
      // Most often: logged out of Seller Hub.
      skipped.push(`${r.name} (${e.message})`);
    }
  }
  await chrome.storage.local.set({ lastSync: Date.now() });
  const message = (done.length ? `Sent: ${done.join(", ")}. ` : "") +
                  (skipped.length ? `Skipped: ${skipped.join("; ")}.` : "");
  await log(message || "Nothing to send.");
  return { ok: true, message };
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
