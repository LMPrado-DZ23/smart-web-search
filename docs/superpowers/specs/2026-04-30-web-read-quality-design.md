# web_read 质量提升设计 SPEC

## Context

Searchlight v4.0 的 `web_read` 存在四个核心问题：
1. **结构丢失**：trafilatura 输出纯文本，标题层级、代码块、列表全部丢失，LLM 只看到平面文本
2. **评分失真**：quality_score 只看长度和换行符（0.5 + 0.1*len + 0.1*\n\n - 0.2*html），60% 分数无参考价值
3. **截断粗暴**：按 10000 字符硬切，可能切在段落中间，丢失关键信息
4. **缺少预判**：直接读取整页内容，LLM 无法先低成本判断页面相关性

在 LLM 会话中，token 是稀缺资源。一个 50KB 的网页，如果以结构化 Markdown 输出可能只需 3KB 就能传达同等信息密度。本设计通过四层管道解决上述问题。

## 实测验证

| 页面类型 | trafilatura txt | trafilatura md | H2 数 | H3 数 | Bold | List |
|----------|-----------------|----------------|-------|-------|------|------|
| 博客文章 (steipete.me) | 9679 chars | 9958 chars (+3%) | 8 | 25 | 54 | 24 |
| 文档页面 (docs.python.org) | 2919 chars | 2980 chars (+2%) | 0 | 0 | 4 | 0 |

**结论**：
- trafilatura markdown 模式对博客/文章类页面效果极好，保留完整标题层级
- 对文档类页面（如 Python 官方文档），标题可能不被保留，需要 fallback 策略
- Markdown 输出比纯文本仅多 2-3%，但信息密度显著提升

## 设计：四层管道

```
HTML 输入
  |
[1] Markdown 提取层 — trafilatura(markdown) → readability+markdownify → BS4+markdownify
  |
[2] 质量评估层 — 内容密度评分 / 噪声检测 / JS 页面检测
  |
[3] Section 截断层 — 按 Markdown ## 标题分节（无标题时按段落截断）
  |
[0] 预览模式 — 从 [3] 的输出中提取标题+目录+每节首段（不额外计算）
  |
Markdown 输出（含结构）
```

> **注意**：预览层标记为 [0] 但在执行顺序上排在最后。它复用 [1]-[3] 的完整输出，
> 只截取前 500-1000 字符。预览不节省计算，只节省**输出 token**。

---

### Layer 1: Markdown 提取

**目标**：保留结构化信息（标题层级、代码块、列表），提升 LLM 理解效率。

**改进**：

| 提取方法 | 当前输出 | 改进后输出 |
|----------|----------|------------|
| trafilatura | 纯文本 | `output_format="markdown"` 保留标题/列表/加粗 |
| readability + markdownify | 纯文本 | readability + `markdownify` HTML→Markdown |
| BS4 fallback | 纯文本 | BS4 清洗 + `markdownify` HTML→Markdown |

**新增依赖**：`markdownify>=0.14`（轻量 HTML→Markdown 转换库，~50KB）

**trafilatura 调用变更**：
```python
# 当前（纯文本）
result = trafilatura.extract(html, url=url, include_links=True, favor_precision=True)

# 改进后（Markdown）
result = trafilatura.extract(html, url=url, include_links=True, favor_precision=True, output_format="markdown")
```

**markdownify fallback 示例**：
```python
from markdownify import markdownify as md
# readability 输出 HTML summary → markdownify 转 Markdown
md_text = md(summary_html, heading_style="ATX", strip=["img"])
```

**涉及文件**：
- `src/searchlight/reader/extractor.py` — 三层提取全部改为 Markdown 输出
- `pyproject.toml` — 添加 `markdownify>=0.14` 依赖

---

### Layer 2: 质量评估重设计

**目标**：质量分数真实反映内容可用性。

**新算法**（5 个维度，加权评分）：

| 维度 | 权重 | 检测方法 | 分值 |
|------|------|----------|------|
| 内容密度 | 30% | 非空白非重复字符 / 总字符 | 0-1 |
| 结构丰富度 | 25% | H2+H3 数量 / 500字符 + 列表项数 / 100字符（上限1.0） | 0-1 |
| 噪声比 | 20% | 检测 cookie/gdpr/subscribe/navigation 等噪声关键词占比，反转 | 0-1 |
| 完整性 | 15% | 有 title(0.5) + 段落>3(0.3) + 段落长度均匀(0.2) | 0-1 |
| HTML 残留 | 10% | `<` 标签计数 / 总字符（<1% = 1.0, >5% = 0.0） | 0-1 |

**输出格式**：
```
Quality: 78% (density: 85%, structure: 72%, clean: 90%, complete: 65%)
```

**JS 页面检测**：
当提取结果 < 200 字符时，检测原始 HTML 中的 JS 框架特征：
```python
JS_MARKERS = ["__NEXT_DATA__", "ng-app", "data-reactroot", "__NUXT__", "data-svelte"]
```
检测到时返回：
```
Quality: N/A (JavaScript-rendered page. Content requires browser rendering.)
```

**涉及文件**：
- `src/searchlight/reader/extractor.py` — `_quality_score()` → `_assess_quality()` 返回 `QualityReport` dataclass

---

### Layer 3: Section 感知截断

**目标**：按 Markdown 章节截断，而非按字符数硬切。

**算法**：
1. 按 `\n## ` 标题将 Markdown 分节（`###` 不作为分界点，仅 `##`）
2. 按顺序累加节长度，直到接近 `max_length`
3. 在最后一个完整节边界截断
4. **无标题页面 fallback**：按双换行 `\n\n` 分段截断
5. **代码块保护**：使用正则检测 ` ``` ` 块，避免在代码块中间截断
6. 附加元数据：总节数、保留节数、保留率

**涉及文件**：
- `src/searchlight/processing/truncator.py` — 新增 `truncate_markdown()` 函数

---

### Layer 0: 预览模式

**目标**：让 LLM 以极低成本（~500 token）判断页面是否值得深读。

**实现**：
- `web_read(url, mode="preview")` 新增 `mode` 参数
  - `full`（**默认**，向后兼容）: 完整内容
  - `preview`: 从完整提取结果中截取标题 + 目录 + 每节首段（~500-1000 字符）

**预览算法**：
1. 执行完整的 Markdown 提取（Layer 1-3）
2. 提取 H1 标题作为页面标题
3. 提取所有 H2 标题作为目录
4. 每个节取第一段（第一个 `\n\n` 之前的内容）
5. 拼接输出，控制在 500-1000 字符

**预览输出格式**：
```
## Page Title
> URL: ... | Method: trafilatura | Sections: 5 | Quality: 78%

### Section 1: Introduction
First paragraph of content...

### Section 2: Architecture
First paragraph of content...
```

**tool description 引导**：
```
For token efficiency, prefer mode="preview" first to check page relevance,
then mode="full" to read specific pages in detail.
```

**涉及文件**：
- `src/searchlight/server.py` — `web_read()` 增加 `mode` 参数
- `src/searchlight/reader/extractor.py` — 新增 `extract_preview()` 函数

---

## 缓存兼容性

旧缓存存储纯文本，新版本输出 Markdown。处理策略：
- **不破坏旧缓存**：读取旧缓存时，检测内容是否以 `# ` 或 `**` 开头，如果不含 Markdown 特征则标记为 `format:txt`
- **渐进替换**：新缓存写入时自动为 Markdown 格式，旧条目过期后自然替换
- **无需手动清缓存**

## 影响范围

### 修改文件
| 文件 | 改动 |
|------|------|
| `src/searchlight/reader/extractor.py` | Markdown 提取 + 新质量评分 + preview + JS 检测 |
| `src/searchlight/processing/truncator.py` | section 感知截断 + `truncate_markdown()` |
| `src/searchlight/server.py` | web_read mode 参数 + 新输出格式 + docstring |
| `pyproject.toml` | 添加 `markdownify>=0.14` 依赖 |
| `tests/test_reader.py` | 更新质量评分测试 + 新增 preview/markdown 测试 |
| `tests/test_processing.py` | 新增 `truncate_markdown()` 测试 |

### 向后兼容
- `web_read(url)` 默认 `mode="full"`，现有调用无需修改
- `web_search_and_read` 内部自动使用 `full` 模式，受益于 Markdown 提取和 section 截断
- 质量评分格式变化不影响功能

---

## 验证计划

### 单元测试
1. `_assess_quality()` 新评分函数 — 各维度独立测试
2. `extract_preview()` — 验证只返回标题+目录+首段
3. `truncate_markdown()` — 有标题/无标题/代码块/超长单节 等边界
4. JS 页面检测 — 各种框架 marker
5. trafilatura markdown 输出 — 验证结构保留

### MCP 端到端测试
1. `web_read(url, mode="preview")` — 验证预览输出格式
2. `web_read(url, mode="full")` — 验证 Markdown 结构保留
3. `web_read(url, max_length=3000)` — 验证 section 截断
4. 质量评分对比：同一 URL 新旧评分
5. JS 重页面 → 验证检测提示
6. `web_search_and_read()` — 验证组合效果
