# 摘要批量回填状态（2026-11-29）

## 首批运行

工作流：[分批检索并翻译缺失摘要 #46253179386](https://github.com/captian-feng/exercise-physiology-watch/actions/runs/46253179386)

- 选取缺少中文摘要的记录：100 条
- 从 PubMed/Crossref 成功取得英文摘要：36 条
- PubMed 限流失败：3 条（PMID 41421649、42155766、42492742），后续自动重试
- 自动翻译：0 条
- 页面部署：成功

## 翻译阻塞原因

运行脚本检测到 DEEPSEEK_API_KEY 未提供，因此没有伪造或写入中文摘要。英文摘要已经保存在 SQLite 归档中，下一轮会跳过重复检索，直接等待翻译。

## 手工回填

4 条已从现有 PubMed/Crossref 英文摘要完成中文翻译并写入回填流程：

- DOI 10.1016/j.jshs.2025.101103
- DOI 10.1016/j.jshs.2025.101104
- DOI 10.1016/j.jshs.2025.101108
- DOI 10.1016/j.jshs.2025.101109

回填工作流：[刷新已有论文中文摘要 #46253603539](https://github.com/captian-feng/exercise-physiology-watch/actions/runs/46253603539)，执行成功。

## 后续运行方式

配置仓库 Actions Secret DEEPSEEK_API_KEY 后，工作流每天按 100 条继续执行：

- PMID 优先从 PubMed 获取；
- DOI 回退到 Crossref；
- DeepSeek 只翻译已验证的英文摘要；
- 翻译成功后更新 catalog.sqlite.gz、网页摘要和 GitHub Pages；
- 不重新抓取期刊，不覆盖已有人工翻译。
