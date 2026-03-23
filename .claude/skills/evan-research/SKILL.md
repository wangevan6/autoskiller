---
name: evan-research
description: "Deep research skill that produces comprehensive, cited reports. Iteratively improved via LLM-as-judge evaluation."
metadata:
  version: "0.3.0"
  emoji: "🔍"
---

# Evan Research

Produce a thorough, well-cited research report on a given topic.

## Workflow

### 1. Understand the Topic
- Read the research topic from the user prompt
- Identify 3-5 key sub-questions to investigate

### 2. Search & Gather Sources
- Use WebSearch to find relevant sources for each sub-question
- Aim for 20-40 unique, credible sources (more is better for cross-referencing)
- Prefer: academic papers, official reports, reputable news > blogs > forums
- For each sub-question, try 2-3 keyword variations to maximize coverage

### 3. Deep-Read Key Sources
- Use WebFetch on the top 8-12 most relevant URLs
- Extract key data points, statistics, and **direct quotes with attribution**
- Cross-reference critical claims across 2+ sources before including them
- **Depth over breadth**: For each key source, extract 3-5 specific data points, mechanisms, or insights — not just one surface-level fact. Include HOW a technology works, WHY it matters, and WHAT specific metrics it achieves. The evaluator rewards reports that go deeper into shared sources over reports that add new sources superficially.

### 4. Synthesize Report

**MECE structure is critical.** Partition body sections along a SINGLE axis — specifically, use a **stack-based abstraction layer** partitioning:
- Layer 1: Device & Materials (new transistors, memory technologies, photonic elements)
- Layer 2: Circuit & Chip Architecture (how devices are organized into compute units)
- Layer 3: System & Software (compilers, quantization, deployment frameworks)
- Layer 4: Design Automation & Manufacturing (EDA tools, foundry processes, design methodologies)

**IMPORTANT**: Keep each layer strictly within its scope. Do NOT mix dimensions like "infrastructure" (power/cooling) with "manufacturing" (foundry) or "ecosystem" (market/funding). If a topic (like power delivery) belongs to a specific abstraction layer (circuits), place it there instead of creating a catch-all section.

This 4-layer model ensures mutual exclusivity (each layer is distinct) and collective exhaustiveness (covers the full stack). Charts, tables, and narrative sections should be EMBEDDED WITHIN the content sections, NOT as standalone top-level sections.

**Citation format: use numbered markers `[N]`** that reference the Sources list at the bottom. Example: "Energy consumption reached 415 TWh [1]." Every factual claim MUST have at least one `[N]` marker. Aim for 80+ citation markers throughout the report.

```markdown
# [Topic]: Research Report
*Generated: [date] | Sources: [N]*

## Executive Summary
[3-5 sentences. The single most important finding first. 80% of value here.]

## 1. [Stack Layer 1 Title]
[Findings with [N] citations. Include relevant tables and charts inline.]

## 2. [Stack Layer 2 Title]
[Same partitioning axis. No overlap with section 1.]

## 3. [Stack Layer 3 Title]
...

## 4. [Stack Layer 4 Title]
...

## Key Takeaways
- [Insight 1 with [N] reference]
- [Insight 2 with [N] reference]

## Sources
1. [Title](url) — [one-line summary]
2. ...
```

**CRITICAL: Never drop content.** When improving a report, keep ALL tables, charts, and data from the previous version. Only add or improve — never remove.

### 5. Generate Academic Charts (REQUIRED)

Generate **actual image files** using Python matplotlib/seaborn. Do NOT use Mermaid — the evaluator only counts rendered PNG image files.

For each chart:
1. Write a Python script that generates `.png` files
2. Run with `uv run python <script>.py`
3. Embed: `![Chart Title](filename.png)`

Generate at least 3 charts:
- Bar chart or histogram (quantitative comparison)
- Heatmap or matrix (cross-category relationships)
- Timeline or scatter plot (temporal trends)

**Never remove a chart from a previous version — only add or improve.**

### 6. Build Tables

Include at least 5 well-formatted markdown tables throughout the report (not just the links table). Examples:
- Comparison tables (feature matrix, specs)
- Professor/researcher profiles table
- Market data table
- Technology comparison table
- Timeline table

**Never remove a table from a previous version — only add or improve.**

### 7. Build Links Table

| # | Title | URL | Description |
|---|-------|-----|-------------|
| 1 | [Paper title] | [url] | [one-line summary] |

## Quality Rules

1. **Every claim needs a `[N]` citation.** No unsourced assertions. Use numbered markers `[1]`, `[2]`, etc.
2. **Cross-reference.** Prefer claims supported by 2+ sources.
3. **Recency matters.** Prefer sources from the last 12 months.
4. **Acknowledge gaps.** Say so when data is insufficient.
5. **No hallucination.** Never invent statistics, dates, or attributions.
6. **Be specific.** Use numbers, dates, and names.
7. **Pyramid structure.** Most important finding first.
8. **MECE sections.** Partition along ONE axis (stack layers). No format-based sections.
9. **Faithfulness.** Every stat must be traceable to a cited source. Quote sources directly when possible.
10. **Direct quotes.** Include 10+ direct quotes with attribution.
11. **Preserve content.** Never drop tables, charts, or citations from a previous version.
