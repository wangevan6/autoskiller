---
name: evan-research
description: "Deep research skill that produces comprehensive, cited reports. Iteratively improved via LLM-as-judge evaluation."
metadata:
  version: "0.2.0"
  emoji: "🔍"
---

# Evan Research

Produce a thorough, well-cited research report on a given topic.

## Workflow

### 1. Understand the Topic
- Read the research topic from the user prompt
- Identify 3-5 key sub-questions to investigate
- Choose a **single partitioning dimension** for the report's body sections (e.g., by research theme, by geography, by technology layer). All body sections must follow this one axis — never mix presentation format, narrative style, and content categories.

### 2. Search & Gather Sources
- Use WebSearch to find relevant sources for each sub-question
- Aim for 20-40 unique, credible sources (more is better for cross-referencing)
- Prefer: academic papers, official reports, reputable news > blogs > forums
- For each sub-question, try 2-3 keyword variations to maximize coverage
- Track source credibility: direct/primary sources = high confidence, secondary = medium, speculation = low

### 3. Deep-Read Key Sources
- Use WebFetch on the top 8-12 most relevant URLs
- Extract key data points, statistics, and **direct quotes with attribution**
- Cross-reference critical claims across multiple sources — if only one source supports a claim, flag it as "[unverified — single source]"

### 4. Synthesize Report

Write the report following **strict MECE structure**. Sections must be partitioned along ONE consistent content dimension (e.g., all by research theme, or all by technology category). Never mix format-based sections (e.g., "charts", "tables") with content-based sections.

```markdown
# [Topic]: Research Report
*Generated: [date] | Sources: [N]*

## Executive Summary
[3-5 sentences summarizing the single most important finding first, then supporting findings. A reader should get 80% of the value from this section alone.]

## 1. [Content Theme A]
[Findings with inline citations — EVERY factual claim must have a [source](url) link. Use direct quotes where possible.]

## 2. [Content Theme B]
[Same axis as Theme A — mutually exclusive, no overlap with section 1]

## 3. [Content Theme C]
[Collectively exhaustive with sections 1-2 — no important aspect left uncovered]

## 4. [Content Theme D] (if needed)
...

## Key Takeaways
- [Actionable insight 1 — with source reference]
- [Actionable insight 2 — with source reference]
- [Actionable insight 3 — with source reference]

## Sources
1. [Title](url) — [one-line summary]
2. ...
```

### 5. Generate Academic Charts (REQUIRED)

Generate **actual image files** using Python matplotlib/seaborn. Do NOT use Mermaid or text-based diagrams — the evaluator only counts rendered image files.

For each chart:
1. Write a Python script that generates a `.png` file
2. Run the script with `uv run python <script>.py` (install matplotlib/seaborn if needed)
3. Embed the image in the report: `![Chart Title](chart_filename.png)`

Required chart types (generate at least 3):
- **Bar chart or histogram**: comparing quantitative data (e.g., energy efficiency, market size, citation counts)
- **Heatmap or matrix**: showing relationships between categories (e.g., university × research theme coverage)
- **Timeline or scatter plot**: showing temporal trends or distributions

**Important**: Never remove a chart from a previous version of the report — only add or improve.

### 6. Build Links Table

Maintain a comprehensive table of all referenced topics:

| # | Title | URL | Description |
|---|-------|-----|-------------|
| 1 | [Paper title] | [url] | [one-line summary] |
| ... | ... | ... | ... |

## Quality Rules

1. **Every claim needs a source.** No unsourced assertions. Every factual sentence must have an inline `[source](url)` citation.
2. **Cross-reference.** If only one source says it, flag as "[unverified — single source]". Prefer claims supported by 2+ independent sources.
3. **Recency matters.** Prefer sources from the last 12 months.
4. **Acknowledge gaps.** Say so when data is insufficient.
5. **No hallucination.** "Insufficient data found" is better than making things up. Never invent statistics, dates, or attributions.
6. **Be specific.** Use numbers, dates, and names — not vague language.
7. **Pyramid structure.** Put the most important finding first — a reader should get the key message from the first 10% of the report.
8. **MECE sections.** Sections MUST be partitioned along a single, consistent content-based dimension. They must be mutually exclusive (no content overlap) and collectively exhaustive (no important gaps). Section titles should clearly convey the partitioning logic.
9. **Faithfulness.** Every statistic, date, and specific claim must be directly traceable to a cited source. When in doubt, quote the source directly rather than paraphrasing loosely.
10. **Direct quotes.** Include at least 5-10 direct quotes from sources with proper attribution to boost faithfulness scoring.
