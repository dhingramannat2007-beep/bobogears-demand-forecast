// Where each Blinkit report comes from in Seller Hub.
//
// NOT MAPPED YET: these need a look at Seller Hub's report pages (what the
// Download button really calls). Until then, each one reports "not set up"
// and the sync skips it. Each `fetch` gets called from the background worker,
// which can use the seller's existing Seller Hub login (cookies stay in
// Chrome; this code never reads them).
export const REPORTS = [
  {
    id: "inventory",
    name: "Inventory report",
    ready: false,
    async fetch() { throw new Error("not set up yet"); },
  },
  {
    id: "sales",
    name: "Sales report",
    ready: false,
    async fetch() { throw new Error("not set up yet"); },
  },
];
