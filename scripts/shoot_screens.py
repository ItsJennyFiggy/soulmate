"""Capture every soulmate route + every Stitch render as PNGs for the
external (Gemini) design-alignment pass.

Usage:
    uv run --with playwright python scripts/shoot_screens.py \
        --base http://192.168.86.32:8091 --out docs/visual-qa/gemini

Outputs:
    <out>/app/<screen>-<desktop|mobile>.png     live app screenshots
    <out>/app/index.json                        per-shot overflow metrics
    <out>/stitch/<name>-<desktop|mobile>.png     docs/stitch/*.html rendered
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright

APP_ROUTES = [
    ("/", "jobs"),
    ("/jobs/1", "job1"),
    ("/jobs/2", "job2"),
    ("/jobs/3", "job3"),
    ("/search", "search-idle"),
    ("/search?q=vaundy", "search-results"),
    ("/review", "review"),
    ("/system", "system"),
    ("/system/log", "log"),
]
VIEWPORTS = [(1280, 900, "desktop"), (390, 844, "mobile")]

STITCH_SCREENS = [
    ("soulmate-jobs-desktop.html", "jobs", 1280),
    ("soulmate-jobs-mobile-mobile.html", "jobs", 390),
    ("soulmate-job-detail-42-desktop.html", "job-detail", 1280),
    ("soulmate-job-detail-42-mobile-mobile.html", "job-detail", 390),
    ("soulmate-search-desktop.html", "search", 1280),
    ("soulmate-search-mobile-mobile.html", "search", 390),
    ("soulmate-review-desktop.html", "review", 1280),
    ("soulmate-review-mobile-mobile.html", "review", 390),
    ("soulmate-system-desktop.html", "system", 1280),
    ("soulmate-system-mobile-mobile.html", "system", 390),
    ("soulmate-system-event-log-desktop.html", "log", 1280),
    ("soulmate-system-event-log-mobile-mobile.html", "log", 390),
]


async def shoot_app(base: str, out: Path) -> dict:
    report: dict = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for width, height, vlabel in VIEWPORTS:
            page = await browser.new_page(viewport={"width": width, "height": height},
                                          device_scale_factor=2)
            for path, name in APP_ROUTES:
                target = out / "app" / f"{name}-{vlabel}.png"
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    # live search pages block on the server-side slskd search, so
                    # bound the navigation and shoot whatever rendered
                    await page.goto(f"{base}{path}", wait_until="domcontentloaded", timeout=20000)
                    await page.wait_for_timeout(1200)  # let live-tail/search settle
                    await page.screenshot(path=str(target), full_page=True)
                    report[f"{name}-{vlabel}"] = await page.evaluate(
                        """() => ({ overflow: document.documentElement.scrollWidth
                                            - document.documentElement.clientWidth })"""
                    )
                except Exception as exc:
                    report[f"{name}-{vlabel}"] = {"error": repr(exc)[:120]}
            await page.close()
        await browser.close()
    return report


async def shoot_stitch(repo: Path, out: Path) -> None:
    stitch_dir = repo / "docs" / "stitch"
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for fname, name, width in STITCH_SCREENS:
            height = 900 if width >= 1000 else 844
            page = await browser.new_page(viewport={"width": width, "height": height},
                                          device_scale_factor=2)
            await page.goto((stitch_dir / fname).as_uri(), wait_until="load")
            await page.wait_for_timeout(400)
            target = out / "stitch" / f"{name}-{width}px.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            await page.screenshot(path=str(target), full_page=True)
            await page.close()
        await browser.close()


async def main_async() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8099")
    ap.add_argument("--out", default="docs/visual-qa/gemini")
    ap.add_argument("--repo", default=".")
    args = ap.parse_args()
    out = Path(args.out)
    report = await shoot_app(args.base, out)
    await shoot_stitch(Path(args.repo).resolve(), out)
    (out / "app" / "index.json").write_text(json.dumps(report, indent=2))
    print(f"wrote {len(report)} app shots + {len(STITCH_SCREENS)} stitch shots to {out}")
    bad = {k: v for k, v in report.items() if v.get("overflow", 0) > 0}
    if bad:
        print("OVERFLOW:", bad)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async()))
