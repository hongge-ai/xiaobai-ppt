---
description: Mandatory Generate quality-gate stage for per-page rubric-based visual review.
---

# Visual Review Stage

> Mandatory Generate PPTX stage: reviewers visually self-check each rendered slide against the fixed rubric in [`references/visual-review.md`](../../references/visual-review.md) and apply atomic position/spacing fixes or flag `needs_human`. When explicitly requested and an installed Style exists, its `Review Focus` is supplemental acceptance context. Never touches brand decisions, layout structure, or other files. Context-independent — invokable in a fresh chat with only `<project_path>`.

## When to Run

Run on every Generate deck after Executor has finished all pages and `svg_quality_checker.py` has passed, before `finalize_svg.py` / `svg_to_pptx.py`. Run [`verify-charts`](./verify-charts.md) first for decks with data charts; this stage covers rhythm, collision, and alignment, not coordinate math. Do not run when `svg_output/` is incomplete, the static checker has not passed, or the user is already in a `live-preview` annotation loop.

**Token cost**: each batch subagent re-reads the rubric + `design_spec.md` + `spec_lock.md` (+ Style Review Focus) and processes K SVG+PNG pairs — on the order of 100–150K additional input tokens for a 20-page deck at K=5.

---

## Prerequisites

```bash
uv pip install playwright && uv run python -m playwright install chromium          # PNG renderer
```

The preview is the workbench's 页面预览 tab (`/p/<slug>/preview/`); start the workbench if it is not running. The renderer does not auto-start anything: pass `--server-url http://127.0.0.1:<workbench port>/p/<slug>/preview` (port from `projects/.workbench/workbench.lock`), and it validates `/api/health` against the target project. Playwright, not cairosvg, because cairo has no font-fallback chain and renders CJK as tofu; chromium output matches the live-preview browser.

---

## Step 1 — Pre-render all PNGs

```bash
python3 ${SKILL_DIR}/scripts/visual_review.py <project_path>
```

Writes one PNG per page to `<project_path>/.preview/<page>.png`, sized from the root `viewBox` with icons inlined and images resolved; each successful record carries the exact canvas and raster dimensions (contract and exit codes in [`svg-pipeline.md`](../../scripts/docs/svg-pipeline.md#visual_reviewpy)).

**Mandatory — normalize partial renders before dispatch**: dispatch only records with `"ok": true`, `"all_background": false`, and a complete `canvas`. For every other page the main agent adds a `render_failed` row to the aggregate with the renderer error or blank-surface reason (a blank surface usually means a broken `<use>` reference or missing image asset). Exit `2` or `3` stops dispatch; exit `4` may review the successful subset, but the stage cannot finish until every failed page is successfully retried per Step 4.

---

## Step 2 — Inspect every rendered page

Open each full-size PNG and compare it with its page job and adjacent slides. Copy the renderer hashes into the [rubric §5 report](../../references/visual-review.md) only after inspection. Never infer approval from renderer output.

For an explicit Style supplement, look for `<project>/templates/design_spec.style.*.md`; for each, read only its `## VII. Review Focus` once and include those checks in every batch prompt — this lookup never triggers the stage and cannot weaken the rubric or widen edit permissions.

```text
TeamCreate(team_name="visual-review-<project>", agent_type="orchestrator")
Agent(team_name="visual-review-<project>", subagent_type="general-purpose", name="orchestrator", prompt=<orchestrator-prompt>)
```

The orchestrator partitions N pages into batches of ≤ K (default 5) and spawns one subagent per batch in parallel; each subagent reads the fixed inputs once, then iterates its pages. The orchestrator prompt is self-contained and the single place stating dispatch shape, batch size, and forbid lists; it carries (absolute paths): `<project_path>`; the full page list with `page_role` and each successful renderer record's `canvas` (parse `design_spec.md` §IX — **fixed compatibility default**: a `design_spec.md` without §IX uses `content` for every page and flags it in the report; a missing `design_spec.md` is restored through [`failure-recovery.md`](../governance/failure-recovery.md) §3 first); batch size K (10 for token-sensitive large decks, 3 for high-fidelity short decks — rubric §6.1); repair budget (default one pass, always followed by verification); the rubric path; the Style Review Focus excerpt with its wording and source path when found; the dispatch contract reference (rubric §6); and the subagent forbid list (no edits to other pages, `design_spec.md`, `spec_lock.md`, `templates/`, `animations.json`, `image_prompts.json`, `images/`).

**Host compatibility**: `TeamCreate` and `SendMessage` are Claude-Code primitives; a host with parallel anonymous subagents runs the batches in parallel with the main agent aggregating their returned reports; elsewhere the main agent processes the same batches sequentially with the same prompts — token savings persist, wall-clock grows roughly N/K-fold.

---

## Step 3 — Aggregate findings

The orchestrator returns `| page | role | status | hard_hits | soft_hits | fixes_applied | needs_human_reason |`, where `ok` = clean, `fixed` = fixes applied and Hard rules pass, `needs_human` = a fix was rolled back (rubric §4.2) or the violation needs a brand/structure decision, `render_failed` = iteration-0 sanity failed, `prereq_failed` = static checker not run — plus `<project>/.review/brand_review.json` when §1.1 escalations occurred, reviewed once at the end.

---

## Step 4 — Close every finding before export

Read every report and compare neighboring pages across batch boundaries. A missing, blank, failed or stale render, unresolved finding, unmet page job or missing review blocks Step 7. A passing static check, successful screenshot, contact sheet or user preview is not visual judgment.

- Return composition and image problems to Executor or the owning Plan/resource step. For `needs_human`, present the specific decision and wait for resolution. Resolve brand escalations once across the deck, then archive the resolved list outside `brand_review.json`.
- After a fix, rerun the final checker, re-render affected pages with `--pages <token> ...`, inspect those PNGs again and update their reports. Include all pages using changed shared resources. Retry failed prerequisites or renders; if unavailable, report the blocker and stop.
- Only with current, clean evidence for every page, return to [`generate-pptx`](../generate-pptx.md) Step 6 for any remaining gates, then Step 7.
