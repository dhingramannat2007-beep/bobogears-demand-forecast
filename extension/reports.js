// How each Blinkit report is fetched from Seller Hub (mapped 26 Dec 2026).
//
// Seller Hub builds a report when you press its download button, waits a few
// seconds, then downloads the finished file from a short-lived Amazon S3 link
// (seller-hub.s3.ap-southeast-1.amazonaws.com). The extension:
//   1. opens the Seller Hub page in a background tab,
//   2. presses the same button you would (so it uses your existing login;
//      this code never reads cookies, tokens or passwords),
//   3. catches the download link, fetches the file and sends it to the app,
//   4. removes the copy from your Downloads list so it doesn't pile up.

export const SELLER_HUB = "https://seller.blinkit.com";
export const FILE_HOST = /^https:\/\/seller-hub\.s3\.[a-z0-9-]+\.amazonaws\.com\//;

export const REPORTS = [
  {
    id: "inventory",
    name: "Inventory report",
    page: `${SELLER_HUB}/dashboard/inventory?inventory=stock_in_hand`,
    // Bulk reports > Download Stock on Hand
    clicks: [{ text: "Bulk reports" }, { text: "Download Stock on Hand" }],
    filename: (d) => `InventoryData_${d}.xlsx`,
  },
  {
    id: "sales",
    name: "Sales report (last 7 days)",
    page: `${SELLER_HUB}/dashboard/performance?performance=sales_performance`,
    // The Reports button downloads orders for the date filter on the page,
    // which is "Last 7 days" by default. Orders already saved are skipped by
    // the app, so overlapping weeks are harmless.
    clicks: [{ text: "Reports" }],
    filename: (d) => `sales_summary_${d}.xlsx`,
  },
];

// Runs inside the Seller Hub tab (no imports allowed here). Waits for a
// button or menu item with this exact text, then clicks it.
export async function clickByText(text, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  const find = () => [...document.querySelectorAll("button, [role=menuitem], li, a, span, div")]
    .filter((e) => e.offsetParent !== null && e.innerText && e.innerText.trim() === text)
    .sort((a, b) => a.querySelectorAll("*").length - b.querySelectorAll("*").length)[0];
  while (Date.now() < deadline) {
    const el = find();
    if (el) {
      (el.closest("button, [role=menuitem], li, a") || el).click();
      return { ok: true };
    }
    // The login page means the seller has been logged out.
    if (/login|signin/i.test(location.pathname) || document.querySelector("input[type=tel]")) {
      return { ok: false, loggedOut: true };
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  return { ok: false, notFound: text };
}
