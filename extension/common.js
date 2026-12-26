// Shared helpers for the popup and the background worker.
//
// Safety rules this extension follows:
//  - It never reads, stores or sends your Blinkit password, OTP or cookies.
//    It only works inside Seller Hub while you are already logged in there.
//  - It only talks to Blinkit and to your own forecast database.
//  - The link code is kept in Chrome's storage on this computer only.

// The app's link code is "BOBO-" + base64 of {u: database address, k: public key, c: secret}.
export function decodeLinkCode(text) {
  const raw = (text || "").trim().replace(/^BOBO-/, "");
  if (!raw) throw new Error("Paste the link code from the app first.");
  let obj;
  try {
    const b64 = raw.replace(/-/g, "+").replace(/_/g, "/");
    obj = JSON.parse(atob(b64 + "===".slice((b64.length + 3) % 4)));
  } catch (e) {
    throw new Error("That doesn't look like a link code. Copy it again from the app.");
  }
  if (!obj.u || !obj.k || !obj.c || !/^https:\/\/[a-z0-9-]+\.supabase\.co\/?$/.test(obj.u)) {
    throw new Error("That link code is incomplete. Make a new one in the app.");
  }
  return { url: obj.u.replace(/\/$/, ""), key: obj.k, code: obj.c };
}

async function rpc(link, fn, args) {
  const res = await fetch(`${link.url}/rest/v1/rpc/${fn}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", apikey: link.key, Authorization: `Bearer ${link.key}` },
    body: JSON.stringify(args),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error((body && body.message) || `The app said no (${res.status}).`);
  return body;
}

// Which business is this code for? Returns its name, or null if the code was removed.
export function whoami(link) {
  return rpc(link, "sync_whoami", { code: link.code });
}

function toBase64(bytes) {
  let s = "";
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) s += String.fromCharCode(...bytes.subarray(i, i + step));
  return btoa(s);
}

// Send one file to the app. `data` is a Uint8Array, ArrayBuffer or string.
export async function pushFile(link, filename, data) {
  const bytes = typeof data === "string" ? new TextEncoder().encode(data)
              : data instanceof Uint8Array ? data : new Uint8Array(data);
  return rpc(link, "sync_push", { code: link.code, filename, content_b64: toBase64(bytes) });
}

export async function getLink() {
  return (await chrome.storage.local.get("link")).link || null;
}

export async function log(message) {
  const { history = [] } = await chrome.storage.local.get("history");
  history.unshift({ at: new Date().toISOString(), message });
  await chrome.storage.local.set({ history: history.slice(0, 20) });
}
