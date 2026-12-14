"""Every page at five widths, light and dark: boxes on top of each other, over their panel's edge, or cut text.

    uv run --with playwright python scripts/layout_check.py --url http://127.0.0.1:4173 --static   # without --static: a running app
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from collections import defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

WIDTHS = (900, 1024, 1280, 1440, 1920)
THEMES = ("light", "dark")
SECTIONS = ("fields", "data", "connectors", "outputs", "model")
PDF = "application/pdf"

# Run in the page: (a) overlapping labelled boxes, (b) boxes or text over their panel's edge, (c) cut or wrapped labels.
CHECK = """() => {
  const TOL = 1;
  const root = document.querySelector("dialog[open]") || document.body;
  const LABELLED = "button, a[href], input, select, textarea, [role=tab], [role=note], label, .status, .src, .atts__tag, .flagmark, .flagcount, .health, .ctab__count, kbd";
  const CHIPS = "button, .btn, [role=tab], .status, .src, .atts__tag, .flagmark, .flagcount, .health, .ctab__count, kbd";
  const PANELS = ".card, .abar, .strip, .topbar, dialog[open], .otool, .fbox, .btn, .ctab, .status, .health, .input, .filter, .atts__item, .past__scroll, .pdf, .pdf__page";
  const SKIP = "option, datalist, script, style, template, .sr-only";
  const found = new Set();

  // Rendered and seen: not hidden, transparent, in a closed <details> or screen-reader only.
  const shown = (e) => !e.closest(SKIP) && e.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  // A box as far as it can be seen: cut by each clipping ancestor from `from` up to `stop`, and by the window.
  const cut = (r, from, stop) => {
    let { left, top, right, bottom } = r;
    for (let a = from; a && a !== stop && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a), c = a.getBoundingClientRect();
      if (s.overflowX !== "visible") { left = Math.max(left, c.left); right = Math.min(right, c.right); }
      if (s.overflowY !== "visible") { top = Math.max(top, c.top); bottom = Math.min(bottom, c.bottom); }
      if (a.matches("dialog[open]")) break;
    }
    left = Math.max(left, 0); top = Math.max(top, 0); right = Math.min(right, innerWidth); bottom = Math.min(bottom, innerHeight);
    return right - left > TOL && bottom - top > TOL ? { left, top, right, bottom } : null;
  };
  const name = (e) => {
    const text = (e.getAttribute("aria-label") || e.textContent || e.getAttribute("placeholder") || "").trim().replace(/\\s+/g, " ").slice(0, 32);
    const cls = typeof e.className === "string" && e.className.trim() ? "." + e.className.trim().split(/\\s+/)[0] : "";
    return e.tagName.toLowerCase() + cls + (text ? ` "${text}"` : "");
  };
  const textRects = (node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    return [...range.getClientRects()].filter((r) => r.width > 0 && r.height > 0);
  };
  const texts = (el) => {
    const out = [];
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let t = walk.nextNode(); t; t = walk.nextNode()) if (t.textContent.trim() && t.parentElement && shown(t.parentElement)) out.push(t);
    return out;
  };

  // (a) Labelled boxes on top of each other; a label and its own control may touch.
  const boxes = [...root.querySelectorAll(LABELLED)].filter(shown)
    .map((e) => ({ e, box: cut(e.getBoundingClientRect(), e.parentElement, null) })).filter((x) => x.box);
  const own = (p, q) => p.contains(q) || q.contains(p) || (p.htmlFor && p.htmlFor === q.id) || (q.htmlFor && q.htmlFor === p.id);
  for (let i = 0; i < boxes.length; i++)
    for (let j = i + 1; j < boxes.length; j++) {
      const p = boxes[i], q = boxes[j];
      if (own(p.e, q.e)) continue;
      const w = Math.min(p.box.right, q.box.right) - Math.max(p.box.left, q.box.left);
      const h = Math.min(p.box.bottom, q.box.bottom) - Math.max(p.box.top, q.box.top);
      if (w > TOL && h > TOL) found.add(`(a) ${name(p.e)} overlaps ${name(q.e)}`);
    }

  // (b) Text, labelled boxes and panels over the edge of the panel around them. A field's label sits on its box's top line on purpose.
  const panelOf = (node) => {
    for (let a = node.parentElement; a && a !== document.documentElement; a = a.parentElement) if (a.matches(PANELS)) return a;
    return null;
  };
  const scrolls = (e) => /auto|scroll/.test(getComputedStyle(e).overflowX + getComputedStyle(e).overflowY);
  const over = (r, from, panel, what) => {
    const box = cut(r, from, scrolls(panel) ? panel.parentElement : panel);
    if (!box) return;
    const p = panel.getBoundingClientRect();
    const by = Math.max(p.left - box.left, box.right - p.right, p.top - box.top, box.bottom - p.bottom);
    if (by > TOL) found.add(`(b) ${what} goes over the edge of ${name(panel)}`);
  };
  const onLine = (node, panel) => panel.matches(".fbox") && (node.parentElement?.closest(".fbox__label") || node.matches?.(".fbox__label"));
  for (const t of texts(root)) {
    const panel = panelOf(t);
    if (panel && shown(panel) && !onLine(t, panel)) for (const r of textRects(t)) over(r, t.parentElement, panel, `text "${t.textContent.trim().slice(0, 32)}"`);
  }
  for (const e of [...root.querySelectorAll(LABELLED), ...root.querySelectorAll(PANELS)]) {
    const panel = panelOf(e);
    if (panel && shown(e) && shown(panel) && !onLine(e, panel)) over(e.getBoundingClientRect(), e.parentElement, panel, name(e));
  }

  // (c) Chips, tabs, badges and buttons: their text on one line, inside their box (an inline chip is its text).
  for (const e of root.querySelectorAll(CHIPS)) {
    if (!shown(e) || !cut(e.getBoundingClientRect(), e.parentElement, null)) continue;
    const b = e.getBoundingClientRect(), rows = [];
    const inner = { left: b.left + e.clientLeft, top: b.top + e.clientTop, right: b.left + e.clientLeft + e.clientWidth, bottom: b.top + e.clientTop + e.clientHeight };
    let spills = false;
    for (const t of texts(e))
      for (const r of textRects(t)) {
        if (e.clientWidth && (r.left < inner.left - TOL || r.right > inner.right + TOL || r.top < inner.top - TOL || r.bottom > inner.bottom + TOL)) spills = true;
        const row = rows.find((x) => Math.min(x.bottom, r.bottom) - Math.max(x.top, r.top) > Math.min(x.bottom - x.top, r.height) / 2);
        if (row) { row.top = Math.min(row.top, r.top); row.bottom = Math.max(row.bottom, r.bottom); }
        else rows.push({ top: r.top, bottom: r.bottom });
      }
    if (spills) found.add(`(c) ${name(e)}: its text does not fit its box`);
    if (rows.length > 1) found.add(`(c) ${name(e)} wraps onto ${rows.length} lines`);
  }
  // (c) A closed select is a button too: the width its chosen value needs, measured on a copy beside it.
  for (const sel of root.querySelectorAll("select")) {
    const option = sel.options[sel.selectedIndex];
    if (!shown(sel) || sel.multiple || !option?.text.trim()) continue;
    const probe = sel.cloneNode(false);
    probe.append(new Option(option.text));
    probe.style.cssText = "position: fixed; top: 0; left: -9999px; width: auto; min-width: 0; max-width: none; flex: none; visibility: hidden";
    sel.after(probe);
    const need = probe.getBoundingClientRect().width;
    probe.remove();
    if (need > sel.getBoundingClientRect().width + TOL) found.add(`(c) ${name(sel)} shows "${option.text}" cut`);
  }
  // (c) A short label anywhere (a number with its unit, an order number) broken over two lines.
  for (const t of texts(root)) {
    const text = t.textContent.trim();
    if (text.length > 16 || text.split(/\\s+/).length > 2) continue;
    const tops = new Set(textRects(t).map((r) => Math.round(r.top)));
    if (tops.size > 1) found.add(`(c) "${text}" in ${name(t.parentElement)} breaks over ${tops.size} lines`);
  }
  return [...found];
}"""


class Site:
    """The app under check: a running one, or the static demo, which routes by hash and reads exported files."""

    def __init__(self, url: str, static: bool) -> None:
        self.url, self.static = url.rstrip("/"), static

    def api(self, path: str) -> dict:
        target = f"{self.url}/demo/api{path}.json" if self.static else f"{self.url}/api{path}"
        with urllib.request.urlopen(target, timeout=15) as response:
            return json.load(response)

    def route(self, path: str) -> str:
        return f"{self.url}/#{path}" if self.static else f"{self.url}{path}"


def click_tab(label: str, ready: str) -> Callable[[Page], bool]:
    def act(page: Page) -> bool:
        # a hash route can still be loading its order when the tab is first clicked, so click again until it shows
        for attempt in range(3):
            page.get_by_role("tab", name=label).first.click()
            try:
                page.wait_for_selector(ready, timeout=10_000)
                return True
            except PlaywrightTimeout:
                if attempt == 2:
                    raise
        return True
    return act


def open_new_order(page: Page) -> bool:
    button = page.get_by_role("button", name="New order")
    if button.is_disabled():
        return False
    button.click()
    page.wait_for_selector("dialog[open]", timeout=5_000)
    return True


def pages(site: Site) -> Iterator[tuple[str, str, Callable[[Page], bool] | None]]:
    """Each page: its name, its route (empty when the data has no such order) and what to open on it first."""
    details = [site.api(f"/orders/{o['id']}") for o in site.api("/orders")["items"]]
    pdf = next((d["id"] for d in details
                if any(a["content_type"] == PDF and a["size"] > 1000 for a in d["mail"]["attachments"])), None)
    several = next((d["id"] for d in details if d["order_count"] > 1), None)
    not_order = next((d["id"] for d in details if d["status"] == "not_order"), None)
    yield "orders", "/", None
    yield "review-pdf", f"/orders/{pdf}" if pdf else "", click_tab("Attachments", ".pdf__page canvas")
    yield "review-several", f"/orders/{several}" if several else "", None
    yield "review-past-orders", f"/orders/{several}" if several else "", click_tab("Past orders", ".past")
    yield "review-not-order", f"/orders/{not_order}" if not_order else "", None
    yield "typed-order", "/orders/new", None
    yield "new-order-dialog", "/", open_new_order
    for section in SECTIONS:
        yield f"settings-{section}", f"/settings/{section}", None
    yield "results", "/results", None


def widths_of(spec: str) -> list[int]:
    """Widths as 900,1024 or as a range with a step, 900-1920:40, both ends included."""
    widths: set[int] = set()
    for part in filter(None, spec.split(",")):
        span, _, step = part.partition(":")
        low, _, high = span.partition("-")
        first, last = int(low), int(high or low)
        widths.update(range(first, last, int(step or 20)), {last})
    return sorted(widths)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--static", action="store_true", help="the static demo build")
    parser.add_argument("--shots", help="a folder for screenshots in light, at --shot-widths")
    parser.add_argument("--shot-widths", default="900,1440")
    parser.add_argument("--prefix", default="", help="put before each screenshot's name")
    parser.add_argument("--widths", default=",".join(map(str, WIDTHS)), help="900,1024 or a range, 900-1920:40")
    parser.add_argument("--themes", default=",".join(THEMES))
    args = parser.parse_args()
    site = Site(args.url, args.static)
    widths = widths_of(args.widths)
    shot_widths = {int(w) for w in args.shot_widths.split(",") if w}
    if args.shots:
        Path(args.shots).mkdir(parents=True, exist_ok=True)
    findings: dict[str, set[str]] = defaultdict(set)
    skipped: list[str] = []
    checked = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for theme in args.themes.split(","):
            context = browser.new_context(viewport={"width": widths[0], "height": 900}, color_scheme=theme)
            context.add_init_script(f"localStorage.setItem('sub-qperator-theme', '{theme}')")
            page = context.new_page()
            for name, route, act in pages(site):
                if not route:
                    skipped.append(f"{name}: none in this data")
                    continue
                page.set_viewport_size({"width": widths[0], "height": 900})
                page.goto(site.route(route), wait_until="networkidle")
                page.wait_for_timeout(500)
                if act and not act(page):
                    skipped.append(f"{name}: not available here")
                    continue
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 900})
                    page.wait_for_timeout(700)
                    for finding in page.evaluate(CHECK):
                        findings[finding].add(f"{name} {width} {theme}")
                    checked += 1
                    if args.shots and theme == "light" and width in shot_widths:
                        page.screenshot(path=str(Path(args.shots) / f"{args.prefix}{name}-{width}.png"))
            context.close()
        browser.close()
    for note in dict.fromkeys(skipped):
        print(f"skipped {note}")
    print(f"{len(findings)} findings in {checked} page views")
    for finding, where in sorted(findings.items()):
        views = sorted(where, key=lambda w: (w.split()[0], int(w.split()[1]), w.split()[2]))
        print(f"  {finding}\n      {', '.join(views)}")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
