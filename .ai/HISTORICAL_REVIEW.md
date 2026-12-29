# 外部候选历史核对 · 2026-12-29

按 [main 131f1d4](https://github.com/captian-feng/exercise-physiology-watch/commit/131f1d445f85a21b449d157455014b08a1da9462) 对应的 76,497 条主库记录及 118 条待翻译记录核验。见[只读核验记录](https://github.com/captian-feng/exercise-physiology-watch/actions/runs/52476820091)。本页为首次接管快照，之后使用[最新检查](https://github.com/captian-feng/exercise-physiology-watch/actions/workflows/candidate-audit.yml)。这份清单不批准入库。

## 去重与分流

#102 是旧版协作说明。#103 已合并。#103–#110 的 173 条记录涉及 113 篇，含 59 次重复和 1 次实质更新。再比对 main 历史贡献，共 206 篇。以下三列有包含关系，不能横向相加。

| 分类 | #110 | #103–#110 | 含主分支历史贡献 |
| --- | ---: | ---: | ---: |
| 历史待审 | 12 | 14 | 14 |
| 需人工复核 | 2 | 5 | 6 |
| 资料不全 | 0 | 1 | 2 |
| 官方待翻译队列 | 10 | 10 | 10 |
| 主库缺项建议 | 3 | 46 | 136 |
| 主库已覆盖 | 0 | 37 | 38 |
| 合计 | 27 | 113 | 206 |

主库缺项仅表示题录 JSON 中未见相应字段，其他展示缓存可能已有内容。先核对原文和页面，不能批量回填。候选已在官方队列时只跟踪，仍需保留原有的纳入范围疑点。原文及版本见[历史台账](candidate-ledger.json)的来源索引。

## 仍需判断的条目

同一论文只列一次。定位列为历史候选的最后变化位置，冒号后为 JSON 数组序号，从 1 开始。已在主库或官方队列中的条目不重复列为新增。另列 #110 的 3 条修复建议用于单独复核。

| 处置 | PMID 或 DOI | 最新变化位置 | 仅建议核对的缺项 |
| --- | --- | --- | --- |
| 历史待审 | [43243454](https://pubmed.ncbi.nlm.nih.gov/43243454/) | `PR110:25` | — |
| 历史待审 | [43219811](https://pubmed.ncbi.nlm.nih.gov/43219811/) | `PR106:19` | — |
| 历史待审 | [43220106](https://pubmed.ncbi.nlm.nih.gov/43220106/) | `PR107:14` | — |
| 历史待审 | [43229452](https://pubmed.ncbi.nlm.nih.gov/43229452/) | `PR108:20` | — |
| 历史待审 | [43230503](https://pubmed.ncbi.nlm.nih.gov/43230503/) | `PR108:17` | — |
| 历史待审 | [43241766](https://pubmed.ncbi.nlm.nih.gov/43241766/) | `PR109:20` | — |
| 历史待审 | [43243269](https://pubmed.ncbi.nlm.nih.gov/43243269/) | `PR110:26` | — |
| 历史待审 | [43226010](https://pubmed.ncbi.nlm.nih.gov/43226010/) | `PR108:22` | — |
| 历史待审 | [43097609](https://pubmed.ncbi.nlm.nih.gov/43097609/) | `PR105:4` | — |
| 历史待审 | [43217938](https://pubmed.ncbi.nlm.nih.gov/43217938/) | `PR106:10` | — |
| 历史待审 | [43216098](https://pubmed.ncbi.nlm.nih.gov/43216098/) | `PR106:8` | — |
| 历史待审 | [43230500](https://pubmed.ncbi.nlm.nih.gov/43230500/) | `PR108:18` | — |
| 历史待审 | [43215973](https://pubmed.ncbi.nlm.nih.gov/43215973/) | `PR106:9` | — |
| 历史待审 | [43096674](https://pubmed.ncbi.nlm.nih.gov/43096674/) | `PR105:2` | — |
| 需人工复核 | [10.1186/s40798-026-01157-z](https://doi.org/10.1186/s40798-026-01157-z) | `contributions/codex-2026-11-28-total.json:50` | — |
| 需人工复核 | [43097318](https://pubmed.ncbi.nlm.nih.gov/43097318/) | `contributions/codex-2026-11-28-total.json:4` | — |
| 需人工复核 | [43097295](https://pubmed.ncbi.nlm.nih.gov/43097295/) | `contributions/codex-2026-11-28-total.json:5` | — |
| 需人工复核 | [43243136](https://pubmed.ncbi.nlm.nih.gov/43243136/) | `PR110:27` | — |
| 需人工复核 | [43097445](https://pubmed.ncbi.nlm.nih.gov/43097445/) | `PR105:6` | — |
| 需人工复核 | [43221980](https://pubmed.ncbi.nlm.nih.gov/43221980/) | `PR107:19` | — |
| 资料不全 | [43094220](https://pubmed.ncbi.nlm.nih.gov/43094220/) | `PR103:2` | — |
| 资料不全 | [43067368](https://pubmed.ncbi.nlm.nih.gov/43067368/) | `contributions/codex-2026-11-28.json:6` | — |
| 主库缺项建议 | [43243342](https://pubmed.ncbi.nlm.nih.gov/43243342/) | `PR110:22` | title_zh |
| 主库缺项建议 | [43222334](https://pubmed.ncbi.nlm.nih.gov/43222334/) | `PR107:18` | abstract_en,abstract_zh,title_zh |
| 主库缺项建议 | [43217336](https://pubmed.ncbi.nlm.nih.gov/43217336/) | `PR106:12` | abstract_en,abstract_zh,title_zh |
