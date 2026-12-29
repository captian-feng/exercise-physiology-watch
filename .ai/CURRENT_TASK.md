# 外部文献协作 · 当前任务

适用于外部 AI、定时检索任务和人工补漏。仓库官方自动采集与更新照常运行。先读 [README](../README.md)、[任务协议](TASK_PROTOCOL.md) 和 [字段规范](SCHEMA.md)。本文件替代旧的 PR 提交、跨日重交及智能体自有积压处理指令。

## 直接用于外部定时任务的指令

> 每次运行读取 `captian-feng/exercise-physiology-watch` 最新 main 的 `.ai/CURRENT_TASK.md` 与 `.ai/TASK_PROTOCOL.md`。保留原检索时间、期刊、专题和数据源。仅向协调者返回新线索、实质变化及到期复查结果。先核对主库、待翻译队列、共享台账、历史贡献、相关开放 PR 与分工。不得因跨日、未合并或未入库而重译、重交。仅提供候选数据与证据，不建分支、不提交 PR、不写仓库、不改数据库和网页。缺少共享台账或主库时仅报待核线索。无增量只报计数。以本指令替换原任务的提交步骤。

各外部调度端须使用上述指令。原任务若仍有强制推送步骤，移除该步骤并将执行端设为只读。仓库文档不会自动修改其他平台的本地设置。各次检索共用一个协调者，跨会话不得各自初始化工作台账。

## 协调者操作

从当前 main 的完整检出目录运行，使用 Python 3.12 标准库。下例为 Bash 命令。`$HOME/epw-review` 为同一协调者反复使用的仓库外目录。原始候选按来源分别保存，使用协议的 21 字段 JSON 数组。多份文件可在同一命令末尾列出。

```bash
STATE="$HOME/epw-review"
python scripts/candidate_ledger.py --workspace "$STATE"
# 有外部候选时，以下路径换为实际文件
python scripts/candidate_ledger.py --workspace "$STATE" "$STATE/inbox/batch.json"
```

- **查重范围**　自动读取 [公开台账](candidate-ledger.json)、`contributions/`、`approved-records/`、`exclusions/`、`pending-bilingual.json.gz` 和 `catalog.sqlite.gz` 的只读临时副本。仅在仓库外写 `ledger.json`、`report.json`。保留原始文件便于回查。只有协调者可以更新其所在的同一持久目录，不要并发写入。
- **快照外的变化**　公开台账的 `snapshot` 标出 #102–#110 的版本。每轮先按最新开放 PR、既有回执、各方积压清单及网页数据核对。程序不登录第三方平台。新增或更新的 PR 需另读其最新候选文件，作为已有交付核对，勿当作当天新发现。确认已交付后再登记回执。输入不完整时仅用独立临时目录加 `--limited` 做预查。该模式仍需审批、排除及待翻译文件，不产出待交付记录。
- **查看结果**　`report.json` 的 `candidates` 是完整核对表，`pending` 是尚未登记回执的变化，包含未处理完的上轮条目。按 ID 和 revision 对账，不按行数累计。历史版本已登记为旧交付，不会自动重发。原文位置见 `sources` 和 `last_change`，冒号后的数字为从 1 开始的行序号。主库或快照变化后重跑，不能使用失败运行留下的旧报告。
- **交付回执**　人工校核清单、确认交付成功后，另跑 `python scripts/candidate_ledger.py --workspace "$STATE" --ack '候选ID@版本号'`，引号内换成真实值。允许多次使用 `--ack`。回执只结束当前版本的交付，不批准入库。确认前保留待处理项。表内冲突和手工决定连同证据单独留档。
- **质量复核**　核对来源链接、英文原文、中文译文、术语、纳入范围和字段差异。来源或备注里新增的证据由协调者人工确认，纯时间戳、备注或同值刷新不计新版本。历史记录的字段摘要仅供查重，修复建议需核验原文。不能由报告直接生成发布批次。

| 核验状态 | 处置 |
| --- | --- |
| `covered`、`excluded`、`approved`、`queued` | 已覆盖、排除、已批准或已在官方队列。不要重复提交或翻译。 |
| `repair_suggestion`、`catalog_gap` | 主库存在缺项。前者有可查的候选字段，后者未提供对应内容。只核实差异。 |
| `awaiting_review`、`candidate` | 历史待审或新候选。逐条核验，均不等于已批准。 |
| `source_missing`、`incomplete`、`review`、`unverified` | 分别处理缺源、缺字段、冲突或范围待核、未查主库。不得计入确认新增。 |

## 公开历史核验

[查看首次核对清单](HISTORICAL_REVIEW.md)。

#102 为旧协作说明，禁止沿用其中的直接写入要求。#103 已合并，同一份贡献文件只计一次。#103–#110 的 173 条记录对应 113 篇候选。连同主分支历史贡献共 206 篇。保留来源、候选 ID、首次发现日期、规范化索引及字段版本摘要，不复制历史摘要全文。该计数表示候选身份数，不代表待入库数量。

[只读核验工作流](../.github/workflows/candidate-audit.yml) 每天北京时间 11:35 更新公开历史核验报告，附件保留 14 天，不读取私人工作目录。维护者可在 Actions 手动复查。该流程没有写库、提交或发布步骤。独立复测命令为 `python -m unittest discover -s scripts -p test_candidate_ledger.py -v`。
