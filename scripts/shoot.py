"""Screenshot the v2 routes at 1280px and 390px and report layout overflows.

Usage:
    uv run python scripts/shoot.py --base http://127.0.0.1:8099 --out /tmp/shots
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright

ROUTES = [("/", "jobs"), ("/review", "review"), ("/jobs/1", "job1"), ("/system/log", "log")]
WIDTHS = [(1280, 900, "desktop"), (390, 844, "mobile")]


async def shoot(base: str, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        for width, height, label in WIDTHS:
            page = await browser.new_page(viewport={"width": width, "height": height},
                                          device_scale_factor=2)
            for path, name in ROUTES:
                await page.goto(f"{base}{path}", wait_until="networkidle")
                await page.wait_for_timeout(250)
                target = out / f"{name}-{label}.png"
                await page.screenshot(path=str(target), full_page=True)
                metrics = await page.evaluate(
                    """() => {
                        const doc = document.documentElement;
                        const wide = [...document.querySelectorAll('body *')]
                          .map((el) => ({ tag: el.tagName, cls: el.className && String(el.className),
                                          right: Math.round(el.getBoundingClientRect().right) }))
                          .filter((el) => el.right > window.innerWidth + 1)
                          .slice(0, 6);
                        return {
                            scrollW: doc.scrollWidth,
                            innerW: window.innerWidth,
                            overflow: doc.scrollWidth > window.innerWidth + 1,
                            wide,
                        };
                    }"""
                )
                report[f"{name}-{label}"] = metrics
            await page.close()
        await browser.close()
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8099")
    parser.add_argument("--out", type=Path, default=Path("/tmp/soulmate-shots"))
    args = parser.parse_args()
    report = asyncio.run(shoot(args.base, args.out))
    print(json.dumps(report, indent=2))
    bad = [name for name, m in report.items() if m["overflow"]]
    print("OVERFLOW:", bad or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
