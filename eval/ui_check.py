"""UI checks in a real browser (Playwright, Chromium) at a 360px-wide phone screen.

    python -m eval.ui_check                           # against http://localhost:3000 (npm run dev)
    python -m eval.ui_check --base https://haqdar-ai-two.vercel.app

Checks, on every page:
  * no sideways scroll at 360px (document wider than the screen)
  * English mode shows no Hindi (Devanagari) text, except inside elements marked lang="hi" (the हिंदी toggle)
and on specific pages:
  * / : Coverage, Helper and Family are in a menu, not in the top navigation
  * /result : the top 3 schemes and one question; the "maybe" list is hidden behind a button
  * /plan without a profile asks for details
Exit 1 if any check fails.
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from typing import List

PROFILE = {"state": "Uttar Pradesh", "age": 45, "gender": "male", "occupation": "farmer", "land_acres": 2}
P = base64.urlsafe_b64encode(json.dumps(PROFILE).encode()).decode().rstrip("=")
PAGES = ["/", "/browse", "/check", "/applications", "/rejected", "/windows", "/family", "/coverage", "/helper",
         "/helper/dashboard", "/impact", "/grievance", "/sahayak", f"/result?p={P}&l=en", f"/plan?p={P}",
         f"/future?p={P}", "/plan", "/scheme/pm-kisan", "/admin"]

# visible text outside elements that declare another language
VISIBLE_TEXT = """() => {
  const out = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const n = walk.currentNode, el = n.parentElement;
    if (!el || !n.textContent.trim()) continue;
    if (el.closest('[lang]:not([lang="en"]), script, style, noscript, option, [aria-hidden="true"]')) continue;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (!r.width || !r.height || cs.visibility === 'hidden' || cs.display === 'none') continue;
    if (el.closest('.sr-only')) continue;
    out.push(n.textContent.trim());
  }
  return out;
}"""
OVERFLOW = """() => {
  const w = document.documentElement.clientWidth;
  const wide = [...document.querySelectorAll('body *')].filter((e) => {
    const r = e.getBoundingClientRect();
    return r.right > w + 1 && getComputedStyle(e).position !== 'fixed' && r.width > 0;
  }).slice(0, 5).map((e) => e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ').slice(0, 3).join('.') : '') + ' ' + Math.round(e.getBoundingClientRect().right));
  return {scroll: document.documentElement.scrollWidth, width: w, wide};
}"""


def run(base: str, timeout_ms: int = 45000, lang: str = "en") -> List[str]:
    from playwright.sync_api import sync_playwright
    fails: List[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 360, "height": 740}, device_scale_factor=2, is_mobile=True,
                                  has_touch=True)
        ctx.add_init_script(f"localStorage.setItem('haqdar.lang', '{lang}'); localStorage.setItem('haqdar.sahayak', '0');")
        page = ctx.new_page()
        for path in PAGES:
            page.goto(base + path, wait_until="networkidle", timeout=timeout_ms)
            page.wait_for_timeout(600)
            o = page.evaluate(OVERFLOW)
            if o["scroll"] > o["width"] + 1:
                fails.append(f"{path}: sideways scroll at 360px (page {o['scroll']}px wide): {o['wide']}")
            hindi = [t for t in page.evaluate(VISIBLE_TEXT) if any("\u0900" <= ch <= "\u097f" for ch in t)]
            if hindi and lang == "en":
                fails.append(f"{path}: Hindi text in English mode: {hindi[:4]}")

        if lang != "en":               # Hindi mode: the layout checks above are the point
            browser.close()
            return fails
        # navigation: Coverage / Helper / Family live in a menu
        page.goto(base + "/", wait_until="networkidle", timeout=timeout_ms)
        top = page.locator("nav[data-testid=main-nav] > a:visible")
        hrefs = [top.nth(i).get_attribute("href") for i in range(top.count())]
        for h in ("/coverage", "/helper", "/family"):
            if h in hrefs:
                fails.append(f"/: {h} is in the top navigation (should be in the menu)")
        more = page.locator("[data-testid=nav-more]")
        if not more.count():
            fails.append("/: no menu for Coverage, Helper and Family")
        else:
            more.first.click()
            for h in ("/coverage", "/helper", "/family"):
                if not page.locator(f"[data-testid=nav-menu] a[href='{h}']:visible").count():
                    fails.append(f"/: {h} missing from the menu")

        # result: top 3 + one question, "maybe" behind a button
        page.goto(base + f"/result?p={P}&l=en", wait_until="networkidle", timeout=timeout_ms)
        page.wait_for_selector("[data-testid=top-picks], [role=alert]", timeout=timeout_ms)
        picks = page.locator("[data-testid=top-picks] [data-testid=pick]:visible").count()
        if not 1 <= picks <= 3:
            fails.append(f"/result: {picks} top picks shown (want 1-3)")
        if page.locator("[data-testid=next-question]:visible").count() != 1:
            fails.append("/result: not exactly one question shown")
        if page.locator("[data-testid=maybe-list]:visible").count():
            fails.append("/result: the 'maybe' list is open before the button is pressed")
        toggle = page.locator("[data-testid=maybe-toggle]")
        if not toggle.count():
            fails.append("/result: no button for the 'maybe' list")
        else:
            toggle.first.click()
            if not page.locator("[data-testid=maybe-list]:visible").count():
                fails.append("/result: the 'maybe' button doesn't open the list")

        # plan without a profile asks for details
        page.goto(base + "/plan", wait_until="networkidle", timeout=timeout_ms)
        page.evaluate("localStorage.removeItem('haqdar.profile')")
        page.goto(base + "/plan", wait_until="networkidle", timeout=timeout_ms)
        if not page.locator("[data-testid=plan-ask]:visible").count():
            fails.append("/plan: without a profile it doesn't ask for details")
        browser.close()
    return fails


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:3000")
    ap.add_argument("--lang", default="en", choices=["en", "hi"], help="hi: sideways-scroll checks in Hindi mode")
    args = ap.parse_args()
    fails = run(args.base.rstrip("/"), lang=args.lang)
    for f in fails:
        print("FAIL", f)
    print(f"ui_check: {len(fails)} failure(s) over {len(PAGES)} pages")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
