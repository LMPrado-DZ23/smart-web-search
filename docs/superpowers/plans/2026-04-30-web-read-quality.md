# web_read 质量提升实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 web_read 从纯文本提取升级为四层 Markdown 管道，提升 LLM 内容质量和 token 效率。

**Architecture:** 在现有 trafilatura → readability → BS4 提取链路上，将输出从纯文本改为 Markdown，重写质量评分为五维加权模型，增加 section 感知截断和预览模式。

**Tech Stack:** Python 3.10+, trafilatura(markdown), markdownify, readability-lxml, BeautifulSoup4

---

## Task 1: 添加 markdownify 依赖

**Files:**
- Modify: `pyproject.toml:36` (dependencies 列表末尾)

- [ ] **Step 1: 添加依赖到 pyproject.toml**

在 `dependencies` 列表末尾（`certifi` 之后）添加 `markdownify`:

```toml
# pyproject.toml line 36, after certifi line
    "certifi>=2024.0.0",
    "markdownify>=0.14",
```

- [ ] **Step 2: 安装依赖**

Run: `pip install markdownify>=0.14`
Expected: Successfully installed markdownify

- [ ] **Step 3: 验证导入**

Run: `python3 -c "from markdownify import markdownify; print('OK')"`
Expected: OK

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "chore: add markdownify dependency for HTML-to-Markdown conversion"
```

---

## Task 2: 重构质量评分为 QualityReport + 五维评估

**Files:**
- Modify: `src/searchlight/reader/extractor.py:16-40`
- Modify: `tests/test_reader.py:70-86`

这是独立的后端改动，不涉及提取逻辑变更。

- [ ] **Step 1: 写 QualityReport dataclass 的测试**

在 `tests/test_reader.py` 的 `TestQualityScore` 类中，替换整个类的测试：

```python
class TestQualityReport:
    def test_empty_text(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("")
        assert report.overall == 0.0
        assert report.is_js_rendered is False

    def test_long_structured_markdown(self):
        from searchlight.reader.extractor import _assess_quality
        text = "# Title\n\n## Section 1\n\n" + "A" * 300 + "\n\n## Section 2\n\n" + "B" * 300 + "\n\n- item 1\n- item 2"
        report = _assess_quality(text)
        assert report.overall > 0.6
        assert report.density > 0.5
        assert report.structure > 0.3
        assert report.complete > 0.5

    def test_html_residue_penalty(self):
        from searchlight.reader.extractor import _assess_quality
        text = "Good text" + "<div>" * 10
        report = _assess_quality(text)
        assert report.html_clean < 0.5

    def test_noisy_text_penalty(self):
        from searchlight.reader.extractor import _assess_quality
        text = "cookie consent gdpr subscribe newsletter navigation menu accept privacy policy " * 20
        report = _assess_quality(text)
        assert report.noise_free < 0.5

    def test_js_rendered_detection(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Loading...", html='<html><body><div id="__NEXT_DATA__">')
        assert report.is_js_rendered is True

    def test_quality_report_to_str(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Some decent text here with enough content to score above zero.")
        s = str(report)
        assert "%" in s
        assert "density:" in s

    def test_short_text_scores_low(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Hi")
        assert report.overall < 0.5
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_reader.py::TestQualityReport -v`
Expected: FAIL — `_assess_quality` not found

- [ ] **Step 3: 在 extractor.py 中实现 QualityReport 和 _assess_quality**

在 `src/searchlight/reader/extractor.py` 顶部的 import 区域之后，`ExtractedContent` dataclass 之前，添加：

```python
import re

# JS framework markers for detecting JavaScript-rendered pages
JS_MARKERS = ["__NEXT_DATA__", "ng-app", "data-reactroot", "__NUXT__", "data-svelte", "data-v-app"]

# Noise keywords for detecting boilerplate content
_NOISE_KEYWORDS = [
    "cookie consent", "gdpr", "subscribe to our", "newsletter",
    "accept cookies", "privacy policy", "sign up for", "log in to",
    "navigation menu", "skip to content", "this site uses cookies",
]


@dataclass
class QualityReport:
    """Structured quality assessment for extracted content."""
    overall: float       # Weighted score 0.0-1.0
    density: float       # Content density (non-whitespace meaningful chars / total)
    structure: float     # Markdown structure richness (headings, lists, code)
    noise_free: float    # Absence of boilerplate noise (inverted)
    complete: float      # Completeness (title, paragraphs, uniform length)
    html_clean: float    # Absence of HTML residue (inverted)
    is_js_rendered: bool = False

    def __str__(self) -> str:
        if self.is_js_rendered:
            return "N/A (JavaScript-rendered page. Content requires browser rendering.)"
        return (
            f"{self.overall:.0%} "
            f"(density: {self.density:.0%}, structure: {self.structure:.0%}, "
            f"clean: {self.noise_free:.0%}, complete: {self.complete:.0%})"
        )
```

然后替换旧的 `_quality_score` 函数（第 24-40 行）为：

```python
def _assess_quality(text: str, html: str = "") -> "QualityReport":
    """Assess extraction quality across 5 dimensions."""
    if not text or len(text.strip()) < 10:
        # Check if JS-rendered
        is_js = bool(html) and any(marker in html for marker in JS_MARKERS)
        return QualityReport(0, 0, 0, 0, 0, 0, is_js_rendered=is_js)

    total_chars = len(text)

    # 1. Density (30%): meaningful non-whitespace chars ratio
    non_ws = len(re.sub(r'\s+', '', text))
    unique_chars = len(set(text.replace('\n', '').replace(' ', '')))
    density = min(1.0, (non_ws / max(total_chars, 1)) * 0.7 + (min(unique_chars, 50) / 50) * 0.3)

    # 2. Structure (25%): headings + lists + code blocks
    h_count = len(re.findall(r'^#{1,3}\s+', text, re.MULTILINE))
    list_count = len(re.findall(r'^[\-\*]\s+', text, re.MULTILINE))
    code_count = text.count('```') // 2
    struct_raw = (h_count * 0.15 + list_count * 0.05 + code_count * 0.1) / max(total_chars / 500, 1)
    structure = min(1.0, struct_raw)

    # 3. Noise-free (20%): boilerplate keyword detection
    text_lower = text.lower()
    noise_hits = sum(1 for kw in _NOISE_KEYWORDS if kw in text_lower)
    noise_ratio = noise_hits / max(len(_NOISE_KEYWORDS), 1)
    noise_free = max(0.0, 1.0 - noise_ratio * 2)

    # 4. Completeness (15%): has content, multiple paragraphs
    paragraphs = [p for p in text.split('\n\n') if p.strip()]
    has_title = bool(re.search(r'^#\s+', text, re.MULTILINE))
    multi_para = len(paragraphs) > 3
    uniform = len(paragraphs) > 1 and (max(len(p) for p in paragraphs) / max(min(len(p) for p in paragraphs), 1)) < 10
    complete = (0.3 if has_title else 0.0) + (0.4 if multi_para else 0.0) + (0.3 if uniform else 0.0)

    # 5. HTML residue (10%): raw < tags
    html_tags = text.count('<')
    html_ratio = html_tags / max(total_chars, 1)
    html_clean = 1.0 if html_ratio < 0.01 else max(0.0, 1.0 - html_ratio * 10)

    # Weighted overall
    overall = density * 0.30 + structure * 0.25 + noise_free * 0.20 + complete * 0.15 + html_clean * 0.10

    # JS detection for short extractions
    is_js = total_chars < 200 and bool(html) and any(marker in html for marker in JS_MARKERS)

    return QualityReport(
        overall=max(0.0, min(1.0, overall)),
        density=max(0.0, min(1.0, density)),
        structure=max(0.0, min(1.0, structure)),
        noise_free=max(0.0, min(1.0, noise_free)),
        complete=max(0.0, min(1.0, complete)),
        html_clean=max(0.0, min(1.0, html_clean)),
        is_js_rendered=is_js,
    )


def _quality_score(text: str) -> float:
    """Backward-compatible wrapper — returns overall score as float."""
    return _assess_quality(text).overall
```

- [ ] **Step 4: 运行测试**

Run: `pytest tests/test_reader.py -v`
Expected: ALL PASS（旧 TestQualityScore 测试仍然通过因为 `_quality_score` wrapper）

- [ ] **Step 5: Commit**

```bash
git add src/searchlight/reader/extractor.py tests/test_reader.py
git commit -m "feat: add QualityReport with 5-dimension quality assessment"
```

---

## Task 3: 将提取链输出从纯文本改为 Markdown

**Files:**
- Modify: `src/searchlight/reader/extractor.py:43-116` (extract_content 函数)
- Modify: `tests/test_reader.py:28-67` (TestExtractor 类)

- [ ] **Step 1: 写 Markdown 提取的测试**

在 `tests/test_reader.py` 的 `TestExtractor` 类中添加新测试：

```python
class TestExtractorMarkdown:
    def test_trafilatura_produces_markdown(self):
        html = """
        <html><body><article>
        <h1>Title</h1>
        <h2>Section 1</h2>
        <p>Hello <strong>world</strong></p>
        <h2>Section 2</h2>
        <ul><li>item 1</li><li>item 2</li></ul>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert result.method == "trafilatura"
        # Should contain markdown bold, not HTML tags
        assert "**" in result.text or "#" in result.text

    def test_markdown_output_has_headings(self):
        html = """
        <html><body><article>
        <h1>Main Title</h1>
        <h2>First Section</h2>
        <p>Content paragraph with enough text for trafilatura extraction to work properly.</p>
        <h2>Second Section</h2>
        <p>More content in the second section of this test article document.</p>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        # Markdown output should preserve heading markers
        assert "##" in result.text or "**" in result.text

    def test_quality_report_attached(self):
        html = """
        <html><body><article>
        <h1>Title</h1>
        <p>Content with enough length to pass quality checks and score above zero.</p>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert hasattr(result, 'quality_report')
        assert result.quality_report.overall > 0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_reader.py::TestExtractorMarkdown -v`
Expected: FAIL — `quality_report` attribute not found, markdown markers missing

- [ ] **Step 3: 修改 extract_content 使用 Markdown 输出**

在 `src/searchlight/reader/extractor.py` 中：

1. 在 `ExtractedContent` dataclass 中添加 `quality_report` 字段：

```python
@dataclass
class ExtractedContent:
    title: str
    text: str
    method: str  # "trafilatura" | "readability" | "beautifulsoup" | "failed"
    success: bool = True
    quality_score: float = 0.0
    quality_report: "QualityReport | None" = None
```

2. 修改 `extract_content` 函数：

```python
def extract_content(html: str, url: str = "") -> ExtractedContent:
    """Extract main content from HTML as Markdown."""

    # Method 1: trafilatura (markdown mode)
    try:
        result = trafilatura.extract(html, url=url, include_links=True, favor_precision=True, output_format="markdown")
        if result and len(result.strip()) > 100:
            metadata = trafilatura.extract(html, url=url, output_format="json")
            title = ""
            if metadata:
                import json
                try:
                    meta = json.loads(metadata)
                    title = meta.get("title", "")
                except (json.JSONDecodeError, TypeError):
                    pass
            text = result.strip()
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=title or _fallback_title(html),
                text=text,
                method="trafilatura",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"trafilatura extraction failed: {e}")

    # Method 2: readability + markdownify
    try:
        doc = Document(html)
        title = doc.title()
        summary_html = doc.summary()
        from markdownify import markdownify as md_convert
        text = md_convert(summary_html, heading_style="ATX", strip=["img"]).strip()
        if text and len(text) > 50:
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=title,
                text=text,
                method="readability",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"readability extraction failed: {e}")

    # Method 3: BS4 cleanup + markdownify
    try:
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        cleaned_html = str(soup)
        from markdownify import markdownify as md_convert
        text = md_convert(cleaned_html, heading_style="ATX", strip=["img"]).strip()
        if text:
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=_fallback_title(html),
                text=text,
                method="beautifulsoup",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"BeautifulSoup fallback failed: {e}")

    return ExtractedContent(
        title="",
        text="",
        method="failed",
        success=False,
        quality_score=0.0,
        quality_report=_assess_quality("", html=html),
    )
```

- [ ] **Step 4: 运行全部 reader 测试**

Run: `pytest tests/test_reader.py -v`
Expected: ALL PASS

- [ ] **Step 5: 运行全部测试确认无破坏**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add src/searchlight/reader/extractor.py tests/test_reader.py
git commit -m "feat: switch content extraction from plain text to Markdown output"
```

---

## Task 4: 实现 section 感知截断

**Files:**
- Modify: `src/searchlight/processing/truncator.py`
- Modify: `tests/test_processing.py:50-60` (TestTruncator 类)

- [ ] **Step 1: 写 truncate_markdown 的测试**

在 `tests/test_processing.py` 的 `TestTruncator` 类中添加：

```python
class TestTruncatorMarkdown:
    def test_truncate_markdown_short_text_unchanged(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "# Title\n\nShort content"
        result, meta = truncate_markdown(text, max_length=1000)
        assert result == text
        assert meta["truncated"] is False

    def test_truncate_markdown_at_section_boundary(self):
        from searchlight.processing.truncator import truncate_markdown
        sections = []
        for i in range(1, 11):
            sections.append(f"## Section {i}\n\n" + "X" * 200)
        text = "\n\n".join(sections)
        result, meta = truncate_markdown(text, max_length=1000)
        assert meta["truncated"] is True
        assert meta["sections_total"] == 10
        assert meta["sections_retained"] < 10
        # Should not cut mid-section (ends with content OR truncation annotation)
        assert "## Section" in result
        assert meta["sections_retained"] >= 1

    def test_truncate_markdown_no_headings_fallback(self):
        from searchlight.processing.truncator import truncate_markdown
        # No ## headings — should fall back to paragraph truncation
        text = "\n\n".join("Paragraph " + str(i) + " " + "A" * 200 for i in range(10))
        result, meta = truncate_markdown(text, max_length=800)
        assert meta["truncated"] is True
        assert len(result) <= 900  # Some overhead for annotation

    def test_truncate_markdown_single_long_section(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "## Only Section\n\n" + "A" * 5000
        result, meta = truncate_markdown(text, max_length=1000)
        assert meta["truncated"] is True
        assert len(result) < 1500

    def test_truncate_markdown_preserves_code_blocks(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "## Code\n\n```\ndef hello():\n    print('hi')\n```\n\n## Next\n\n" + "B" * 2000
        result, meta = truncate_markdown(text, max_length=500)
        # Should not split inside code block
        assert "```" not in result or result.count("```") % 2 == 0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_processing.py::TestTruncatorMarkdown -v`
Expected: FAIL — `truncate_markdown` not found

- [ ] **Step 3: 实现 truncate_markdown**

在 `src/searchlight/processing/truncator.py` 文件末尾添加：

```python
import re


def truncate_markdown(text: str, max_length: int = 10000) -> tuple[str, dict]:
    """Truncate Markdown content at section boundaries.

    Returns (truncated_text, metadata_dict).
    Metadata includes: truncated, sections_total, sections_retained, chars_retained.
    """
    meta = {"truncated": False, "sections_total": 0, "sections_retained": 0, "chars_retained": len(text)}

    if len(text) <= max_length:
        return text, meta

    # Split into sections by ## headings
    # Pattern: split on lines starting with ## (but not ###)
    section_pattern = re.compile(r'^(?=## (?!#))', re.MULTILINE)
    parts = section_pattern.split(text)

    if len(parts) <= 1:
        # No ## headings — fall back to paragraph truncation
        return _truncate_by_paragraphs(text, max_length, meta)

    # Reconstruct sections: first part is before any ##, rest are sections
    preamble = parts[0].strip()
    sections = []
    for part in parts[1:]:
        stripped = part.strip()
        if stripped:
            sections.append(stripped)

    meta["sections_total"] = len(sections)

    # Accumulate sections until we approach max_length
    result_parts = []
    if preamble:
        result_parts.append(preamble)

    retained = 0
    current_len = len(preamble) + (2 if preamble else 0)

    for section in sections:
        added_len = len(section) + 2  # +2 for \n\n
        if current_len + added_len > max_length and result_parts:
            break
        result_parts.append(section)
        current_len += added_len
        retained += 1

    meta["sections_retained"] = retained
    meta["truncated"] = retained < len(sections)

    if not result_parts:
        # Even first section exceeds max_length — truncate within it
        return _truncate_by_paragraphs(text, max_length, meta)

    result = "\n\n".join(result_parts)
    total = len(text)
    retained_pct = int(len(result) / total * 100)
    omitted = total - len(result)
    omitted_sections = meta["sections_total"] - meta["sections_retained"]
    result += f"\n\n> [Truncated at section boundary: {omitted_sections} section(s) omitted ({omitted} chars). Use higher max_length to read more.]"
    meta["chars_retained"] = len(result)

    return result, meta


def _truncate_by_paragraphs(text: str, max_length: int, meta: dict) -> tuple[str, dict]:
    """Fallback truncation by paragraph boundaries."""
    paragraphs = text.split("\n\n")
    result_parts = []
    current_len = 0

    for para in paragraphs:
        if current_len + len(para) + 2 > max_length and result_parts:
            break
        result_parts.append(para)
        current_len += len(para) + 2

    result = "\n\n".join(result_parts)
    total = len(text)
    meta["truncated"] = len(result) < total
    meta["sections_total"] = len(paragraphs)
    meta["sections_retained"] = len(result_parts)
    meta["chars_retained"] = len(result)

    if meta["truncated"]:
        retained_pct = int(len(result) / total * 100)
        result += f"\n\n> [Truncated: {total} -> {len(result)} chars, {retained_pct}% retained]"

    return result, meta
```

- [ ] **Step 4: 运行截断测试**

Run: `pytest tests/test_processing.py::TestTruncatorMarkdown -v`
Expected: ALL PASS

- [ ] **Step 5: 运行全部测试确认无破坏**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add src/searchlight/processing/truncator.py tests/test_processing.py
git commit -m "feat: add section-aware Markdown truncation"
```

---

## Task 5: 更新 server.py 使用新质量报告和截断

**Files:**
- Modify: `src/searchlight/server.py:161-170` (_read_to_markdown 函数)
- Modify: `src/searchlight/server.py:333-381` (web_read 函数)

- [ ] **Step 1: 在 server.py 顶部添加 truncate_markdown 导入**

在 `from searchlight.processing.truncator import truncate_content` 行后添加：

```python
from searchlight.processing.truncator import truncate_content, truncate_markdown
```

- [ ] **Step 2: 更新 _read_to_markdown 使用 QualityReport**

替换 `_read_to_markdown` 函数（第 161-170 行）：

```python
def _read_to_markdown(data: dict, max_length: int = 10000, cache_status: str = "MISS") -> str:
    """Render cached read data to Markdown."""
    text = data["text"]
    # Use section-aware truncation for markdown content
    if "#" in text or "**" in text or "- " in text:
        truncated_text, _ = truncate_markdown(text, max_length)
    else:
        truncated_text = truncate_content(text, max_length)

    # Quality display
    quality_report = data.get("quality_report")
    if quality_report and isinstance(quality_report, dict):
        from searchlight.reader.extractor import QualityReport
        qr = QualityReport(**quality_report)
        quality_label = str(qr)
    else:
        quality = data.get("quality_score", 0)
        quality_label = f"{quality:.0%}" if quality > 0 else "N/A"

    return (
        f"## {data['title']}\n\n"
        f"> URL: {data['url']} | Method: {data['method']} | Quality: {quality_label} | cache:{cache_status}\n\n"
        f"{truncated_text}"
    )
```

- [ ] **Step 3: 更新 web_read 缓存数据包含 quality_report**

在 `web_read` 函数中，修改 cache_data 构建（第 372-378 行）：

```python
    # Cache as structured data
    cache_data = {
        "title": extracted.title,
        "text": extracted.text,
        "method": extracted.method,
        "quality_score": extracted.quality_score,
        "url": page.url,
    }
    if extracted.quality_report:
        cache_data["quality_report"] = {
            "overall": extracted.quality_report.overall,
            "density": extracted.quality_report.density,
            "structure": extracted.quality_report.structure,
            "noise_free": extracted.quality_report.noise_free,
            "complete": extracted.quality_report.complete,
            "html_clean": extracted.quality_report.html_clean,
            "is_js_rendered": extracted.quality_report.is_js_rendered,
        }
```

- [ ] **Step 4: 更新 JS 页面错误消息**

在 `web_read` 中，修改提取失败的返回（第 368-369 行）：

```python
    if not extracted.success or not extracted.text:
        if extracted.quality_report and extracted.quality_report.is_js_rendered:
            return f"## Error\n\nCould not extract content from {url}. This is a JavaScript-rendered page that requires browser rendering."
        return f"## Error\n\nCould not extract content from {url}. The page may require JavaScript rendering."
```

- [ ] **Step 5: 更新 web_search_and_read 中的 _read_one 截断**

在 `web_search_and_read` 的 `_read_one` 函数中，将 `truncate_content` 替换为 `truncate_markdown`：

找到（约第 455 行）：
```python
                content = truncate_content(extracted.text, max_length)
```
替换为：
```python
                content, _ = truncate_markdown(extracted.text, max_length)
```

- [ ] **Step 6: 运行全部测试**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add src/searchlight/server.py
git commit -m "feat: integrate QualityReport and section-aware truncation in web_read"
```

---

## Task 6: 添加预览模式

**Files:**
- Modify: `src/searchlight/reader/extractor.py` — 新增 `extract_preview()`
- Modify: `src/searchlight/server.py:333-381` — `web_read()` 增加 `mode` 参数
- Modify: `tests/test_reader.py` — 新增 preview 测试

- [ ] **Step 1: 写 extract_preview 测试**

在 `tests/test_reader.py` 末尾添加：

```python
class TestExtractPreview:
    def test_preview_extracts_headings_and_first_paragraphs(self):
        from searchlight.reader.extractor import extract_preview
        markdown = "# Page Title\n\n## Introduction\n\nFirst para of intro.\n\nSecond para of intro.\n\n## Architecture\n\nFirst para of architecture.\n\n## Conclusion\n\n" + "X" * 500
        preview = extract_preview(markdown, max_chars=800)
        assert "# Page Title" in preview
        assert "## Introduction" in preview
        assert "First para of intro" in preview
        assert "Second para of intro" not in preview  # Only first paragraph per section
        assert "## Architecture" in preview

    def test_preview_no_headings(self):
        from searchlight.reader.extractor import extract_preview
        text = "Just plain text without any headings at all. " * 50
        preview = extract_preview(text, max_chars=500)
        assert len(preview) <= 600

    def test_preview_respects_max_chars(self):
        from searchlight.reader.extractor import extract_preview
        sections = [f"## Section {i}\n\n" + "A" * 200 for i in range(20)]
        text = "# Title\n\n" + "\n\n".join(sections)
        preview = extract_preview(text, max_chars=500)
        assert len(preview) <= 700  # Allow some overhead
```

- [ ] **Step 2: 运行测试确认失败**

Run: `pytest tests/test_reader.py::TestExtractPreview -v`
Expected: FAIL — `extract_preview` not found

- [ ] **Step 3: 实现 extract_preview**

在 `src/searchlight/reader/extractor.py` 文件末尾添加：

```python
def extract_preview(markdown: str, max_chars: int = 800) -> str:
    """Extract a preview from Markdown: title + headings + first paragraph per section."""
    if not markdown:
        return ""

    lines = markdown.split("\n")
    parts = []
    current_section_title = None
    first_para_added = False
    current_len = 0

    for line in lines:
        # Detect section headings (## only, not ###)
        if line.startswith("## ") and not line.startswith("### "):
            first_para_added = False
            if current_len + len(line) + 1 <= max_chars:
                parts.append(line)
                current_len += len(line) + 1
            else:
                break
        elif line.startswith("# ") and not parts:
            # Page title (H1)
            parts.append(line)
            current_len += len(line) + 1
        elif line.strip() and not first_para_added and not line.startswith("#"):
            # First non-empty, non-heading line = first paragraph of section
            if current_len + len(line) + 1 <= max_chars:
                parts.append(line)
                current_len += len(line) + 1
                first_para_added = True
            else:
                break
        # Skip subsequent paragraphs in same section

    return "\n".join(parts)
```

- [ ] **Step 4: 运行 preview 测试**

Run: `pytest tests/test_reader.py::TestExtractPreview -v`
Expected: ALL PASS

- [ ] **Step 5: 修改 web_read 函数添加 mode 参数**

在 `src/searchlight/server.py` 中，替换 `web_read` 函数签名和 docstring：

```python
@mcp.tool()
async def web_read(url: str, max_length: int = 10000, mode: str = "full") -> str:
    """Read and extract main content from a web page.

    Use for: getting detailed content from a specific URL.
    Returns: Clean Markdown extracted from the page (not raw HTML).

    Extraction uses trafilatura -> readability -> BeautifulSoup fallback chain.
    For token efficiency, prefer mode="preview" first to check page relevance,
    then mode="full" to read specific pages in detail.

    Args:
        url: URL to read.
        max_length: Maximum characters to return (default 10000).
        mode: "preview" (title + headings + first paragraphs) or "full" (complete content).
    """
```

在提取成功后、缓存前，添加预览逻辑：

```python
    if mode == "preview":
        from searchlight.reader.extractor import extract_preview
        preview_text = extract_preview(extracted.text, max_chars=min(max_length, 1500))
        qr = extracted.quality_report
        quality_label = str(qr) if qr else f"{extracted.quality_score:.0%}"
        # Count sections
        import re
        sections = re.findall(r'^## ', extracted.text, re.MULTILINE)
        return (
            f"## {extracted.title}\n\n"
            f"> URL: {page.url} | Method: {extracted.method} | Sections: {len(sections)} | Quality: {quality_label}\n\n"
            f"{preview_text}"
        )
```

此段代码插入在 `if not extracted.success` 检查之后、`# Cache as structured data` 之前。

- [ ] **Step 6: 运行全部测试**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add src/searchlight/reader/extractor.py src/searchlight/server.py tests/test_reader.py
git commit -m "feat: add web_read preview mode for token-efficient page relevance checking"
```

---

## Task 7: MCP 端到端验证

不需要代码改动，通过 MCP 工具手动验证。

- [ ] **Step 1: 重启 Claude Code 加载新代码**

- [ ] **Step 2: 测试 preview 模式**

```
web_read(url="https://docs.python.org/3/library/asyncio.html", mode="preview")
```
Expected: 返回标题 + 目录 + 首段，约 500-1000 字符

- [ ] **Step 3: 测试 full 模式 Markdown 结构**

```
web_read(url="https://steipete.me/posts/2025/mcp-best-practices", mode="full", max_length=5000)
```
Expected: 返回包含 `##` 标题的 Markdown，质量评分含子项

- [ ] **Step 4: 测试 section 截断**

```
web_read(url="https://steipete.me/posts/2025/mcp-best-practices", max_length=3000)
```
Expected: 截断在 `##` 边界，含 "section(s) omitted" 注释

- [ ] **Step 5: 测试质量评分对比**

对比同一 URL 的新旧评分，确认新评分包含 density/structure/clean/complete 子项

- [ ] **Step 6: 测试 web_search_and_read**

```
web_search_and_read(query="FastAPI dependency injection")
```
Expected: 搜索结果页面内容为 Markdown 格式

- [ ] **Step 7: 最终 commit**

如有任何微调，统一 commit：
```bash
git add -A
git commit -m "chore: post-validation fixes for web_read quality pipeline"
```
