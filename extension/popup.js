import { decodeLinkCode, whoami, pushFile, getLink, log } from "./common.js";
import { readLimitsFromPage, limitsCsv } from "./limits.js";

const $ = (id) => document.getElementById(id);
const say = (text, bad = false) => { $("msg").textContent = text; $("msg").className = bad ? "err" : ""; };

async function show() {
  const link = await getLink();
  $("unlinked").hidden = !!link;
  $("linked").hidden = !link;
  if (!link) return;
  $("biz").textContent = link.business;
  const { lastSync, history = [] } = await chrome.storage.local.get(["lastSync", "history"]);
  $("last").textContent = lastSync ? `Last sync: ${new Date(lastSync).toLocaleString()}` : "Not synced yet. It syncs by itself every morning.";
  $("history").innerHTML = "";
  for (const h of history.slice(0, 5)) {
    const li = document.createElement("li");
    li.textContent = `${new Date(h.at).toLocaleDateString()}: ${h.message}`;
    $("history").appendChild(li);
  }
}

$("link").onclick = async () => {
  try {
    const link = decodeLinkCode($("code").value);
    const business = await whoami(link);
    if (!business) throw new Error("The app doesn't recognise this code. Make a new one.");
    await chrome.storage.local.set({ link: { ...link, business } });
    say(`Linked to ${business}.`);
    show();
  } catch (e) { say(e.message, true); }
};

$("sync").onclick = async () => {
  say("Syncing…");
  const res = await chrome.runtime.sendMessage("sync-now");
  say(res.message, !res.ok);
  show();
};

let grabbed = null;
$("limits").onclick = async () => {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readLimitsFromPage });
    if (!result.rows.length) {
      throw new Error('No products found. Open "Ship to Blinkit > Product quantity" in Seller Hub, scroll the list once, then try again.');
    }
    grabbed = result;
    $("whname").value = result.warehouseGuess;
    $("wh").hidden = false;
    say(`Found ${result.rows.length} products. Check the warehouse name, then press Send.`);
  } catch (e) { say(e.message, true); }
};

$("whsend").onclick = async () => {
  const wh = $("whname").value.trim();
  if (!wh || !grabbed) return say("Type the warehouse name first.", true);
  try {
    const link = await getLink();
    const safe = wh.replace(/[^a-z0-9]+/gi, "_");
    await pushFile(link, `blinkit_limits_${safe}.csv`, limitsCsv(wh, grabbed.rows));
    await log(`Sent Min/Max for ${wh} (${grabbed.rows.length} products).`);
    $("wh").hidden = true;
    say(`Sent Min/Max for ${wh}. Open the app to see it.`);
    show();
  } catch (e) { say(e.message, true); }
};

$("unlink").onclick = async () => {
  await chrome.storage.local.remove(["link", "lastSync", "history"]);
  say("Unlinked. Remove the link in the app too if this computer shouldn't send files any more.");
  show();
};

show();
