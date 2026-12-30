# 备用检索、补漏和异常预警

[查看核验记录](https://github.com/captian-feng/exercise-physiology-watch/actions/workflows/literature-recovery.yml) · [OpenAlex 用量](https://openalex.org/settings/usage) · [保存 Actions 密钥](https://github.com/captian-feng/exercise-physiology-watch/settings/secrets/actions/new)

## 启用与停用

1. 使用 [OpenAlex 免费个人账户的 API Key](https://openalex.org/settings/api-key)。在用量页确认每日额度为 1 美元、预付余额为 0。不要购买预付额度或开通付费方案。
2. 在 GitHub 仓库的 Settings → Secrets and variables → Actions → New repository secret 中，将 Name 设为 `OPENALEX_API_KEY`，仅在 Secret 栏粘贴密钥本身，选择 Add secret。不要把密钥放在变量、文件、聊天、命令行参数、Issue 或 PR 中。
3. 下一次运行自动识别。若要立即验证，打开上述核验记录，选择 Run workflow，分支选 main。查看 Summary 中的 OpenAlex 状态、列表请求数和本轮确认消耗。密钥保存本身不会启动任务。删除该仓库密钥即可单独停用新增的 OpenAlex 通道。

## 费用边界

- 只有 main 的独立核验步骤可读取此密钥。固定向 `api.openalex.org` 发起 HTTPS 请求，采用 Authorization 请求头，拒绝跳转。不打印密钥、原始额度响应或异常正文。
- 每一页查询前都先请求免费的 `/rate-limit`。仅当每日预算等于 1 美元、预付余额为 0、用量与余额一致且每次列表查询单价不超过 0.0001 美元时才继续。下一页可能使账户用量超过 0.95 美元时停止，预留 0.05 美元。使用服务端返回的当期余额，不假定某个时区的零点重置。
- 每次运行最多 400 页，每页最多 100 条，只访问按 ISSN 和日期过滤的作品列表。按以上单价计算，单次运行最多使用 0.04 美元的免费额度。正常情况下只取实际需要的页数。每页还检查实际计价、剩余额度、预付余额及预算响应头。如遇不符、无法核实或 429，停止本轮 OpenAlex 请求，不切换账号，不调用付费备选。
- 该限制约束本流程。其他软件、网页和并发使用者也可能消耗同一账户额度。请保持免费账户且不充值，避免其他程序动用付费余额。原有官方任务使用的凭据和费用策略没有更改。
- 只使用公开仓库的标准 Linux 执行器及运行摘要、日志。新流程不上传额外构建附件、不使用付费翻译、全文下载或额外存储服务。若仓库改为私有，核验任务默认不执行。

## 运行与复查

官方 Daily journal watch 结束后运行，另设北京时间每天 22:15 的兜底检查。GitHub 定时任务可能延迟。同日同一份日报已核完且无欠查时，兜底任务跳过重复检索。当前流程只读，既不提交文件也不执行网站发布。旧采集流程中匿名的备用查询保持原状，不读取新增密钥。

| 模块 | 处理 |
| --- | --- |
| 12 备用来源 | 对全体期刊按 Crossref 电子出版日及 PubMed 入库、建档和电子出版日期核对，另用 OpenAlex 交叉核查。优先覆盖 RSS、官网或索引入口有异常的期刊。未提供密钥时仍使用前两种公开来源。 |
| 13 滚动补漏 | 使用 journals.txt 的期刊和 ISSN。一般回看 30 天，近期受影响的刊物回看 45 天。每个来源独立记录起止日期和未完成窗口。Crossref 分页少于预期时缩小日期窗口复查。仍有失败则从未完成窗口开头重新读取，再按标识去重。 |
| 14 异常预警 | 在 Actions 的 Summary 和 Annotations 中标示入口异常、连续失败、检索骤降、专题触顶、额度保护、未完成检索及待核线索。遇官方任务失败、日报过期、备用通道全部失败或全部空结果，将本次独立核验标红。它不阻塞原工作流。 |

原始来源未恢复时，即使其他索引可用也保留告警。骤降参考最近 7 份日报中至少 3 次有效结果，当中位数至少为 5、当次不足中位数的 20% 时提示。部分期刊近期确实没有论文，单次零结果不等于故障。专题触顶仅告警，补漏检索覆盖期刊清单，不承诺覆盖全部刊外专题和出版社独家条目。

历史记录从同一分支的 Actions 缓存中恢复。写入前查询仓库缓存使用量，仅在低于 8 GB 时保存最多 256 KiB 的状态文件。无法确认余量时跳过写入。状态包含日期、待续查窗口和去重指纹。记录失效后重新滚动核对，可能再次提示旧线索。主库、审批清单、排除清单、待翻译队列和第一期历史台账参与比对。英文标题、DOI 或 PMID 有冲突时仅提示复核。先前提示过的相同线索不重复计为首次发现。已在官方队列的不重复送翻译。

## 如何读报告

| 状态 | 含义 |
| --- | --- |
| `ok` | 本次正常。仍要核对每刊结果和未完成窗口。 |
| `key_missing` | 未配置密钥，或当前为不接收密钥的测试分支。 |
| `daily_reserve`、`run_cap` | 触及保留额度或单轮上限，后续轮次继续。 |
| `not_free_only` | 非 1 美元免费预算或存在预付余额，已停用。 |
| `price_or_quota_changed`、`quota_unknown`、`quota_or_response_unknown`、`billing_changed` | 价格、账户信息或响应格式异常，先复核官方说明，禁止放宽限额绕过。 |
| `http_401`、`http_403`、`http_429` | 检查授权或等待限额恢复。请勿将 Key 或完整响应贴入日志。 |

首次提示仅代表待核线索。先按 [外部任务协议](../.ai/TASK_PROTOCOL.md) 核实原文、范围、历史 PR 和外部台账。摘要页最多列 150 条。下载 GitHub 运行日志，检索 `EPW_ROW` 查看完整候选，`EPW_SCAN` 查看逐刊范围，`EPW_STATS` 查看汇总。预警留在 GitHub，不自动向外发送邮件、留言或建立 Issue。

[OpenAlex 计费和免费额度](https://help.openalex.org/access/pricing/) · [用量字段和鉴权](https://help.openalex.org/api/authentication/) · [GitHub Actions 密钥](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)
