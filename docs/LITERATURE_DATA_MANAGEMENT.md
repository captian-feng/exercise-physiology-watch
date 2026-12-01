# 文献四字段主数据管理规范

本项目的正式文献主数据源是仓库根目录的 `catalog.sqlite.gz`，不是 `dist/index.html`，也不是临时 Markdown 或批次 JSON。

## 唯一对应关系

每篇论文使用 PMID 或 DOI 作为稳定身份键。数据库 `articles.data` 中统一保存：

- `title_en`：官方英文标题；
- `title_zh`：中文标题；
- `abstract_en`：来源核验过的英文摘要；
- `abstract_zh`：人工或模型翻译后的中文摘要；
- `pmid`、`doi`：身份键；
- `official_url`、`backup_url`：来源链接。

翻译和修订只能按 PMID/DOI 回填，不能按标题文本匹配，也不能用中文标题替代摘要。

## 空值与错误值规则

- 没有英文摘要时，`abstract_en` 必须为空；
- 没有中文翻译时，`abstract_zh` 必须为空；
- 如果 `abstract_zh` 与中文标题、英文标题或标题翻译完全相同，则视为错误占位值，必须清空；
- 错误占位值不能在网页上显示为摘要；
- 网页只显示中文摘要，英文摘要保存在数据库中供后续翻译和审校。

## 维护文件

- 数据库：`catalog.sqlite.gz`
- 静态网页：`dist/index.html`
- 网页生成器：`static_site.py`
- 前端显示：`site-src/app.js`
- 待翻译清单：`待补中文摘要清单-线上复核-2026-12-01.md`
- 字段导出脚本：`scripts/export_literature_translation_master.py`

导出脚本按 PMID/DOI 生成一行一篇论文的 JSONL 文件，字段顺序固定为英文标题、中文标题、英文摘要、中文摘要，供批量翻译和回填使用。

## 发布保护

任何更新必须先读取完整数据库，再按 PMID/DOI 去重和合并。禁止用小批次数据库直接替换完整数据库。发布前必须检查：

1. 论文总数没有异常下降；
2. PMID/DOI 无重复；
3. 中文摘要不等于标题；
4. 英文标题、中文标题、英文摘要、中文摘要仍然一一对应；
5. 页面标题顺序为英文在上、中文在下。
