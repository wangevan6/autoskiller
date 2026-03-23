"""
Research Report Evaluator — Fixed evaluation harness for autoresearch.
Compares two reports pairwise using structured comparative questions.
Uses Gemini 2.5 Pro as judge (avoids Claude self-evaluation bias).

Usage:
    python evaluate.py --topic                        # print research topic
    python evaluate.py --baseline report.md           # score single report
    python evaluate.py report_prev.md report_curr.md  # pairwise comparison

DO NOT MODIFY — this is the fixed evaluation spec.
"""

import os
import sys
import json
import re
import time
import argparse
from dataclasses import dataclass, field, asdict
from pathlib import Path

import requests

import base64
import mimetypes

# ---------------------------------------------------------------------------
# Constants / Hyperparameters (tune later)
# ---------------------------------------------------------------------------

# Text judge: gemini-2.5-flash via dp.tech proxy (handles high concurrency)
GEMINI_TEXT_MODEL = "gemini-2.5-flash"
GEMINI_TEXT_API_BASE = "https://llm.dp.tech/v1"
GEMINI_TEXT_API_KEY_ENV = "DPTECH_API_KEY"

# Vision judge: gemini-3-pro-preview via dp.tech (multimodal, OpenAI-compatible)
GEMINI_VISION_MODEL = "gemini-3-pro-preview"
GEMINI_VISION_API_BASE = "https://ai-gateway-global.dp.tech/v1"
GEMINI_VISION_API_KEY_ENV = "DPTECH_VISION_API_KEY"

CITATION_TARGET = 200
FAKE_CITATION_PENALTY = 5.0  # points deducted per fake citation
CHART_DROP_PENALTY = 15.0  # big penalty for dropping an illustration
TABLE_DROP_PENALTY = 5.0  # penalty for dropping a table

# Module signal weights for final winner decision
SIGNAL_WEIGHTS = {
    "pyramid": 10.0,
    "mece": 10.0,
    "depth": 1.0,  # per-fact difference, naturally scaled
    "coverage": 2.0,  # per-fact difference
    "tables": 3.0,  # per rubric-win difference
    "charts": 3.0,  # per chart-win difference
    "chart_drops": 1.0,  # multiplied by CHART_DROP_PENALTY already
    "hallucination": 2.0,  # per-fake difference
}

# ---------------------------------------------------------------------------
# Research Topic (fixed, embedded)
# ---------------------------------------------------------------------------

RESEARCH_TOPIC = """
AI × Hardware: 谁在定义下一代计算基础设施？

调研全球顶尖高校 ECE（电子与计算机工程）专业中，专注 AI + 硬件 / 软硬结合 方向的教授。
找到他们最新的 talk、论文、研究课题，然后围绕"AI for 工业"写一个有说服力的技术叙事。

具体要求:

1. 教授调研（至少 15 位）：覆盖以下高校的 ECE/EE/CS 系
   - 北美: MIT, Stanford, Berkeley, CMU, Georgia Tech, UIUC, Michigan, Princeton
   - 亚洲: 清华, 北大, 港科大(HKUST), 港中文(CUHK), 新加坡国立(NUS), KAIST
   - 欧洲: ETH Zurich, Imperial College, TU Delft

   对每位教授，提供：
   - 姓名、职位、所属院系
   - 研究方向（具体到子领域，不要泛泛的"AI"）
   - 最新的 talk 或论文（2024-2026），附标题和链接
   - 一句话总结其最新工作的核心贡献

2. 研究主题分类：将找到的教授按研究主题聚类，例如：
   - AI 数据中心电源与能效（如港科大王平教授）
   - AI 芯片架构（加速器、存算一体、近存计算）
   - 软硬件协同设计（编译器 × 硬件、算法-架构协同优化）
   - 边缘 AI 与嵌入式系统
   - AI for EDA（用 AI 优化芯片设计流程本身）
   - 其他新兴交叉方向

3. 技术叙事（800-1500 字），主题"AI 正在重塑计算的物理基础"：
   - 以一个具体的例子开头（比如王平教授的电源工作）
   - 串联至少 5 位教授的工作
   - 点明为什么这一波 AI 硬件革命和以往不同
   - 有观点、有判断，不是流水账式罗列

4. 报告应包含:
   - 200+ 引用（真实、可验证的参考文献）
   - 学术级图表（热力图、直方图、架构图、分类树等）
   - 完整的链接表（所有引用的 URL + 描述）
   - 金字塔结构（最重要的信息在最前面）
""".strip()

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class PenaltyResult:
    hallucination_count: int = 0
    hallucination_penalty: float = 0.0
    citation_count: int = 0
    citation_penalty: float = 0.0


@dataclass
class PyramidResult:
    has_pyramid: bool = False


@dataclass
class MECEResult:
    is_mece: bool = False
    outline: list = field(default_factory=list)
    remark: str = ""


@dataclass
class DepthCoverageResult:
    # Citation counts
    total_citations_a: int = 0
    total_citations_b: int = 0
    unique_urls_a: int = 0
    unique_urls_b: int = 0
    # Fact-level results
    total_facts_a: int = 0
    total_facts_b: int = 0
    # Verification results for report B
    supported_b: int = 0
    unsupported_b: int = 0
    unknown_b: int = 0
    # Coverage comparison
    shared_urls: int = 0
    new_urls_in_b: int = 0
    lost_urls_from_a: int = 0
    # Depth comparison (for matched facts)
    matched_facts: int = 0
    b_deeper: int = 0
    a_deeper: int = 0
    tied: int = 0
    # Domain quality
    academic_urls_b: int = 0
    # Derived scores
    faithfulness_score_b: float = 0.0  # supported / (supported + unsupported)
    groundedness_score_b: float = 0.0  # cited_facts / total_facts


@dataclass
class TableResult:
    matched: int = 0
    b_rubric_wins: int = 0
    a_rubric_wins: int = 0
    new_in_b: int = 0
    dropped_by_b: int = 0


@dataclass
class ChartResult:
    matched: int = 0
    b_better: int = 0
    a_better: int = 0
    new_in_b: int = 0
    dropped_by_b: int = 0


@dataclass
class ComparisonResult:
    winner: str = ""  # "A", "B", or "TIE"
    confidence: str = ""  # "high", "medium", "low"
    weighted_score: float = 0.0
    pyramid: PyramidResult = field(default_factory=PyramidResult)
    mece: MECEResult = field(default_factory=MECEResult)
    depth_coverage: DepthCoverageResult = field(default_factory=DepthCoverageResult)
    tables: TableResult = field(default_factory=TableResult)
    charts: ChartResult = field(default_factory=ChartResult)
    penalties_a: PenaltyResult = field(default_factory=PenaltyResult)
    penalties_b: PenaltyResult = field(default_factory=PenaltyResult)
    rationale: str = ""


# ---------------------------------------------------------------------------
# Gemini API
# ---------------------------------------------------------------------------


def _get_text_api_key() -> str:
    """Get API key for text model (dp.tech proxy)."""
    key = os.environ.get(GEMINI_TEXT_API_KEY_ENV)
    if not key:
        print(f"Error: Set {GEMINI_TEXT_API_KEY_ENV} environment variable.", file=sys.stderr)
        sys.exit(1)
    return key


def _get_vision_api_key() -> str:
    """Get API key for vision model (dp.tech)."""
    key = os.environ.get(GEMINI_VISION_API_KEY_ENV) or os.environ.get(GEMINI_TEXT_API_KEY_ENV)
    if not key:
        print(f"Error: Set {GEMINI_VISION_API_KEY_ENV} environment variable.", file=sys.stderr)
        sys.exit(1)
    return key


def _call_gemini(
    prompt: str,
    system_instruction: str = "",
    temperature: float = 0.1,
    max_retries: int = 3,
) -> str:
    """Call Gemini text model (2.5 Flash) via dp.tech OpenAI-compatible API."""
    api_key = _get_text_api_key()
    url = f"{GEMINI_TEXT_API_BASE}/chat/completions"

    messages = []
    if system_instruction:
        messages.append({"role": "system", "content": system_instruction})
    messages.append({"role": "user", "content": prompt})

    body = {
        "model": GEMINI_TEXT_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=120)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, IndexError) as e:
            print(
                f"  Text API attempt {attempt}/{max_retries} failed: {e}",
                file=sys.stderr,
            )
            if attempt < max_retries:
                time.sleep(2**attempt)
    print("Error: Text API failed after all retries.", file=sys.stderr)
    return ""


def _image_to_data_url(image_path: str) -> str | None:
    """Convert a local image file to a base64 data URL for OpenAI vision API."""
    try:
        mime, _ = mimetypes.guess_type(image_path)
        if not mime:
            mime = "image/png"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        return f"data:{mime};base64,{b64}"
    except (OSError, IOError) as e:
        print(f"  Could not read image {image_path}: {e}", file=sys.stderr)
        return None


def _call_gemini_vision(text_prompt: str, image_paths: list[str] | None = None, max_retries: int = 3) -> str:
    """Call Gemini vision model via dp.tech OpenAI-compatible API.
    Accepts a text prompt and optional list of local image file paths.
    Falls back to text-only if no images provided.
    """
    api_key = _get_vision_api_key()
    url = f"{GEMINI_VISION_API_BASE}/chat/completions"

    # Build content parts
    content_parts = [{"type": "text", "text": text_prompt}]
    if image_paths:
        for path in image_paths:
            data_url = _image_to_data_url(path)
            if data_url:
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": data_url}
                })

    # If no images were loaded, fall back to text-only model
    if len(content_parts) == 1:
        return _call_gemini(text_prompt)

    body = {
        "model": GEMINI_VISION_MODEL,
        "messages": [{"role": "user", "content": content_parts}],
        "temperature": 0.1,
        "stream": False,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=120)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, IndexError) as e:
            print(
                f"  Vision API attempt {attempt}/{max_retries} failed: {e}",
                file=sys.stderr,
            )
            if attempt < max_retries:
                time.sleep(2**attempt)
    print("Error: Vision API failed after all retries.", file=sys.stderr)
    return ""


def _call_gemini_json(prompt: str, system_instruction: str = "") -> dict | list | None:
    """Call Gemini and parse JSON from response. Returns None on failure."""
    raw = _call_gemini(prompt, system_instruction)
    if not raw:
        return None
    # Try to extract JSON from markdown code blocks or raw text
    json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", raw, re.DOTALL)
    text = json_match.group(1).strip() if json_match else raw.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try to find JSON array or object in the text
        for pattern in [r"(\[.*\])", r"(\{.*\})"]:
            m = re.search(pattern, text, re.DOTALL)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    continue
        print(f"Warning: Could not parse JSON from Gemini response.", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Module 1: Pyramid Structure
# ---------------------------------------------------------------------------


def check_pyramid(report_b: str) -> PyramidResult:
    """Check if report B puts its most important finding first."""
    prompt = f"""You are evaluating the structure of a research report.

Answer this ONE question with ONLY "YES" or "NO":

Does this report put its single most important finding or conclusion
in the very first paragraph or executive summary section, such that
a reader who only reads the first 10% of the report gets the key message?

Report:
---
{report_b[:8000]}
---

Answer (YES or NO):"""

    response = _call_gemini(prompt).strip().upper()
    has_pyramid = "YES" in response
    return PyramidResult(has_pyramid=has_pyramid)


# ---------------------------------------------------------------------------
# Module 2: MECE Check (binary gate, not pairwise)
# ---------------------------------------------------------------------------

# Few-shot examples for MECE judgment
MECE_FEW_SHOTS = """
Example 1 — Partition by pipeline stage

Outline

Data: collection, curation, labeling, augmentation
Model: architecture design, parameterization, inductive biases
Training: objectives, optimization, regularization, scaling strategies
Inference and serving: latency, throughput, compression, deployment
Evaluation: metrics, benchmarks, error analysis, robustness testing

Why this is MECE-style Each section is assigned to a distinct stage of the end-to-end ML lifecycle. A topic belongs to the stage where it is primarily decided or executed, so the overlap is limited.

Partition logic adopted This outline uses pipeline-stage decomposition. That is one of the cleanest MECE patterns because the stages naturally follow the workflow of building and operating a system.

Why this works well in research writing It is especially useful for survey papers, system papers, and framework overviews where the reader needs a full map of the process from input data to final evaluation.

Example 2 — Partition by system abstraction level

Outline

Device level: transistor technologies, memory cells, photonic or analog primitives
Chip level: accelerator architecture, cores, on-chip memory, interconnect
Node level: server design, memory subsystems, storage, local scheduling
Cluster level: multi-node communication, orchestration, distributed training infrastructure
Application level: workload requirements, deployment targets, task-specific system constraints

Why this is MECE-style Each section corresponds to a different system level. The outline moves upward from physical building blocks to full application behavior.

Partition logic adopted This outline uses abstraction-layer decomposition. It partitions the field according to where in the stack the problem primarily lives.

Why this works well in research writing This is common in systems, architecture, and hardware-software co-design work because it helps readers reason about where a contribution sits in the stack.

Example 3 — Partition by method family

Outline

Retrieval-based methods: nearest-neighbor retrieval, database lookup, memory-augmented querying
Generative methods: autoregressive generation, diffusion-based generation, direct synthesis
Hybrid methods: retrieve-then-generate, generate-then-rerank, tool-augmented generation
Rule- or program-based methods: symbolic reasoning, hand-coded constraints, formal planners

Why this is MECE-style The categories are based on the dominant mechanism used to solve the task. Each section describes a different method family rather than mixing methods, data, and deployment concerns.

Partition logic adopted This outline uses methodological decomposition. It organizes the field by the core technical mechanism.

Why this works well in research writing This is useful in literature reviews or taxonomy papers where the goal is to compare solution families rather than the implementation stack.

Example 4 — Partition by temporal horizon

Outline

Pre-training: representation learning from broad corpora or large-scale pretext tasks
Fine-tuning or adaptation: domain adaptation, instruction tuning, parameter-efficient adaptation
Inference-time reasoning: prompting, search, tool use, retrieval, self-correction
Post-deployment monitoring: feedback collection, drift detection, online evaluation, model updates

Why this is MECE-style Each category belongs to a different time horizon in the model lifecycle. A decision is grouped by when it is mainly applied.

Partition logic adopted This outline uses time-based decomposition. It separates what happens before deployment, during adaptation, at inference, and after release.

Why this works well in research writing This is strong for papers discussing model lifecycle management, optimization strategy, or where the contribution can happen at different operational stages.

Part II. Four classic non-MECE examples
Example 1 — Overlapping topic names

Outline

AI chip design for deep learning
Hardware for machine learning acceleration
Edge deployment of AI models

Why this is not MECE The first two categories overlap heavily. Both are about AI acceleration hardware, and it is unclear what belongs only in one versus the other. The buckets are not mutually exclusive.

Main failure mode This fails because of semantic overlap between section names.

Example 2 — Mixing different partition axes

Outline

Power delivery in data centers
Cooling solutions for dense compute
Model compression algorithms
Compiler support for AI workloads

Why this is not MECE These categories are drawn from different dimensions at once. Some are infrastructure topics, some are algorithms, and one is software tooling. There is no single partition rule behind the outline.

Main failure mode This fails because it uses mixed decomposition logic rather than one consistent organizing principle.

Example 3 — Incomplete coverage disguised as structure

Outline

Training algorithms
Model architectures
Benchmark results

Why this is not MECE Even if these categories look distinct, they do not cover the whole research space cleanly. Important parts such as data, deployment, inference behavior, and evaluation design are either missing or ambiguously absorbed.

Main failure mode This fails because it is not collectively exhaustive.

Example 4 — Same concept appearing at multiple levels

Outline

Memory systems
Data movement optimization
Chip architecture
System-level efficiency

Why this is not MECE Data movement optimization cuts across memory systems, chip architecture, and system-level efficiency. It is not a clean standalone bucket under this outline because it reappears inside the others.

Main failure mode This fails because one topic is actually a cross-cutting concern, not a disjoint category.
""".strip()


def _extract_outline(report: str) -> list[dict]:
    """Step 1: Split report by ## headers, ask LLM to summarize each section
    into one sentence. Returns list of {heading, summary}."""

    # Deterministic: split by level-2 headers
    sections = []
    current_heading = None
    current_content = []

    for line in report.split("\n"):
        if line.startswith("## "):
            if current_heading is not None:
                sections.append(
                    {
                        "heading": current_heading,
                        "content": "\n".join(current_content)[:2000],
                    }
                )
            current_heading = line.lstrip("# ").strip()
            current_content = []
        elif current_heading is not None:
            current_content.append(line)

    if current_heading is not None:
        sections.append(
            {
                "heading": current_heading,
                "content": "\n".join(current_content)[:2000],
            }
        )

    if not sections:
        return []

    # LLM call: summarize each section into one sentence
    sections_text = ""
    for i, s in enumerate(sections):
        sections_text += f"\nSection {i+1}: \"{s['heading']}\"\n{s['content'][:1500]}\n"

    prompt = f"""For each section below, write exactly ONE sentence summarizing what it covers.

{sections_text}

Return a JSON array of strings, one summary per section. Example:
["Section 1 covers X", "Section 2 covers Y"]"""

    result = _call_gemini_json(prompt)
    outline = []
    if result and isinstance(result, list):
        for i, summary in enumerate(result):
            heading = sections[i]["heading"] if i < len(sections) else f"Section {i+1}"
            outline.append({"heading": heading, "summary": str(summary)})
    else:
        # Fallback: use headings only
        for s in sections:
            outline.append({"heading": s["heading"], "summary": s["heading"]})

    return outline


def _judge_mece(outline: list[dict]) -> tuple[bool, str]:
    """Step 2: Ask LLM with few-shot examples whether the outline is MECE.
    Returns (is_mece, remark)."""

    if not outline:
        return False, "No sections found in report."

    outline_text = "\n".join(
        f"- \"{item['heading']}: {item['summary']}\"" for item in outline
    )

    prompt = f"""You are an expert at evaluating document structure using the MECE principle
(Mutually Exclusive, Collectively Exhaustive).

MECE means:
- Mutually Exclusive: no two sections overlap in what they cover
- Collectively Exhaustive: together, all sections cover the entire topic with no major gaps

Here are examples of MECE and NOT MECE outlines:

In research articles, “great MECE examples” usually come from one explicit partition principle.
For example:

by time: pre-training / post-training / inference
by scale: device / chip / node / cluster
by method family: retrieval-based / generation-based / hybrid
by pipeline stage: data / model / training / serving / evaluation

Those are stronger because each bucket comes from the same dimension.

{MECE_FEW_SHOTS}

Now evaluate this outline:

Outline:
{outline_text}

Respond in this exact JSON format:
{{"verdict": "MECE" or "NOT MECE", "reason": "one sentence explaining why"}}"""

    result = _call_gemini_json(prompt)
    if result and isinstance(result, dict):
        verdict = str(result.get("verdict", "")).upper()
        reason = str(result.get("reason", ""))
        is_mece = "MECE" in verdict and "NOT" not in verdict
        return is_mece, reason

    return False, "Could not determine MECE status."


def check_mece(report_b: str) -> MECEResult:
    """Module 2: Binary MECE check on report B.
    Step 1: Extract outline (deterministic split + LLM summarize)
    Step 2: Few-shot LLM judge on the outline (YES/NO)"""

    outline = _extract_outline(report_b)
    is_mece, remark = _judge_mece(outline)

    return MECEResult(
        is_mece=is_mece,
        outline=outline,
        remark=remark,
    )


# ---------------------------------------------------------------------------
# Module 3: Depth, Coverage & Citation Verification
# (Following the citation-first pipeline from HOW_CITATION_CHECKING_WORKS.md)
# ---------------------------------------------------------------------------

# Domain authority classification (from fact_eval.py)
DOMAIN_TYPES = {
    "academic": [
        ".edu",
        ".ac.",
        "arxiv.org",
        "scholar.google",
        "researchgate.net",
        "ieee.org",
        "acm.org",
        "springer.com",
        "nature.com",
        "science.org",
    ],
    "government": [".gov", ".mil"],
    "organization": [".org"],
    "news": [
        "news",
        "reuters",
        "bloomberg",
        "techcrunch",
        "wired.com",
        "technologyreview",
    ],
}

# URL content cache to avoid re-fetching
_url_cache: dict[str, str] = {}


def _classify_domain(url: str) -> str:
    """Classify a URL into a domain type."""
    url_lower = url.lower()
    for dtype, patterns in DOMAIN_TYPES.items():
        if any(p in url_lower for p in patterns):
            return dtype
    return "commercial"


# --- Step 1: Extract all URLs from report (deterministic, regex) ---


def _extract_all_urls(report: str) -> list[str]:
    """Extract all unique URLs from a report using regex. No LLM needed."""
    url_pattern = r'https?://[^\s\)\]>"\'，。）\u0060]+'
    urls = re.findall(url_pattern, report)
    # Clean trailing punctuation
    cleaned = []
    for url in urls:
        url = url.rstrip(".,;:!?")
        if len(url) > 10:  # skip tiny fragments
            cleaned.append(url)
    return list(dict.fromkeys(cleaned))  # deduplicate, preserve order


def _count_citation_markers(report: str) -> int:
    """Count citation markers like [1], [2,3], [^note] in the report."""
    markers = set()
    for m in re.finditer(r"\[(\d+)\]", report):
        markers.add(m.group())
    for m in re.finditer(r"\[\^[\w-]+\]", report):
        markers.add(m.group())
    return len(markers)


# --- Step 2: Fetch source content from URLs ---


def _fetch_url_content(url: str, max_length: int = 5000) -> str:
    """Fetch text content from a URL. Uses Jina Reader API if available,
    falls back to direct requests. Caches results."""
    if url in _url_cache:
        return _url_cache[url]

    content = ""
    jina_key = os.environ.get("JINA_API_KEY")

    # Try Jina Reader API first (better at extracting text from pages)
    if jina_key:
        try:
            jina_url = "https://r.jina.ai/" + url
            headers = {"Authorization": "Bearer " + jina_key}
            resp = requests.get(jina_url, headers=headers, timeout=30)
            if resp.status_code == 200:
                content = resp.text[:max_length]
        except requests.RequestException:
            pass

    # Fallback: direct fetch with basic HTML stripping
    if not content:
        try:
            headers = {"User-Agent": "Mozilla/5.0"}
            resp = requests.get(url, headers=headers, timeout=15)
            resp.raise_for_status()
            # Basic HTML tag stripping
            text = re.sub(r"<[^>]+>", " ", resp.text)
            text = re.sub(r"\s+", " ", text).strip()
            content = text[:max_length]
        except requests.RequestException:
            content = ""

    _url_cache[url] = content
    return content


# --- Step 3: Extract fact-URL pairs per section (LLM, scoped) ---


def _extract_facts_by_section(report: str) -> list[dict]:
    """Split report into sections, extract fact-URL pairs from each.
    Each fact is scoped to a section — more reliable than whole-report extraction.
    Returns list of {fact, url, section}."""

    # Deterministic split by ## headers
    sections = []
    current_heading = ""
    current_lines = []

    for line in report.split("\n"):
        if line.startswith("## "):
            if current_lines:
                sections.append(
                    {
                        "heading": current_heading,
                        "content": "\n".join(current_lines),
                    }
                )
            current_heading = line.lstrip("# ").strip()
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        sections.append(
            {
                "heading": current_heading,
                "content": "\n".join(current_lines),
            }
        )

    all_facts = []
    for section in sections:
        content = section["content"][:4000]
        if len(content.strip()) < 50:
            continue

        prompt = f"""Extract all factual claims from this section of a research report.
For each fact, include the URL it cites (if any).

Section: "{section['heading']}"
---
{content}
---

Return a JSON array:
[{{"fact": "the factual claim", "url": "https://... or null if uncited"}}]

Guidelines:
- A fact is a verifiable statement (statistic, name, date, technical claim)
- Exclude opinions, speculation, and methodology descriptions
- Map citation markers [N] to their actual URLs from the text
- If a fact has no citation, set url to null"""

        result = _call_gemini_json(prompt)
        if result and isinstance(result, list):
            for item in result:
                if isinstance(item, dict) and item.get("fact"):
                    item["section"] = section["heading"]
                    all_facts.append(item)

    return all_facts


# --- Step 4: Verify claims against source content (LLM) ---


def _verify_facts_against_sources(
    facts: list[dict], sample_size: int = 30
) -> list[dict]:
    """Verify a sample of facts against their cited sources.
    Following the pattern from fact_eval.py: fetch URL, ask LLM if fact is supported.
    Returns facts with added 'result' field: supported/unsupported/unknown."""

    # Only verify facts that have URLs
    cited_facts = [f for f in facts if f.get("url")]
    if not cited_facts:
        return facts

    # Sample if too many (cost control)
    import random

    if len(cited_facts) > sample_size:
        sample = random.sample(cited_facts, sample_size)
    else:
        sample = cited_facts

    for fact in sample:
        url = fact["url"]
        source_content = _fetch_url_content(url)

        if not source_content or len(source_content) < 50:
            fact["result"] = "unknown"
            fact["reason"] = "Could not fetch source content"
            continue

        prompt = f"""Verify whether this factual claim is supported by the reference content.

Claim: {fact['fact']}

Reference content (from {url}):
---
{source_content[:3000]}
---

Respond with ONLY one of:
- "supported" — the reference content confirms or contains this fact
- "unsupported" — the reference content contradicts or does not contain this fact
- "unknown" — the reference content is insufficient to verify

Return JSON: {{"result": "supported/unsupported/unknown", "reason": "brief explanation"}}"""

        result = _call_gemini_json(prompt)
        if result and isinstance(result, dict):
            fact["result"] = str(result.get("result", "unknown")).lower()
            fact["reason"] = str(result.get("reason", ""))
        else:
            fact["result"] = "unknown"
            fact["reason"] = "Verification failed"

    # Mark unsampled cited facts as "not_checked"
    sampled_set = set(id(f) for f in sample)
    for f in facts:
        if "result" not in f:
            f["result"] = "not_checked"

    return facts


# --- Step 5: Compare coverage & depth between reports ---


def _compare_url_coverage(urls_a: list[str], urls_b: list[str]) -> tuple[int, int, int]:
    """Compare URL sets. Returns (shared, new_in_b, lost_from_a)."""
    set_a = set(urls_a)
    set_b = set(urls_b)
    shared = len(set_a & set_b)
    new_in_b = len(set_b - set_a)
    lost_from_a = len(set_a - set_b)
    return shared, new_in_b, lost_from_a


def _compare_depth_on_matched(
    facts_a: list[dict], facts_b: list[dict]
) -> tuple[int, int, int]:
    """For facts about the same topic (matched by URL or section),
    compare which report goes deeper. Uses batched LLM calls."""

    # Group facts by URL for matching
    by_url_a = {}
    for f in facts_a:
        url = f.get("url")
        if url:
            by_url_a.setdefault(url, []).append(f)

    by_url_b = {}
    for f in facts_b:
        url = f.get("url")
        if url:
            by_url_b.setdefault(url, []).append(f)

    # Find shared URLs
    shared_urls = set(by_url_a.keys()) & set(by_url_b.keys())
    if not shared_urls:
        return 0, 0, 0

    # Build pairs: for each shared URL, combine all facts from each side
    pairs = []
    for url in list(shared_urls)[:50]:  # cap at 50 to control cost
        text_a = "; ".join(f.get("fact", "") for f in by_url_a[url])
        text_b = "; ".join(f.get("fact", "") for f in by_url_b[url])
        pairs.append((text_a, text_b, url))

    if not pairs:
        return 0, 0, 0

    # Batch comparison
    batch_size = 15
    b_deeper = 0
    a_deeper = 0
    tied = 0

    for i in range(0, len(pairs), batch_size):
        batch = pairs[i : i + batch_size]
        pairs_text = ""
        for j, (ta, tb, url) in enumerate(batch):
            pairs_text += (
                f"\nPair {j+1} (source: {url}):\n  A: {ta[:500]}\n  B: {tb[:500]}\n"
            )

        prompt = f"""For each pair below, both reports cite the same source URL.
Compare which report extracts MORE depth, detail, and insight from that source.
Answer "A", "B", or "TIE" for each pair.

{pairs_text}

Return a JSON array of strings, one per pair. Example: ["B", "A", "TIE"]"""

        result = _call_gemini_json(prompt)
        if result and isinstance(result, list):
            for verdict in result:
                v = str(verdict).strip().upper()
                if v == "B":
                    b_deeper += 1
                elif v == "A":
                    a_deeper += 1
                else:
                    tied += 1
        else:
            tied += len(batch)

    return b_deeper, a_deeper, tied


# --- Orchestrator for Module 3 ---


def run_depth_coverage(report_a: str, report_b: str) -> DepthCoverageResult:
    """Full Module 3: Citation-first pipeline.
    Step 1: Extract URLs (deterministic regex)
    Step 2: Extract facts per section (scoped LLM calls)
    Step 3: Verify facts against sources (LLM + URL fetch)
    Step 4: Compare coverage (URL set comparison, deterministic)
    Step 5: Compare depth on shared sources (LLM)
    """
    # Step 1: Extract URLs deterministically
    urls_a = _extract_all_urls(report_a)
    urls_b = _extract_all_urls(report_b)
    markers_a = _count_citation_markers(report_a)
    markers_b = _count_citation_markers(report_b)

    # Step 2: Extract facts per section
    facts_a = _extract_facts_by_section(report_a)
    facts_b = _extract_facts_by_section(report_b)

    # Step 3: Verify facts in report B against sources
    facts_b = _verify_facts_against_sources(facts_b)

    # Count verification results for B
    supported_b = sum(1 for f in facts_b if f.get("result") == "supported")
    unsupported_b = sum(1 for f in facts_b if f.get("result") == "unsupported")
    unknown_b = sum(1 for f in facts_b if f.get("result") == "unknown")

    # Faithfulness & groundedness scores
    verified_b = supported_b + unsupported_b
    cited_b = sum(1 for f in facts_b if f.get("url"))
    faithfulness = supported_b / verified_b if verified_b > 0 else 0.0
    groundedness = cited_b / len(facts_b) if facts_b else 0.0

    # Step 4: Coverage comparison (deterministic URL set diff)
    shared, new_in_b, lost_from_a = _compare_url_coverage(urls_a, urls_b)

    # Domain quality for B
    academic_b = sum(1 for u in urls_b if _classify_domain(u) == "academic")

    # Step 5: Depth comparison on shared sources
    b_deeper, a_deeper, tied = _compare_depth_on_matched(facts_a, facts_b)

    return DepthCoverageResult(
        total_citations_a=markers_a,
        total_citations_b=markers_b,
        unique_urls_a=len(set(urls_a)),
        unique_urls_b=len(set(urls_b)),
        total_facts_a=len(facts_a),
        total_facts_b=len(facts_b),
        supported_b=supported_b,
        unsupported_b=unsupported_b,
        unknown_b=unknown_b,
        shared_urls=shared,
        new_urls_in_b=new_in_b,
        lost_urls_from_a=lost_from_a,
        matched_facts=b_deeper + a_deeper + tied,
        b_deeper=b_deeper,
        a_deeper=a_deeper,
        tied=tied,
        academic_urls_b=academic_b,
        faithfulness_score_b=faithfulness,
        groundedness_score_b=groundedness,
    )


# ---------------------------------------------------------------------------
# Module 4: Tables — Rubric-Based Comparison
# ---------------------------------------------------------------------------

TABLE_RUBRIC = [
    "Has clear column headers",
    "Has consistent data formatting",
    "Data is logically ordered (sortable)",
    "Includes source/citation for the data",
    "No empty cells or missing data",
    "Appropriate level of detail (not too sparse, not cluttered)",
    "Uses correct units where applicable",
    "Totals/summaries where appropriate",
]


def extract_tables(report: str) -> list[dict]:
    """Extract all tables from a report."""
    prompt = f"""Extract all tables from this research report.
For each table, provide:
- "topic": what the table is about (brief description)
- "content": the full table content as markdown

Return a JSON array. If there are no tables, return [].

Report:
---
{report}
---

Return ONLY the JSON array."""

    result = _call_gemini_json(prompt)
    if result and isinstance(result, list):
        return result
    return []


def match_tables(
    tables_a: list[dict], tables_b: list[dict]
) -> tuple[list[tuple], list[dict], list[dict]]:
    """Match tables between reports by topic."""
    if not tables_a and not tables_b:
        return [], [], []
    if not tables_a:
        return [], tables_b, []
    if not tables_b:
        return [], [], tables_a

    topics_a = [t.get("topic", "") for t in tables_a]
    topics_b = [t.get("topic", "") for t in tables_b]

    prompt = f"""Match tables from two reports by their topic/content similarity.

Tables in Report A: {json.dumps(topics_a, ensure_ascii=False)}
Tables in Report B: {json.dumps(topics_b, ensure_ascii=False)}

Return JSON:
{{
  "matched": [[index_a, index_b], ...],
  "only_in_b": [index_b, ...],
  "only_in_a": [index_a, ...]
}}"""

    result = _call_gemini_json(prompt)
    if not result or not isinstance(result, dict):
        return [], tables_b, tables_a

    matched = []
    for pair in result.get("matched", []):
        if isinstance(pair, list) and len(pair) == 2:
            ia, ib = int(pair[0]), int(pair[1])
            if 0 <= ia < len(tables_a) and 0 <= ib < len(tables_b):
                matched.append((tables_a[ia], tables_b[ib]))

    new_in_b = [
        tables_b[i]
        for i in result.get("only_in_b", [])
        if isinstance(i, int) and 0 <= i < len(tables_b)
    ]
    lost_from_a = [
        tables_a[i]
        for i in result.get("only_in_a", [])
        if isinstance(i, int) and 0 <= i < len(tables_a)
    ]

    return matched, new_in_b, lost_from_a


def compare_table_rubric(table_a: dict, table_b: dict) -> tuple[int, int]:
    """Compare two matched tables against rubric. Returns (b_wins, a_wins)."""
    rubric_text = "\n".join(f"{i+1}. {r}" for i, r in enumerate(TABLE_RUBRIC))

    prompt = f"""Compare these two tables against each rubric criterion.
For each criterion, answer "A" if Table A is better, "B" if Table B is better, or "TIE".

Rubric:
{rubric_text}

Table A:
{table_a.get('content', '')[:3000]}

Table B:
{table_b.get('content', '')[:3000]}

Return a JSON array of {len(TABLE_RUBRIC)} strings, one per rubric item.
Example: ["B", "A", "TIE", "B", "A", "B", "TIE", "B"]"""

    result = _call_gemini_json(prompt)
    b_wins = 0
    a_wins = 0
    if result and isinstance(result, list):
        for v in result:
            verdict = str(v).strip().upper()
            if verdict == "B":
                b_wins += 1
            elif verdict == "A":
                a_wins += 1
    return b_wins, a_wins


def run_tables(report_a: str, report_b: str) -> TableResult:
    """Full Module 4: extract, match, compare tables."""
    tables_a = extract_tables(report_a)
    tables_b = extract_tables(report_b)
    matched, new_in_b, lost_from_a = match_tables(tables_a, tables_b)

    total_b_wins = 0
    total_a_wins = 0
    for ta, tb in matched:
        bw, aw = compare_table_rubric(ta, tb)
        total_b_wins += bw
        total_a_wins += aw

    return TableResult(
        matched=len(matched),
        b_rubric_wins=total_b_wins,
        a_rubric_wins=total_a_wins,
        new_in_b=len(new_in_b),
        dropped_by_b=len(lost_from_a),
    )


# ---------------------------------------------------------------------------
# Module 5: Charts & Academic Illustrations — Pairwise Comparison
# ---------------------------------------------------------------------------


def extract_charts(report: str) -> list[dict]:
    """Extract all charts, diagrams, and illustrations from a report."""
    prompt = f"""Extract all charts, diagrams, figures, and academic illustrations
from this research report. Include: heatmaps, histograms, bar charts, scatter plots,
architecture diagrams, taxonomy trees, flowcharts, etc.

For each, provide:
- "type": the chart type (e.g. "heatmap", "architecture diagram", "histogram")
- "topic": what it illustrates
- "content": the full content (code, description, or markdown representation)

Return a JSON array. If there are no charts/diagrams, return [].

Report:
---
{report}
---

Return ONLY the JSON array."""

    result = _call_gemini_json(prompt)
    if result and isinstance(result, list):
        return result
    return []


def match_charts(
    charts_a: list[dict], charts_b: list[dict]
) -> tuple[list[tuple], list[dict], list[dict]]:
    """Match charts between reports."""
    if not charts_a and not charts_b:
        return [], [], []
    if not charts_a:
        return [], charts_b, []
    if not charts_b:
        return [], [], charts_a

    descs_a = [f"{c.get('type', '')}:{c.get('topic', '')}" for c in charts_a]
    descs_b = [f"{c.get('type', '')}:{c.get('topic', '')}" for c in charts_b]

    prompt = f"""Match charts/diagrams from two reports by their type and topic.

Charts in Report A: {json.dumps(descs_a, ensure_ascii=False)}
Charts in Report B: {json.dumps(descs_b, ensure_ascii=False)}

Return JSON:
{{
  "matched": [[index_a, index_b], ...],
  "only_in_b": [index_b, ...],
  "only_in_a": [index_a, ...]
}}"""

    result = _call_gemini_json(prompt)
    if not result or not isinstance(result, dict):
        return [], charts_b, charts_a

    matched = []
    for pair in result.get("matched", []):
        if isinstance(pair, list) and len(pair) == 2:
            ia, ib = int(pair[0]), int(pair[1])
            if 0 <= ia < len(charts_a) and 0 <= ib < len(charts_b):
                matched.append((charts_a[ia], charts_b[ib]))

    new_in_b = [
        charts_b[i]
        for i in result.get("only_in_b", [])
        if isinstance(i, int) and 0 <= i < len(charts_b)
    ]
    lost_from_a = [
        charts_a[i]
        for i in result.get("only_in_a", [])
        if isinstance(i, int) and 0 <= i < len(charts_a)
    ]

    return matched, new_in_b, lost_from_a


def compare_chart_pair(chart_a: dict, chart_b: dict) -> str:
    """Compare two matched charts. Returns 'A', 'B', or 'TIE'.
    Uses vision model (dp.tech) if image files exist, text model otherwise."""
    img_a_path = chart_a.get("image_path")
    img_b_path = chart_b.get("image_path")

    prompt = (
        "Compare these two academic diagrams/charts. "
        "Which one is better in terms of: clarity, data accuracy, "
        "visual quality, labeling, and informativeness? "
        "Answer with ONLY one word: 'A', 'B', or 'TIE'. "
        f"Chart A type: {chart_a.get('type', 'unknown')}. "
        f"Chart B type: {chart_b.get('type', 'unknown')}."
    )

    # If both charts have image files, use vision model
    if img_a_path and img_b_path:
        response = _call_gemini_vision(prompt, [img_a_path, img_b_path]).strip().upper()
    else:
        # Fallback to text-only comparison using chart content
        prompt += (
            f"\n\nChart A content:\n{chart_a.get('content', '')[:3000]}"
            f"\n\nChart B content:\n{chart_b.get('content', '')[:3000]}"
        )
        response = _call_gemini(prompt).strip().upper()

    if "A" in response and "B" not in response:
        return "A"
    elif "B" in response and "A" not in response:
        return "B"
    return "TIE"


def run_charts(report_a: str, report_b: str) -> ChartResult:
    """Full Module 5: extract, match, compare charts."""
    charts_a = extract_charts(report_a)
    charts_b = extract_charts(report_b)
    matched, new_in_b, lost_from_a = match_charts(charts_a, charts_b)

    b_better = 0
    a_better = 0
    for ca, cb in matched:
        winner = compare_chart_pair(ca, cb)
        if winner == "B":
            b_better += 1
        elif winner == "A":
            a_better += 1

    return ChartResult(
        matched=len(matched),
        b_better=b_better,
        a_better=a_better,
        new_in_b=len(new_in_b),
        dropped_by_b=len(lost_from_a),
    )


# ---------------------------------------------------------------------------
# Penalties
# ---------------------------------------------------------------------------


def count_citations(report: str) -> int:
    """Count citation references in a report (heuristic)."""
    patterns = [
        r"\[\d+\]",  # [1], [23]
        r"\[\d+,\s*\d+",  # [1, 2, ...]
        r"\[\^[\w-]+\]",  # [^footnote]
        r"\((?:https?://)[^\)]+\)",  # (https://...)
    ]
    urls = set()
    refs = set()
    for p in patterns:
        for m in re.finditer(p, report):
            refs.add(m.group())
    # Also count unique URLs
    for m in re.finditer(r'https?://[^\s\)\]>"]+', report):
        urls.add(m.group())
    return max(len(refs), len(urls))


def check_hallucinations(report: str) -> tuple[int, list[dict]]:
    """
    Check report for hallucinated/fake citations.

    Interface contract:
    - Input: full markdown text of the report
    - Output: (count_of_fakes, list_of_dicts_with_details)

    Currently returns (0, []) — user will plug in the citation checking
    pipeline from HOW_CITATION_CHECKING_WORKS.md (System 2 / fact_eval.py).
    """
    return 0, []


def compute_penalties(report: str) -> PenaltyResult:
    """Compute all penalty factors for a report."""
    citation_count = count_citations(report)
    hallucination_count, _ = check_hallucinations(report)

    # Citation count penalty: 0 if at target, scales linearly below target
    if citation_count >= CITATION_TARGET:
        citation_penalty = 0.0
    else:
        ratio = citation_count / CITATION_TARGET if CITATION_TARGET > 0 else 0
        citation_penalty = (1 - ratio) * 20.0  # max 20 point penalty

    hallucination_penalty = hallucination_count * FAKE_CITATION_PENALTY

    return PenaltyResult(
        hallucination_count=hallucination_count,
        hallucination_penalty=hallucination_penalty,
        citation_count=citation_count,
        citation_penalty=citation_penalty,
    )


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def evaluate(report_a: str, report_b: str) -> ComparisonResult:
    """Run all 5 modules + penalties, decide winner."""
    print("Module 1: Checking pyramid structure...", file=sys.stderr)
    pyramid = check_pyramid(report_b)

    print("Module 2: Checking MECE structure...", file=sys.stderr)
    mece = check_mece(report_b)

    print("Module 3: Analyzing depth & coverage...", file=sys.stderr)
    dc = run_depth_coverage(report_a, report_b)

    print("Module 4: Comparing tables...", file=sys.stderr)
    tables = run_tables(report_a, report_b)

    print("Module 5: Comparing charts & illustrations...", file=sys.stderr)
    charts = run_charts(report_a, report_b)

    print("Computing penalties...", file=sys.stderr)
    penalties_a = compute_penalties(report_a)
    penalties_b = compute_penalties(report_b)

    # Compute weighted score (positive = B wins)
    signals = {
        "pyramid": 1.0 if pyramid.has_pyramid else -1.0,
        "mece": 1.0 if mece.is_mece else -1.0,
        "depth": float(dc.b_deeper - dc.a_deeper),
        "coverage": float(dc.new_urls_in_b - dc.lost_urls_from_a),
        "tables": float(tables.b_rubric_wins - tables.a_rubric_wins)
        - tables.dropped_by_b * TABLE_DROP_PENALTY,
        "charts": float(charts.b_better - charts.a_better)
        - charts.dropped_by_b * CHART_DROP_PENALTY,
        "chart_drops": -float(charts.dropped_by_b) * CHART_DROP_PENALTY,
        "hallucination": -float(dc.unsupported_b) * FAKE_CITATION_PENALTY,
    }

    weighted_score = sum(signals[k] * SIGNAL_WEIGHTS.get(k, 1.0) for k in signals)

    # Determine winner and confidence
    if weighted_score > 5:
        winner = "B"
        confidence = "high" if weighted_score > 15 else "medium"
    elif weighted_score < -5:
        winner = "A"
        confidence = "high" if weighted_score < -15 else "medium"
    else:
        winner = "TIE"
        confidence = "low"

    # Generate rationale
    rationale_parts = []
    if dc.b_deeper > dc.a_deeper:
        rationale_parts.append(
            f"Report B has deeper insights ({dc.b_deeper} vs {dc.a_deeper}) on shared sources"
        )
    elif dc.a_deeper > dc.b_deeper:
        rationale_parts.append(
            f"Report A has deeper insights ({dc.a_deeper} vs {dc.b_deeper}) on shared sources"
        )
    if dc.new_urls_in_b > 0:
        rationale_parts.append(f"Report B adds {dc.new_urls_in_b} new source URLs")
    if dc.lost_urls_from_a > 0:
        rationale_parts.append(
            f"Report B lost {dc.lost_urls_from_a} source URLs from A"
        )
    if dc.unsupported_b > 0:
        rationale_parts.append(
            f"Report B has {dc.unsupported_b} unsupported claims (hallucination)"
        )
    rationale_parts.append(
        f"Report B: {dc.unique_urls_b} unique URLs, {dc.total_facts_b} facts, "
        f"faithfulness={dc.faithfulness_score_b:.0%}, {dc.academic_urls_b} academic sources"
    )
    if charts.new_in_b > 0:
        rationale_parts.append(f"Report B adds {charts.new_in_b} new charts")
    if charts.dropped_by_b > 0:
        rationale_parts.append(
            f"Report B DROPPED {charts.dropped_by_b} illustrations (big penalty)"
        )
    if pyramid.has_pyramid:
        rationale_parts.append("Report B has pyramid structure")
    if mece.is_mece:
        rationale_parts.append(f"Report B is MECE: {mece.remark}")
    else:
        rationale_parts.append(f"Report B is NOT MECE: {mece.remark}")

    rationale = (
        ". ".join(rationale_parts) if rationale_parts else "Reports are similar."
    )

    return ComparisonResult(
        winner=winner,
        confidence=confidence,
        weighted_score=weighted_score,
        pyramid=pyramid,
        mece=mece,
        depth_coverage=dc,
        tables=tables,
        charts=charts,
        penalties_a=penalties_a,
        penalties_b=penalties_b,
        rationale=rationale,
    )


def evaluate_baseline(report: str) -> dict:
    """Evaluate a single report (first run, no comparison)."""
    print("Baseline: Checking pyramid...", file=sys.stderr)
    pyramid = check_pyramid(report)

    print("Baseline: Checking MECE...", file=sys.stderr)
    mece = check_mece(report)

    print("Baseline: Extracting URLs...", file=sys.stderr)
    urls = _extract_all_urls(report)
    markers = _count_citation_markers(report)
    academic = sum(1 for u in urls if _classify_domain(u) == "academic")

    print("Baseline: Extracting facts...", file=sys.stderr)
    facts = _extract_facts_by_section(report)

    print("Baseline: Verifying facts...", file=sys.stderr)
    facts = _verify_facts_against_sources(facts)
    supported = sum(1 for f in facts if f.get("result") == "supported")
    unsupported = sum(1 for f in facts if f.get("result") == "unsupported")
    verified = supported + unsupported
    faithfulness = supported / verified if verified > 0 else 0.0

    print("Baseline: Extracting tables & charts...", file=sys.stderr)
    tables = extract_tables(report)
    charts = extract_charts(report)
    penalties = compute_penalties(report)

    return {
        "mode": "baseline",
        "pyramid": pyramid.has_pyramid,
        "is_mece": mece.is_mece,
        "mece_remark": mece.remark,
        "sections": len(mece.outline),
        "fact_count": len(facts),
        "unique_urls": len(set(urls)),
        "citation_markers": markers,
        "academic_urls": academic,
        "supported_facts": supported,
        "unsupported_facts": unsupported,
        "faithfulness_score": faithfulness,
        "table_count": len(tables),
        "chart_count": len(charts),
        "citation_count": penalties.citation_count,
        "citation_penalty": penalties.citation_penalty,
    }


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------


def format_comparison(result: ComparisonResult) -> str:
    """Format comparison result as YAML-like output."""
    dc = result.depth_coverage
    t = result.tables
    c = result.charts
    pa = result.penalties_a
    pb = result.penalties_b

    return f"""---
winner: {result.winner}
confidence: {result.confidence}
weighted_score: {result.weighted_score:.1f}
---
pyramid:
  report_b_pyramid: {"YES" if result.pyramid.has_pyramid else "NO"}

formatting:
  is_mece: {"YES" if result.mece.is_mece else "NO"}
  sections: {len(result.mece.outline)}
  remark: "{result.mece.remark}"

depth_and_coverage:
  citations_a: {dc.total_citations_a}
  citations_b: {dc.total_citations_b}
  unique_urls_a: {dc.unique_urls_a}
  unique_urls_b: {dc.unique_urls_b}
  facts_a: {dc.total_facts_a}
  facts_b: {dc.total_facts_b}
  shared_urls: {dc.shared_urls}
  new_urls_in_b: {dc.new_urls_in_b}
  lost_urls_from_a: {dc.lost_urls_from_a}
  depth_matched: {dc.matched_facts}
  b_deeper: {dc.b_deeper}
  a_deeper: {dc.a_deeper}
  tied: {dc.tied}
  verification_b:
    supported: {dc.supported_b}
    unsupported: {dc.unsupported_b}
    unknown: {dc.unknown_b}
    faithfulness: {dc.faithfulness_score_b:.2f}
    groundedness: {dc.groundedness_score_b:.2f}
  academic_urls_b: {dc.academic_urls_b}

tables:
  matched: {t.matched}
  b_rubric_wins: {t.b_rubric_wins}
  a_rubric_wins: {t.a_rubric_wins}
  new_in_b: {t.new_in_b}
  dropped_by_b: {t.dropped_by_b}

charts:
  matched: {c.matched}
  b_better: {c.b_better}
  a_better: {c.a_better}
  new_in_b: {c.new_in_b}
  dropped_by_b: {c.dropped_by_b}

penalties:
  hallucination_a: {pa.hallucination_count} fakes, -{pa.hallucination_penalty:.1f} points
  hallucination_b: {pb.hallucination_count} fakes, -{pb.hallucination_penalty:.1f} points
  citation_count_a: {pa.citation_count}
  citation_count_b: {pb.citation_count}
  citation_penalty_a: -{pa.citation_penalty:.1f}
  citation_penalty_b: -{pb.citation_penalty:.1f}
---
rationale: {result.rationale}
"""


def format_baseline(result: dict) -> str:
    """Format baseline result."""
    return f"""---
mode: baseline
pyramid: {"YES" if result['pyramid'] else "NO"}
is_mece: {"YES" if result['is_mece'] else "NO"}
mece_remark: "{result['mece_remark']}"
sections: {result['sections']}
---
citations:
  markers: {result['citation_markers']}
  unique_urls: {result['unique_urls']}
  academic_urls: {result['academic_urls']}
  citation_penalty: -{result['citation_penalty']:.1f}
---
facts:
  total: {result['fact_count']}
  supported: {result['supported_facts']}
  unsupported: {result['unsupported_facts']}
  faithfulness: {result['faithfulness_score']:.2f}
---
content:
  tables: {result['table_count']}
  charts: {result['chart_count']}
---
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        description="Research Report Evaluator — pairwise comparison using Gemini as judge"
    )
    parser.add_argument(
        "reports",
        nargs="*",
        help="Report markdown files (1 for baseline, 2 for comparison)",
    )
    parser.add_argument(
        "--baseline", action="store_true", help="Single-report baseline evaluation"
    )
    parser.add_argument(
        "--topic", action="store_true", help="Print the research topic and exit"
    )
    args = parser.parse_args()

    if args.topic:
        print(RESEARCH_TOPIC)
        sys.exit(0)

    if args.baseline:
        if len(args.reports) != 1:
            print("Error: --baseline requires exactly 1 report file.", file=sys.stderr)
            sys.exit(2)
        text = Path(args.reports[0]).read_text(encoding="utf-8")
        result = evaluate_baseline(text)
        print(format_baseline(result))
        sys.exit(0)

    if len(args.reports) != 2:
        print(
            "Error: provide exactly 2 report files for comparison, or use --baseline.",
            file=sys.stderr,
        )
        sys.exit(2)

    text_a = Path(args.reports[0]).read_text(encoding="utf-8")
    text_b = Path(args.reports[1]).read_text(encoding="utf-8")

    result = evaluate(text_a, text_b)
    print(format_comparison(result))

    # Exit code: 0 if B wins or tie (improvement), 1 if A wins (regression)
    sys.exit(0 if result.winner in ("B", "TIE") else 1)


if __name__ == "__main__":
    main()
