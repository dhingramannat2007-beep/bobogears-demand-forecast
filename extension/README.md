# BOBO Gears Sync (Chrome extension)

Fetches Blinkit reports from Seller Hub while you're logged in there, and sends
them to your BoboGears forecast app. No downloads, no uploads.

**What it does every morning at 7 AM** (or as soon as Chrome opens, if it was closed):
1. Opens Seller Hub in a pinned background tab.
2. Presses **Inventory > Bulk reports > Download Stock on Hand**, and **Performance >
   Sales > Reports** (last 7 days), the same buttons you would press.
3. Catches each file, sends it to the app, and removes Chrome's copy from Downloads.
4. Closes the tab. A red **!** on the icon means something went wrong, most often
   that Seller Hub logged you out. Log in again and press **Sync now**.

**Min/Max limits:** open Seller Hub's Product quantity page for a warehouse, click the
extension, and press **Send Min/Max from this page**.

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
