from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.seed_mock import seed  # noqa: E402


@pytest.fixture
def web_app(settings, dbp, monkeypatch):
    """The merged app, with mock clients and the v2 templates picked up."""
    from app import mock as mockmod
    from app.web import app as webapp

    seed(dbp)
    settings.mock = True
    mockmod.set_enabled(True)
    monkeypatch.setattr(webapp, "get_settings", lambda: settings)
    app = webapp.create_app()
    yield app
    mockmod.set_enabled(False)


@pytest.fixture
async def client(web_app):
    transport = ASGITransport(app=web_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_v2_routes_render(client: AsyncClient):
    for path in ["/", "/jobs/1", "/search", "/review", "/system", "/system/log"]:
        response = await client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code}\n{response.text[:800]}"

    jobs = await client.get("/")
    assert "jobs-table" in jobs.text
    for name in ("Vida", "Super Mario Galaxy", "BLACK TORCH", "Sherbert Island", "Vaundy"):
        assert name in jobs.text, f"missing seeded job {name!r}"
    assert "Needs Review" in jobs.text
    assert "data-bucket-filter" in jobs.text

    detail = await client.get("/jobs/6")
    assert "Vaundy - way out" in detail.text or "way out" in detail.text
    assert "Enrich &amp; Import Plan" in detail.text
    assert "Query plan JSON" in detail.text

    review = await client.get("/review")
    assert "Unsure — sent to review" in review.text
    # ABSTAIN is never selectable (spec §4C) — it only appears as the reason label
    assert 'value="ABSTAIN"' not in review.text
    assert "Model ABSTAIN" in review.text
    assert 'name="choice"' in review.text
    assert "Apply &amp; Re-plan" in review.text

    search = await client.get("/search?q=vaundy")
    assert search.status_code == 200
    assert "lossless_jp" in search.text
    assert "AI PICK" in search.text
    assert "data-file-drawer" in search.text
    assert "Enqueue Selected (0)" in search.text

    # pass 2: no heading block, want rows never repeat the prompt (J-8, J-7)
    assert '<h1 class="page-title">Jobs</h1>' not in jobs.text
    assert "want · no plan yet" in jobs.text

    # pass 2: one budget+providers panel, % used, cap marker (A-1, A-2, A-3)
    system = await client.get("/system")
    assert "Export Eval Set" in system.text
    assert "systemone" in system.text
    assert "LLM budget &amp; providers" in system.text
    assert "% used" in system.text
    assert 'data-panel="budget"' in system.text
    assert 'data-panel="paths"' in system.text
    assert 'data-panel="routing"' in system.text
    assert "bar-cap" in system.text
    assert 'class="runtime-dot"' in system.text

    log = await client.get("/system/log?level=ERROR&item_id=4")
    assert "run_failed" in log.text
    assert 'class="tail-toggle"' in log.text          # L-7: status pill
    assert 'class="log-copy"' in log.text             # L-4b: icon-only copy
    assert (await client.get("/jobs/999")).status_code == 404

    css = await client.get("/static/v2.css")
    assert css.status_code == 200
    assert "--canvas: #0F1115" in css.text
    js = await client.get("/static/v2.js")
    assert js.status_code == 200


async def test_v2_review_has_no_preselected_choice(client: AsyncClient):
    review = await client.get("/review")
    assert "checked" not in review.text
    assert "data-apply disabled" in review.text


def test_v2_templates_are_in_place():
    templates = REPO / "app" / "web" / "templates"
    for name in ("jobs.html", "job.html", "search.html", "review.html", "system.html", "log.html"):
        assert (templates / name).is_file(), name
    assert (REPO / "app" / "web" / "static" / "v2.css").is_file()


async def test_review_optionless_cards_have_no_apply(client: AsyncClient):
    review = await client.get("/review")
    html = review.text
    assert "No fixed options — see job detail" in html
    card = html.split('data-task="romanize"', 1)[1].split("</article>", 1)[0]
    assert "data-apply" not in card
    assert "Choose an option to apply" not in card
    assert 'href="/jobs/3"' in card


async def test_review_lyrics_card_has_snippet_and_opt_out(client: AsyncClient):
    html = (await client.get("/review")).text
    card = html.split('data-task="lyrics_match"', 1)[1].split("</article>", 1)[0]
    assert 'value="none"' in card
    assert "No lyrics for this track" in card
    assert "mock synced lyric line" in card      # snippet from the stored payload
    assert "3:28" in card                         # candidate duration (208s)
    assert "01. Groooovy.flac" in card            # the track being matched


async def test_review_card_shows_the_full_job_name(client: AsyncClient):
    html = (await client.get("/review")).text
    full = "[2026.07.03] BLACK TORCH ED Groooovy [FLAC 48kHz/24bit]"
    assert full in html
    assert "[2026.07.03] BLACK TORCH ED Groooovy…" not in html


async def test_job_detail_pipeline_uses_full_words_and_durations(client: AsyncClient):
    html = (await client.get("/jobs/1")).text
    assert "Acquire <span" in html and "Enrich <span" in html and "Import <span" in html
    assert "(Complete)" in html
    assert "Acq ·" not in html.split('class="pipeline-strip"', 1)[1].split("</div>", 1)[0]
    assert "3:17" in html  # tags length_s 197 -> m:ss in the file table


async def test_event_log_json_is_pretty_printed_and_collapsed(client: AsyncClient):
    html = (await client.get("/system/log")).text
    assert "<pre class=\"json log-json mono\" data-json>" in html
    # nested inside the clickable row and collapsed by default (spec §4E)
    assert "data-log-row" in html
    assert 'aria-expanded="false"' in html
    assert '<div class="log-json-wrap"' in html and " hidden>" in html
    # pretty-printed: newline + two-space indent, not one long JSON line
    assert '\n  &#34;' in html or '\n  "' in html


async def test_sidebar_footer_reports_queue_and_version(client: AsyncClient):
    html = (await client.get("/")).text
    assert "slskd queue" in html
    assert "data-status-queue" in html
    assert "v0.1.0" in html
    assert "Workspace" not in html
    assert "data live" not in html



async def test_job_detail_hides_an_empty_query_plan_drawer(client: AsyncClient, dbp):
    """NEW-5: planning that found nothing shows a line, not an empty drawer."""
    import json

    from app import db

    job_id = db.insert_job(dbp, "Vaundy - way out", str(dbp.parent / "incoming" / "w"),
                           {}, prompt="vaundy way out", state="discovered")
    db.update_job(dbp, job_id, query_plan_json=json.dumps({"queries": [], "candidates": []}))
    html = (await client.get(f"/jobs/{job_id}")).text
    assert "Query plan JSON" not in html
    assert "Planning found no query variants" in html


async def test_job_detail_uses_human_decision_status(client: AsyncClient):
    """NEW-3: the badge reads a label, never the raw auto/review word."""
    html = (await client.get("/jobs/1")).text
    assert "Auto-applied" in html
    assert '<span class="badge" data-tone="info">auto</span>' not in html


async def test_job_events_tab_has_no_job_column(client: AsyncClient):
    """D-9: the job-scoped log never repeats the job number per row."""
    html = (await client.get("/jobs/3")).text
    events = html.split('class="table log-table job-events"', 1)[1].split("</div>", 1)[0]
    assert "Job" not in events
    assert 'class="cell log-job' not in events


async def test_job_detail_is_one_panel_deep(client: AsyncClient):
    """Stitch job detail 42: the section panel is the only painted box.

    The hairlines themselves are CSS, so this pins the markup half: the file
    plan is a real table with a header row, the mode line lives in the section
    summary, and the summary strip and routing override are rows, not cards.
    """
    html = (await client.get("/jobs/1")).text

    # file plan: a table with a header row, never the bordered div grid
    assert '<table class="file-plan">' in html
    for label in ("Source file", "Destination filename", "Tags", "Lyrics"):
        assert f'<th scope="col">{label}</th>' in html, label
    assert "<thead>" in html and "<tbody>" in html
    assert "file-plan-head" not in html and "file-plan-row" not in html

    # mode line sits in the Enrich summary; the body opens with the KV strip
    summaries = [s.split("</summary>", 1)[0] for s in html.split('class="section-summary"')[1:]]
    enrich = next((s for s in summaries if "Enrich &amp; Import Plan" in s), None)
    assert enrich is not None
    assert "section-mode" in enrich
    assert "Dry-Run Move" in enrich and "import_mode" in enrich
    assert 'class="mode-line"' not in html
    enrich_body = html.split('<div class="section-body flush">', 1)[1]
    assert enrich_body.lstrip().startswith('<div class="kv-grid">')

    # a header row is a row: no nested card, no per-cell box
    assert 'class="kv-grid"' in html and 'class="kv-cell"' in html
    assert 'class="override-bar"' in html


async def test_job_detail_query_plan_attribute_is_valid_json(client: AsyncClient):
    """The variant pills read their data from a JSON attribute: if the quotes
    are not escaped the attribute truncates and no pill ever renders."""
    import json

    html = (await client.get("/jobs/6")).text
    raw = html.split("data-query-plan='", 1)[1].split("'", 1)[0]
    plan = json.loads(raw)
    assert plan["queries"] == ["Vaundy fly away way out", "Vaundy way out FLAC", "Vaundy 2026"]


async def test_job_detail_decisions_are_a_table(client: AsyncClient):
    """Stitch job detail 42 §3: the decisions panel is a table under the tab
    strip — header row, one row per decision, the detail in its own row — not a
    list of accordions with a badge-led summary line."""
    html = (await client.get("/jobs/3")).text

    assert '<table class="decisions">' in html
    for label in ("Decision", "Choice", "Confidence", "Status"):
        assert f'<th scope="col">{label}</th>' in html, label
    assert 'Model &amp; Cost' in html

    # one expandable row per decision, with the body as a sibling <tr>
    assert "<tbody>" in html and "<colgroup>" in html
    assert 'class="dc-row"' in html and 'class="dc-detail"' in html
    assert html.count("data-decision-row=") == html.count('class="dc-detail"')
    assert 'aria-controls="decision-body-1"' in html and 'id="decision-body-1"' in html
    assert 'aria-expanded="false"' in html

    # the accordion list and its per-row summary line are gone
    assert "<details class=\"decision\">" not in html
    assert "decision-summary" not in html and "decision-task" not in html


async def test_statusbar_shares_one_pill_height():
    """Every telemetry pill in the bar is the same height (Stitch: 20px), so the
    slskd chip and the write-mode badge cannot disagree by 2px again."""
    css = (REPO / "app" / "web" / "static" / "v2.css").read_text(encoding="utf-8")

    assert "--pill-h: 20px;" in css
    for selector in (".status-chip {", ".pill {"):
        block = css.split(selector, 1)[1].split("}", 1)[0]
        assert "height: var(--pill-h);" in block, selector
    badge_mode = css.split(".badge-mode {", 1)[1].split("}", 1)[0]
    assert "height: var(--pill-h);" in badge_mode
    # no per-pill height sneaks back in at 390px
    mobile = css.split("@media (max-width: 899px)", 1)[1]
    assert ".status-chip { height: 18px" not in mobile
    assert ".badge-mode { height: 17px" not in mobile


async def test_job_detail_labels_use_the_muted_token():
    """Stitch writes every table header and strip key as
    text-on-surface-muted (#9CA3AF) at label-sm (11px) — never the dimmer
    disabled grey."""
    css = (REPO / "app" / "web" / "static" / "v2.css").read_text(encoding="utf-8")

    for selector in (".file-plan th {", ".kv-cell-key {", ".decisions th {"):
        block = css.split(selector, 1)[1].split("}", 1)[0]
        assert "color: var(--muted);" in block, selector
        assert "font-size: 11px;" in block, selector
        assert "text-transform: uppercase;" in block, selector

    # section titles are text-on-surface, not muted
    title = css.split(".section-title {", 1)[1].split("}", 1)[0]
    assert "color: var(--text);" in title


# --- visual sweep (all routes) ------------------------------------------------
# The six DOM probes in docs/visual-qa/sweep/ pin these on the rendered page;
# these three keep the stylesheet honest without a browser in the loop.

PALETTE = {
    "#0f1115",  # canvas
    "#161920",  # panel
    "#1c2029",  # panel-high / surface-container-high
    "#12151b",  # recessed
    "#262a34",  # hairline
    "#e5e7eb",  # text
    "#9ca3af",  # muted
    "#6b7280",  # disabled
    "#38bdf8",  # cyan
    "#10b981",  # emerald
    "#f59e0b",  # amber
    "#f43f5e",  # rose
    "#001e2c",  # on-primary ink
    "#2a1700",  # on-warning ink
}


def test_v2_css_uses_only_palette_colours():
    """Probe 3: no ink or fill outside the token set (hover states included)."""
    css = (REPO / "app/web/static" / "v2.css").read_text()
    used = {h.lower() for h in re.findall(r"#[0-9A-Fa-f]{6}\b", css)}
    assert used <= PALETTE, f"off-palette: {sorted(used - PALETTE)}"


def test_v2_css_type_scale_never_goes_below_the_stitch_floor():
    """Probe 4: mono-xs (10px) is the smallest type token in the design system."""
    css = (REPO / "app/web/static" / "v2.css").read_text()
    sizes = [float(n) for n in re.findall(r"font-size:\s*([0-9.]+)px", css)]
    sizes += [float(n) for n in re.findall(r"font:\s*(?:[0-9]{3}\s+)?([0-9.]+)px/", css)]
    assert sizes and min(sizes) >= 10, f"under the floor: {sorted({s for s in sizes if s < 10})}"
    # UI labels are label-sm (11px); only mono meta may sit at mono-xs
    for selector in (".table-head", ".panel-title", ".section-title", ".kv-cell-key",
                     ".runtime-key", ".meta-key", ".field-label", ".subhead", ".file-plan th"):
        block = css.split(selector + " {", 1)[1].split("}", 1)[0]
        size = re.search(r"font-size:\s*([0-9.]+)px", block)
        assert size, f"{selector} has no explicit size"
        assert float(size.group(1)) >= 11, f"{selector}: {size.group(1)}px"


def test_v2_css_uppercase_labels_are_muted_not_disabled():
    """Probe 6: an uppercase label is muted (#9CA3AF); disabled is for controls."""
    css = (REPO / "app/web/static" / "v2.css").read_text()
    for selector in (".table-head", ".section-title", ".panel-title", ".kv-cell-key",
                     ".acq-key", ".runtime-key", ".meta-key", ".field-label",
                     ".subhead", ".file-plan th", ".file-head"):
        block = css.split(selector + " {", 1)[1].split("}", 1)[0]
        assert "text-transform: uppercase" in block, selector
        assert "var(--disabled)" not in block, f"{selector} paints a label as disabled"
