"""
BoboGears automation — STEP 1: session bootstrap + login gate.

What this file does (and deliberately does NOT do):
  ✔ Opens a browser that REMEMBERS your Blinkit login between runs
  ✔ Checks whether we're still logged in
  ✔ If the session died, opens a real window and waits for YOU to do the OTP
  ✘ Does NOT scrape anything yet
  ✘ Does NOT ever type your password or OTP  (that's yours, always)
  ✘ Does NOT ever click "Save & continue"    (no orders, ever)

Run it with:      python session.py
Run it visibly:   python session.py --show     (opens a window so you can watch)
"""

import sys
import pathlib
from playwright.sync_api import sync_playwright

# ─── Settings ─────────────────────────────────────────────────────────────────

# Where the browser keeps its cookies. This folder IS your logged-in session —
# treat it like a password. It must never go on GitHub (see the note at the end).
PROJECT_DIR = pathlib.Path.home() / "Desktop" / "bobo_gear"
PROFILE_DIR = PROJECT_DIR / ".browser_profile"

# The page we need to reach. If we can see this page's contents, we're logged in.
TARGET_URL = "https://seller.blinkit.com/dashboard/inventory/create-shipment"

# A picture of whatever the browser last saw. This is our debugging window into
# a headless browser — if something goes wrong, look at this file.
DEBUG_SHOT = PROJECT_DIR / "agent_debug.png"

# Words that only appear when we ARE logged in (from the seller hub shell)
LOGGED_IN_HINTS = [
    "Ship to Blinkit",
    "Select warehouse",
    "NG DIGITAL SOLUTIONS",
    "seller hub",
]

# Words that only appear when we are NOT logged in (login / OTP screens)
LOGGED_OUT_HINTS = [
    "Send OTP",
    "Enter OTP",
    "Login",
    "Sign in",
    "Mobile number",
]


# ─── The gate ─────────────────────────────────────────────────────────────────

def check_login(page):
    """
    Look at the current page and decide: are we logged in?

    We don't trust a single clue. We look for words that only show up when
    logged in, and words that only show up when logged out, then compare.
    Returns (verdict, evidence) where verdict is True / False / None (unsure).
    """
    try:
        page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass  # slow page is fine; we'll judge on whatever loaded

    url = page.url.lower()
    body = ""
    try:
        body = page.inner_text("body").lower()
    except Exception:
        pass

    found_in = [w for w in LOGGED_IN_HINTS if w.lower() in body]
    found_out = [w for w in LOGGED_OUT_HINTS if w.lower() in body]

    evidence = {
        "url": page.url,
        "logged_in_words_found": found_in,
        "logged_out_words_found": found_out,
    }

    # A login/signin URL is a strong "no"
    if "login" in url or "signin" in url or "otp" in url:
        return False, evidence

    if found_in and not found_out:
        return True, evidence
    if found_out and not found_in:
        return False, evidence

    # Ambiguous — say so rather than guess. Guessing here means scraping a
    # login page and producing nonsense numbers.
    return None, evidence


def report(evidence):
    print(f"    page url : {evidence['url']}")
    print(f"    logged-in clues found : {evidence['logged_in_words_found'] or 'none'}")
    print(f"    logged-out clues found: {evidence['logged_out_words_found'] or 'none'}")


# ─── Browser handling ─────────────────────────────────────────────────────────

def open_browser(pw, headless):
    """
    Launch Chrome using our own profile folder, so cookies survive between runs.
    This is the whole trick: log in once by hand, and later runs walk straight in.
    """
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE_DIR),
        headless=headless,
        viewport={"width": 1440, "height": 900},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    return ctx, page


def human_login(pw):
    """
    The handover. We never type the OTP — we open a real window, step back,
    and wait for the human to finish. Then we VERIFY rather than assume.
    """
    print()
    print("  ┌───────────────────────────────────────────────────────────┐")
    print("  │  Session expired — a login is needed.                     │")
    print("  │  A browser window is opening now.                         │")
    print("  │  Please log into Blinkit yourself (phone + OTP).          │")
    print("  │  When you can see the seller dashboard, come back here    │")
    print("  │  and press Enter.                                         │")
    print("  └───────────────────────────────────────────────────────────┘")
    print()

    ctx, page = open_browser(pw, headless=False)
    try:
        page.goto(TARGET_URL, timeout=60000)
    except Exception:
        pass

    input("  Press Enter once you are logged in... ")

    # Don't trust the Enter. Check for ourselves.
    page.goto(TARGET_URL, timeout=60000)
    verdict, evidence = check_login(page)
    page.screenshot(path=str(DEBUG_SHOT))
    ctx.close()

    return verdict, evidence


def main():
    show = "--show" in sys.argv          # run with a visible window if asked
    headless = not show

    print()
    print("BoboGears agent — step 1: session check")
    print(f"  profile folder: {PROFILE_DIR}")
    print(f"  mode: {'visible window' if show else 'headless (no window)'}")
    print()

    with sync_playwright() as pw:
        # ── First attempt: use the saved session ──────────────────────────
        print("→ Opening the shipment page with the saved session...")
        ctx, page = open_browser(pw, headless=headless)
        try:
            page.goto(TARGET_URL, timeout=60000)
        except Exception as e:
            print(f"  Could not load the page: {e}")

        verdict, evidence = check_login(page)
        page.screenshot(path=str(DEBUG_SHOT))
        ctx.close()

        report(evidence)
        print()

        if verdict is True:
            print("✅ Already logged in. The saved session is still alive.")
            print(f"   (Screenshot of what the browser saw: {DEBUG_SHOT})")
            return

        if verdict is None:
            print("🤔 Not sure whether we're logged in — the clues were mixed.")
            print(f"   Look at {DEBUG_SHOT} to see what the browser actually saw,")
            print("   and send that screenshot to Mannat so the check can be tuned.")
            return

        # ── verdict is False: hand over to the human ──────────────────────
        print("🔒 Not logged in.")
        verdict, evidence = human_login(pw)
        print()
        report(evidence)
        print()

        if verdict is True:
            print("✅ Logged in, and the session is now saved.")
            print("   Future runs should not need the OTP until it expires again.")
        else:
            print("❌ Still not logged in after the manual attempt.")
            print(f"   Check {DEBUG_SHOT} to see what the browser is looking at.")
            print("   Stopping here rather than scraping a login page.")


if __name__ == "__main__":
    main()
