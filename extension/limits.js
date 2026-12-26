// Reads the Min/Max limits from Seller Hub's "Ship to Blinkit > Product quantity"
// page. Same logic as the "Get Blinkit Limits" bookmarklet, but the warehouse
// name is read from the page when possible instead of typed by hand.
// This function runs inside the Seller Hub tab, so it can't use imports.
export function readLimitsFromPage() {
  const rows = document.querySelectorAll("tr.ant-table-row");
  const out = [];
  rows.forEach((r) => {
    const u = r.querySelector('input[name$=".upcId"]');
    if (!u) return;
    const n = r.querySelector('input[name$=".productName"]');
    const t = r.querySelectorAll("td");
    const x = r.innerText;
    out.push({
      upc: u.value,
      product: n ? n.value : "",
      stock: t.length >= 4 ? t[3].innerText.trim() : "",
      min: (x.match(/Minimum\s*units:\s*(\d+)/i) || [])[1] || "",
      max: (x.match(/Maximum\s*units:\s*(\d+)/i) || [])[1] || "",
    });
  });
  // Best guess at the chosen warehouse: the selected value of a dropdown on the page.
  // To be confirmed against a Seller Hub screenshot.
  const picked = [...document.querySelectorAll(".ant-select-selection-item")]
    .map((e) => e.innerText.trim()).filter(Boolean);
  return { rows: out, warehouseGuess: picked[0] || "", url: location.href };
}

export function limitsCsv(warehouse, rows) {
  const q = (c) => '"' + String(c).replace(/"/g, '""') + '"';
  const lines = [["Warehouse", "UPC", "Product", "CurrentStock", "Min", "Max"]]
    .concat(rows.map((r) => [warehouse, r.upc, r.product, r.stock, r.min, r.max]));
  return lines.map((l) => l.map(q).join(",")).join("\n");
}
