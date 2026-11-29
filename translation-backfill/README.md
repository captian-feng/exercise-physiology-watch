# 摘要翻译回填说明

当前队列包含 36 篇已经找到英文摘要、但网页尚无中文摘要的论文。

推荐交给在线大模型处理：

- Markdown：直接填写最后一列“中文摘要”；
- JSON：只修改每个对象的 `abstract_zh`；
- 必须保持 `queue_id`、`record_id`、PMID、DOI、`title_en`、`abstract_en` 完全不变；
- 每篇只填写对应论文的简体中文摘要；
- 不要改变对象顺序、删除记录或合并论文；
- 翻译完成后将 Markdown 或 JSON 文件放回 `translation-backfill/`，工作流会按 DOI/PMID 去重并更新网页。

文件：

- [abstract-translation-queue.md](./abstract-translation-queue.md)
- [abstract-translation-queue.json](./abstract-translation-queue.json)

当前还有 69,271 条记录连英文摘要都没有。这些记录需要先从 PubMed、Europe PMC 或 Crossref 检索英文摘要，不能直接进入中文翻译任务。
