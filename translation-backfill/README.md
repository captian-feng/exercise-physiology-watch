# 统一翻译数据源（唯一正式位置）

网页最终只从根目录 `catalog.sqlite` 生成。论文按 DOI，其次 PMID 匹配；不使用批次编号或本地行号作为最终身份。

## 正式字段

每篇论文在 `articles.data` 中维护：`title`（英文标题）、`title_zh`（中文标题）、`abstract_en`（英文原摘要）、`abstract_zh`（中文摘要）、`doi`/`pmid`（唯一匹配键）、`translation_source`、`abstract_source`。

## 唯一回填入口

新的翻译回填文件必须放在 `translation-backfills/*.jsonl`。每行至少包含 `doi` 或 `pmid`，以及 `title_zh` 或 `abstract_zh`。工作流按 DOI/PMID 合并，默认只补空字段，不覆盖已有人工翻译。

## 旧文件

根目录、`tmp/`、历史 worktree 和带日期的清单只作为审计证据或备份，不是网页数据源。网页构建不会读取这些位置。

## 审计规则

中文摘要少于 80 个字符，或与中文标题完全相同，视为疑似标题式伪摘要；该字段会被清除，英文摘要保留并进入待翻译队列。没有英文摘要的记录进入多来源检索队列。
