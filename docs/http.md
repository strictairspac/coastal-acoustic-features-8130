# HTTP 字段

启动前设置 CATALOG_VIEWER_TOKEN、CATALOG_EDITOR_TOKEN 和 CATALOG_PUBLISHER_TOKEN，三个值须各不相同且至少 24 字符。
通过 Authorization: Bearer … 传递凭据。服务监听回环地址时，可直接从同机调用。各角色可用 CATALOG_<ROLE>_ACTOR 绑定稳定业务账号。

| 方法 | 路径 | 输入或作用 |
|---|---|---|
| GET | /healthz | 运行时版本、SQLite 日志模式和当前发布 |
| GET | /v1/profile | 项目场景、查询样例和操作名称 |
| POST | /v1/search | query 对象和可选 observe 布尔值，记录曝光后返回 impression_id |
| POST | /v1/feedback | impression_id、item_id、event |
| GET | /v1/deltas | after、ceiling、limit，游标页只含变更元数据 |
| GET | /v1/releases | 版本、策略摘要和草稿状态 |
| POST | /v1/preview | revision、可选 examples 数组 |
| POST | /v1/rehearsal | booklet（handover/opening），整册三态预演，只读 |
| POST | /v1/commission | booklet 与两家测量站 bids，输出复测委托意见，只读 |
| POST | /v1/ingest | 一个或多个具备 id 和单调 sequence 的 events |
| POST | /v1/stage | policy 对象 |
| POST | /v1/publish | revision、expected_generation、可选校验字段 |
| POST | /v1/rollback | expected_generation、target_generation |
| POST | /v1/operate | command、payload、expected_generation |
| GET | /v1/audit | after |
| GET | /v1/measurements | generation |

变更请求需指定 Idempotency-Key。同账号使用相同键重放内容会读回原结果。换内容须换键。
输入错误、未授权、版本冲突分别返回 400、401/403、409。错误响应带 error 和 message。

## 变更发布

导入采用按记录单调递增的序列号。同序列重放只允许内容完全相同。撤回使用 withdrawn=true。
把一页的 ceiling 和返回的 after 带到下一页，可以稳定遍历一次相同的草稿输入区间。

线上返回 generation、revision 和 snapshot，可复核实际使用的发布、策略和文档快照。
预览在同一事务上读取草稿输入和策略。发布可以比较 expected_high_water、expected_checksum 或 expected_preview_checksum。
同时指定 examples 和 require_match=true 时，发布要求每条业务样例命中预期首条结果。
发生写竞争时，先读当前发布，再由操作人决定是否重新提交。

## 整册预演与复测委托

预演对每道题给出三态判定，通过数 `matched`/`passed` 只统计已核实答对的题：

- `pass`：预期有片且首段命中；或预期留空且该条件下确无同频带母带（确认无片）。
- `fail`：能判明首段但选错，或预期有片却无片。答错不占用复测名额。
- `pending`：预期留空，但库里有同潮位、同频带母带而测量不可判读，等待复测。
  待复测题不计入通过数，但始终留在全册题数 `total` 内；`pending_questions`
  与 `failed_questions` 分别列出题号，`blocking = pending + failed`。

频带不匹配的母带在解码前先排除，不会因为自身测量不可读而占用别的题的复测名额。
预演在单个只读事务内对同一份草稿快照求值，并发岗位看到的通过数与待复测题号属于
同一馆藏；馆藏变动后旧预演的 checksum/high_water 失效，`require_match` 发布会被
409 驳回，旧版目录保留在线。同一笔请求断线重试由幂等键和无变化发版去重，不重复发版。

`/v1/commission` 比较两份测量报价。每个 bid 给出门时 `door` 与午后 `midday` 两个
节点能判明的潮位列表；两个目标等权：先比开门时涨潮片目能否定案，再比午后仍悬着的
题数，再相同按报价决胜。委托只安排复测，不预给分——受委托题在实测回来前仍记 pending。


回滚使用目标历史版本的成员范围，在里面使用现行记录和现行策略。已撤回的数据继续保持撤回。

可观察查询把命中结果挂到当时的 generation。回执只接受实际曝光的条目及同一身份，重复事件计一次。

如果导入草稿或回滚后的在线成员范围与输入不一致，业务操作返回版本冲突。发布员明确发布后，业务操作才会继续。
