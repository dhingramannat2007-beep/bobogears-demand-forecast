# BOBO Gears Sync (Chrome extension)

Fetches Blinkit reports from Seller Hub while you're logged in there, and sends
them to your BoboGears forecast app. No downloads, no uploads.

**Status:** linking and "Send Min/Max from this page" work. The daily fetch of the
sales and inventory reports is waiting on a look at Seller Hub's report pages
(see `reports.js`).

## Install (until it's on the Chrome Web Store)
1. Download this repo (Code > Download ZIP) and unzip it.
2. In Chrome, open `chrome://extensions` and switch on **Developer mode** (top right).
3. Click **Load unpacked** and pick the `extension` folder.
4. Pin it: puzzle-piece icon > pin **BOBO Gears Sync**.

## Link it (once)
1. In the forecast app's sidebar, open **Connect the Chrome extension** and click **Make a link code**.
2. Click the extension icon, paste the code, click **Link**.

## What it never does
- It never asks for, reads or stores your Blinkit password, OTPs or cookies.
- It only talks to Blinkit and to your own forecast database.
