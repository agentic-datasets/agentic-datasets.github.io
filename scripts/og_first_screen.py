#!/usr/bin/env python3
"""Render a site's 1200x630 link-preview card (og:image): its own first screen, as visitors land on it.

    python3 scripts/og_first_screen.py URL OUT [--scale 1.2] [--wait 2] [--click "Button name"] [--gl]

Opens URL at --scale x 1200x630 in a headless Chrome (light theme; --gl adds a software GL for
pages that draw with WebGL), blocks analytics so the capture is not counted as a visit, waits
--wait seconds, presses --click if given, takes the viewport and scales it to 1200x630. Refuses an
image on the first screen that did not load, any element with text of its own cut by the bottom
edge of the frame (canvas and SVG labels, and text a panel clips inside the frame, aside), a nearly blank screen, or an output that is not 1200x630.
"""
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageStat
from playwright.sync_api import sync_playwright


def arg(name, default):
    return type(default)(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


url, out = sys.argv[1], Path(sys.argv[2])
scale, wait, click = arg("--scale", 1.0), arg("--wait", 2.0), arg("--click", "")
W, H = round(1200 * scale), round(630 * scale)
flags = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] if "--gl" in sys.argv else []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"),
                          args=flags + ["--mute-audio"])
    pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1, color_scheme="light")
    for pattern in ("**/*goatcounter*", "**/gc.zgo.at/**", "**/*plausible*", "**/*google-analytics*"):
        pg.route(pattern, lambda r: r.abort())
    pg.goto(url, wait_until="networkidle")
    pg.evaluate("document.fonts.ready")
    pg.wait_for_timeout(int(wait * 1000))
    if click:
        button = pg.get_by_role("button", name=click, exact=True)
        if button.count() != 1:
            sys.exit(f"refusing: {button.count()} buttons named {click!r}")
        button.click()
        pg.wait_for_timeout(2500)
    problems = pg.evaluate("""([W, H]) => {
      const out = [];
      for (const i of document.images) { const r = i.getBoundingClientRect();
        if (r.top < H && r.bottom > 0 && r.width && (!i.complete || i.naturalWidth === 0)) out.push('image not loaded: ' + i.src); }
      for (const el of document.querySelectorAll('body *')) {
        if (el.closest('svg, canvas') || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
        if (cs.visibility === 'hidden' || cs.display === 'none') continue;
        if (!(r.height && r.top < H && r.bottom > H)) continue;
        // Text a scrolling or clipping panel cuts inside the frame is the app's own design, not the frame's.
        let a = el.parentElement, clipped = false;
        for (; a && a !== document.body; a = a.parentElement) {
          const c = getComputedStyle(a);
          if (/(auto|scroll|hidden|clip)/.test(c.overflowY + c.overflow) && a.getBoundingClientRect().bottom <= H + 1) { clipped = true; break; }
        }
        if (!clipped) out.push('text cut by the bottom edge: ' + el.textContent.trim().slice(0, 40));
      }
      return out; }""", [W, H])
    if problems:
        sys.exit("refusing: " + "; ".join(problems[:4]))
    shot = out.with_suffix(".tmp.png")
    pg.screenshot(path=str(shot))
    b.close()
im = Image.open(shot).convert("RGB").resize((1200, 630), Image.LANCZOS)
shot.unlink()
spread = ImageStat.Stat(im.convert("L")).stddev[0]
if spread < 12:
    sys.exit(f"refusing: a nearly blank screen (spread {spread:.1f})")
out.parent.mkdir(parents=True, exist_ok=True)
im.save(out, optimize=True)
print(f"wrote {out} (1200, 630) {out.stat().st_size // 1024} KB at scale {scale}, spread {spread:.1f}")
