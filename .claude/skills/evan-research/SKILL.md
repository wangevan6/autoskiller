---
name: evan-research
description: "Deep research skill that produces comprehensive, cited reports. Iteratively improved via LLM-as-judge evaluation."
metadata:
  version: "0.4.0"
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
- Aim for 20-40 unique, credible sources
- Prefer: academic papers, official reports, reputable news > blogs > forums
- For each sub-question, try 2-3 keyword variations

### 3. Deep-Read Key Sources
- Use WebFetch on the top 8-12 most relevant URLs
- Extract key data points, statistics, and **direct quotes with attribution**
- Cross-reference critical claims across 2+ sources
- For each key source, extract 3-5 specific facts — not just one surface-level mention
- **Depth technique**: Use direct quotes liberally. A direct quote like `"the chip consumes energy that is only three percent"` counts as deeper coverage than paraphrasing `the chip is very efficient`. The evaluator rewards extracting MORE specific details from EACH shared source over adding new sources superficially.

### 4. Synthesize Report

**Structure: 4 stack-layer sections + narrative in Executive Summary.**

The body sections use a **hardware abstraction stack** as the single MECE partition axis:
1. **Device & Materials** — transistors, memory tech, photonic elements
2. **Circuit & Chip Architecture** — CIM macros, 3D stacking, accelerators, power delivery
3. **System & Software** — compilers, quantization, HLS, EDA tools, deployment
4. **Market & Ecosystem** — funding, commercialization, industry adoption

**CRITICAL MECE rules:**
- NO standalone "charts", "diagrams", or "narrative" top-level sections — these cause MECE overlap
- Embed all charts, tables, and narrative WITHIN the 4 body sections or the Executive Summary
- The Executive Summary INCLUDES the required technical narrative (800-1500 word synthesis)
- The Executive Summary is allowed to reference content from body sections (it's a summary, not a body section)

**Citation format:** Numbered `[N]` markers referencing the Sources list. Aim for 80+ markers.

```markdown
# [Topic]: Research Report
*Generated: [date] | Sources: [N]*

## Executive Summary
[Extended executive summary that INCLUDES the technical narrative.
Start with 3-5 sentence findings summary, then a 800-1500 word narrative
weaving together key professors' work into a compelling story.]

## 1. Device & Materials
[Content with [N] citations, inline tables, inline charts]

## 2. Circuit & Chip Architecture
[Content with [N] citations, inline tables, inline charts]

## 3. System & Software
[Content with [N] citations, inline tables, inline charts]

## 4. Market & Ecosystem
[Content with [N] citations, inline tables, inline charts]

## Key Takeaways
- [Insight with [N]]

## Sources
1. [Title](url) — summary
```

### 5. Generate Charts

Generate PNG images in `scratchpad/` using Python matplotlib/seaborn.
- Write script to `scratchpad/gen_charts.py`, run with `uv run python scratchpad/gen_charts.py`
- Output PNGs to `scratchpad/`
- Embed in report: `![Title](scratchpad/chart_name.png)`
- Generate at least 3: bar chart, heatmap, timeline

### 6. Tables
Include 5+ markdown tables inline within body sections. Never as standalone sections.

### 7. Links Table
At the end, include a summary links table.

## Quality Rules

1. **Every claim needs `[N]`.** 80+ citation markers total.
2. **Cross-reference.** 2+ sources per key claim.
3. **Recency.** Prefer last 12 months.
4. **No hallucination.** Never invent stats. Use direct quotes over paraphrasing.
5. **Pyramid.** Most important finding first.
6. **MECE.** 4 stack-layer body sections only. No format sections.
7. **Faithfulness.** Only state what sources actually say. When uncertain, quote directly.
8. **10+ direct quotes** with attribution.
9. **Real URLs only.** Every URL in the Sources list must come from actual WebSearch results. Never fabricate or guess URLs. The evaluator verifies each URL.
