# 工具系统扩展 Spec

## 概览

| 工具 | 分类 | 关键能力 | 链接输入 | 链接输出 | 测试数 |
|------|------|---------|---------|---------|--------|
| `url_fetcher` | data | URL 内容获取与 HTML 解析 | web_search URL | summarizer, text_analyzer, json_extractor | 11 |
| `summarizer` | analysis | 提取式文本摘要 | 任意长文本 | translator, 最终输出 | 11 |
| `json_extractor` | data | 非结构化文本→结构化 JSON | url_fetcher, web_search | comparison_engine, calculator | 12 |
| `comparison_engine` | analysis | 多维度加权对比排名 | json_extractor, stocks | reasoning_validator, summarizer | 10 |
| `text_analyzer` | analysis | 实体/情感/关键词/主题分析 | url_fetcher | json_extractor, comparison_engine | 12 |
| `consensus_checker` | analysis | 多方共识交叉验证 | 多个 url_fetcher 结果 | reasoning_validator | 10 |
| `reasoning_validator` | analysis | 逻辑谬误检测与推理校验 | 所有分析结论 | 最终输出 | 10 |
| `unit_converter` | compute | 多类别单位转换 | weather, stocks, calculator | comparison_engine | 11 |
| `date_calculator` | compute | 日期运算与工作日计算 | 用户输入 | weather, 规划 | 10 |
| `translator` | data | 多语言词库翻译 | url_fetcher, summarizer | 最终输出 | 8 |

**总计：105 个测试用例，全部通过**

---

## 工具 API 契约

### 1. url_fetcher

**Handler**: `fetch_url(url, max_chars=5000, extract_mode="article")`
**Returns**: `{status, content, title, url, chars_returned, fetch_time_ms}`

**成功响应**:
```json
{
  "status": "success",
  "content": "extracted clean text...",
  "title": "Page Title",
  "url": "https://example.com",
  "chars_returned": 1234,
  "fetch_time_ms": 234.5
}
```

**错误响应**:
```json
{"status": "error", "content": "", "title": "", "url": "...", "error": "Request timed out"}
```

**边界条件**:
- URL 必须以 `http://` 或 `https://` 开头
- 超时 15 秒，最多重试 2 次
- 最大字符数 1000-20000，超出时在句子边界截断
- 自动去除 `<script>`, `<style>`, `<nav>`, `<footer>` 等标签

---

### 2. summarizer

**Handler**: `summarize_text(text, max_points=5, style="bullet", focus="general")`
**Returns**: `{status, summary, points, num_extracted_points, style, focus, original_length, summary_length, compression_ratio}`

**成功响应**:
```json
{
  "status": "success",
  "summary": "- Key point 1\n- Key point 2",
  "points": ["Key point 1", "Key point 2"],
  "num_extracted_points": 2,
  "style": "bullet",
  "focus": "general",
  "original_length": 500,
  "summary_length": 120,
  "compression_ratio": 0.24
}
```

**边界条件**:
- 空文本返回 error
- max_points 范围 1-10
- style 可选: bullet, paragraph, executive
- 使用词频评分提取式算法

---

### 3. json_extractor

**Handler**: `extract_json(text, schema_description, output_template=None)`
**Returns**: `{status, data, confidence}`

**提取类型**:
- 邮箱: `[\w.%+-]+@[\w.-]+\.\w{2,}`
- URL: `https?://[^\s<>"{}]+`
- 日期: `\d{4}-\d{2}-\d{2}`
- 价格: `\$\d[\d,]*\.?\d*`
- 电话: 北美格式
- 数值: 含 billion/million/%
- 键值对: `Key: Value` 格式

**边界条件**:
- 空文本返回 error
- 有 output_template 时按模板填充
- confidence 范围 0.0-1.0

---

### 4. comparison_engine

**Handler**: `compare_items(items, dimensions, weights=None)`
**Returns**: `{status, rankings, dimension_scores, insights, item_count, dimension_count}`

**归一化逻辑**:
- 对于 cost, price, errors, latency 等维度：低值更好
- 对于其他维度：高值更好
- 缺失维度值视为 0

**边界条件**:
- 空 items 返回 error
- 权重自动归一化
- 单 item 直接返回排名第一

---

### 5. text_analyzer

**Handler**: `analyze_text(text, analysis_types=["entities", "sentiment", "key_phrases"])`
**Returns**: `{status, entities, sentiment, key_phrases, language, reading_level, topics, word_count}`

**分析类型**:
- entities: PERSON, ORG, LOC, DATE, MONEY, PERCENT
- sentiment: positive/negative/neutral + 评分
- key_phrases: 高频词 + 双词短语
- language: zh/en/ja/ko 检测
- reading_level: basic/intermediate/advanced
- topics: technology/finance/healthcare/science/politics

---

### 6. consensus_checker

**Handler**: `check_consensus(claim, sources)`
**Returns**: `{status, claim, consensus_level, supporting_count, opposing_count, supporting, opposing, agreed_claim, caveats}`

**共识级别**:
- strong: >= 80% 支持
- moderate: >= 60% 支持
- weak: >= 30% 支持
- none: < 30% 支持

**匹配算法**: Jaccard 相似度(60%) + 数值匹配(40%)

---

### 7. reasoning_validator

**Handler**: `validate_reasoning(conclusion, premises, context="")`
**Returns**: `{status, valid, confidence, fallacies, warnings, premise_count, support_overlap, context}`

**检测的谬误类型**:
- anecdotal: 个人轶事
- slippery_slope: 滑坡谬误
- false_dichotomy: 假二分法
- ad_hominem: 人身攻击
- overgeneralization: 过度概括
- weak_evidence: 弱证据
- insufficient_premises: 前提不足

---

### 8. unit_converter

**Handler**: `convert_unit(value, from_unit, to_unit)`
**Returns**: `{status, result, from, to, formula}`

**支持类别**: length, weight, volume, data, speed, area, temperature

---

### 9. date_calculator

**Handler**: `calculate_date(operation, date, value=0, end_date="", ...)`
**Returns**: 根据操作类型返回不同结果

**操作**: add, subtract, duration, day_of_week

---

### 10. translator

**Handler**: `translate_text(text, target_language="zh", source_language="")`
**Returns**: `{status, translated_text, source_language, target_language, original_length, translated_length, method}`

**支持语言**: zh, en, ja, ko, fr
**方法**: 内置词库简单翻译

---

## 链式调用场景验证

### 场景 A: 投资分析（置信度 85/100）
```
stocks → web_search → url_fetcher → json_extractor → comparison_engine → consensus_checker → reasoning_validator → summarizer → translator
```

### 场景 B: 旅行规划（置信度 80/100）
```
date_calculator → weather → unit_converter → web_search → url_fetcher → text_analyzer → json_extractor → calculator → comparison_engine → summarizer → translator
```

### 场景 C: 事实核查（置信度 75/100）
```
web_search(×3) → url_fetcher(×3) → text_analyzer(×2) → json_extractor(×2) → consensus_checker → reasoning_validator → summarizer
```

### 场景 D: 竞品分析（置信度 82/100）
```
stocks(×2) → web_search(×5) → url_fetcher(×3) → json_extractor → comparison_engine → reasoning_validator → summarizer → translator
```

### 场景 E: 学术辅助（置信度 78/100）
```
web_search(×3) → url_fetcher(×3) → text_analyzer(×3) → json_extractor → comparison_engine → consensus_checker → reasoning_validator → summarizer → translator
```

---

## 工具注册

所有工具在 `src/agent/runtime.py` 的 `_register_default_tools()` 中注册，默认全部启用，可通过配置开关控制：

```python
# 配置示例
tools:
  url_fetcher:
    enabled: true
  summarizer:
    enabled: true
  # ... 其他工具类似
```

---

## 测试

```bash
python -m pytest tests/unit/test_url_fetcher.py \
                    tests/unit/test_summarizer.py \
                    tests/unit/test_json_extractor.py \
                    tests/unit/test_comparison_engine.py \
                    tests/unit/test_text_analyzer.py \
                    tests/unit/test_consensus_checker.py \
                    tests/unit/test_reasoning_validator.py \
                    tests/unit/test_unit_converter.py \
                    tests/unit/test_date_calculator.py \
                    tests/unit/test_translator.py \
                    -v
```