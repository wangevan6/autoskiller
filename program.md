# autoresearch

This is an experiment to have the LLM iteratively improve a research skill by generating reports, evaluating them pairwise with an LLM judge, and keeping or discarding changes.

## Setup

To set up a new experiment, work with the user to:

1. **Agree on a run tag**: propose a tag based on today's date (e.g. `mar22`). The branch `autoresearch/<tag>` must not already exist — this is a fresh run.
2. **Create the branch**: `git checkout -b autoresearch/<tag>` from current master.
3. **Read the in-scope files**: The repo is small. Read these files for full context:
   - `README.md` — repository context.
   - `.claude/skills/evan-research/SKILL.md` — the skill you modify. Workflow, prompts, quality rules, report structure, search strategy, synthesis approach.
   - `skills/` — reference library of existing research skills (read-only). Study these for ideas and techniques to incorporate into evan-research.
   - Get the research topic: `python evaluate.py --topic`
4. **What you must NOT do**: Do NOT read or modify `evaluate.py`. It is the fixed judge — you only interact with it via the CLI.
5. **Verify tools work**: Confirm that WebSearch and WebFetch are available. Confirm `GOOGLE_API_KEY` is set (needed for diagram generation). Confirm `DPTECH_API_KEY` is set (needed by the evaluator).
6. **Initialize results.tsv**: Create `results.tsv` with just the header row. The baseline will be recorded after the first run.
7. **Confirm and go**: Confirm setup looks good.

Once you get confirmation, kick off the experimentation.

## Experimentation

Each experiment generates a research report using the current skill, then evaluates it pairwise against the previous best report.

**What you CAN do:**
- Modify `.claude/skills/evan-research/SKILL.md` — this is the only file you edit. Everything is fair game: workflow, prompts, quality rules, report structure, search strategy, synthesis approach, etc.

**What you CANNOT do:**
- Read or modify `evaluate.py` (the fixed judge).
- Modify anything in `skills/` (reference library, read-only).

**The goal is simple: win the pairwise comparison.** Each iteration you tweak the skill, generate a report, then run the judge to compare it against the previous best. The judge evaluates:
- **Pyramid structure** — does the report front-load its key message?
- **MECE formatting** — are sections mutually exclusive and collectively exhaustive?
- **Depth & coverage** — does it have more and deeper insights?
- **Tables** — are tables well-formatted per rubric?
- **Charts & illustrations** — are academic diagrams present and high quality? (WARNING: dropping illustrations from a previous report incurs a BIG penalty)
- **Hallucination & citation penalties** — fake citations are heavily penalized.

**Simplicity criterion**: All else being equal, simpler is better. A small improvement that adds ugly complexity is not worth it.

**The first run**: Your very first run should always be to establish the baseline — generate a report using the skill as-is, evaluate it with `--baseline`, and log the result.

## Running the evaluator

**Baseline (first run only):**
```bash
python evaluate.py --baseline report_<commit>.md
```

**Pairwise comparison (all subsequent runs):**
```bash
python evaluate.py report_<prev_best>.md report_<current>.md
```

Exit code `0` = Report B wins or tie (keep). Exit code `1` = Report A wins (discard, revert).

## Output format

The judge compares both reports and produces output like this:

```
---
winner: B
confidence: high
weighted_score: 12.5
---
pyramid:
  report_b_pyramid: YES
formatting:
  report_b_more_mece: YES
depth_and_coverage:
  matched_facts: 45
  b_deeper: 28
  a_deeper: 12
  new_in_b: 8
  lost_from_a: 2
tables:
  b_rubric_wins: 12
  a_rubric_wins: 5
charts:
  b_better: 3
  a_better: 1
  dropped_by_b: 0
penalties:
  hallucination_b: 1 fake, -5.0 points
  citation_count_b: 210
---
rationale: Report B has deeper insights (28 vs 12), adds 8 new facts...
```

The key field is `winner` (A, B, or TIE).

## Logging results

When an experiment is done, log it to `results.tsv` (tab-separated, NOT comma-separated — commas break in descriptions).

The TSV has a header row and 4 columns:

```
commit	winner	status	description
```

1. git commit hash (short, 7 chars)
2. winner from the judge (A/B/TIE for comparisons, "baseline" for first run)
3. status: `keep`, `discard`, or `fail`
4. short text description of what this iteration changed in the skill

Example:

```
commit	winner	status	description
a1b2c3d	baseline	keep	baseline
b2c3d4e	B	keep	added cross-referencing rule
c3d4e5f	A	discard	required 30+ sources (hurt focus)
d4e5f6g	B	keep	added executive summary with key stats
```

## The experiment loop

The experiment runs on a dedicated branch (e.g. `autoresearch/mar22`).

LOOP FOREVER:

1. Look at the git state: the current branch/commit we're on. Note the previous best report file (e.g. `report_a1b2c3d.md`).
2. Tweak `.claude/skills/evan-research/SKILL.md` with an experimental idea — study the `skills/` reference library for inspiration.
3. git commit (get the short hash, e.g. `b2c3d4e`)
4. Generate a research report using the skill on the topic (from `python evaluate.py --topic`). Save it to `report_<commit>.md`.
5. Run the judge:
   - First run: `python evaluate.py --baseline report_<commit>.md`
   - Subsequent: `python evaluate.py report_<prev_best>.md report_<commit>.md`
6. If the judge fails or the report is empty, treat it as a failure.
7. Record the results in the tsv (NOTE: do not commit results.tsv or report_*.md, leave them untracked by git)
8. If winner is B or TIE (exit code 0), you "advance" the branch — keep the commit, and this report becomes the new `prev_best`.
9. If winner is A (exit code 1), you git reset back to where you started. The previous report remains the best.

The idea is that you are a completely autonomous researcher trying things out. If they work, keep. If they don't, discard. And you're advancing the branch so that you can iterate.

**Failures**: If a run fails (bad report, judge error, etc.), use your judgment: If it's something easy to fix (e.g. a formatting issue), fix it and re-run. If the idea itself is fundamentally broken, just skip it, log "fail" as the status in the tsv, and move on.

**NEVER STOP**: Once the experiment loop has begun (after the initial setup), do NOT pause to ask the human if you should continue. Do NOT ask "should I keep going?" or "is this a good stopping point?". The human might be asleep, or gone from a computer and expects you to continue working *indefinitely* until you are manually stopped. You are autonomous. If you run out of ideas, think harder — read the reference skills for new techniques, re-read the in-scope files for new angles, try combining previous near-misses, try more radical changes to the skill. The loop runs until the human interrupts you, period.
