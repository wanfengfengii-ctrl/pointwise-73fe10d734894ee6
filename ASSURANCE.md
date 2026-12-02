# 一厅守场办理字段

甲乙的场次对仍按 `jia`、`yi` 排列。承诺针对已经受理的独立轮。两厅都须已经备妥各自的目标场，且两厅的目标各自不同于原场。已有本轮任何实际办理就不能首发，即使其回报仍未确认。首发一刻，甲留乙换和甲换乙留均可选择。观众沿 `/notices` 读回审定原文。首发后本轮的普通自动派发和现场适配器的普通单厅办理都不能另行实办。现场已实办的动作不能被当作未发生。

## 值班台

| 请求 | JSON 字段及结果 |
| --- | --- |
| `POST /assurances` | `assurance_id`、`change_id`、`text_id`、`revision`。成功返回 `assurance_id`、`policy`、`notice`。`notice` 是原 `/notices` 格式的固定提示，使用承诺号作 `notice_id`，占同一提示号命名空间。提示同时绑定原换场号。每轮只可有一个承诺。 |
| `POST /assurance-permits` | `permit_id`、`assurance_id`，另按公布口径传 `keeper` 或 `lead`，值为厅别。成功返回 `permit_id` 和 `permits`，后者以厅别为键，各值是供本厅安装的完整对象。每个承诺只发一组。 |
| `GET /assurances/{assurance_id}` | 返回 `assurance_id`、`policy`、`notice`、`permit_id`、`receipts`。发件前 `permit_id` 为 `null`，`receipts` 只含已核原执。查询无现场副作用。 |
| `POST /assurance-returns` | `assurance_id` 和 `receipt`，后者是厅端返回的原对象。可先送任一厅。成功返回所核收的 `receipt`。按发件和原轮核对两厅身份、原场、目标、实际动作及其获准依据。 |

值班台响应中的 `policy` 全服务统一为 `assigned` 或 `on_site`。`assigned` 由 `keeper` 指定守场厅，两厅均可先办。`on_site` 由 `lead` 指定先办厅，先办厅首办时可守原场或去目标，另一厅拿到同组先办原执后才能办互补动作。两种口径下均只兑现一守一换。

原 `/changes/{change_id}` 在两份原执未核齐时保持待查，已核齐后返回实际场次对和两厅原执。原 `/close_shift` 缺件返回 202 并列待核轮号，结清后本轮记录中的 `notices` 保留固定提示，`receipts` 保留两厅原执。班末件随后沿 `/shifts` 原样复领。普通轮沿各既有入口照常办，既有冻结件继续可读。

## 厅端

HTTP 启动接口沿用 `python3 -B -m switch.service --db 路径 --port 端口`，厅台增加 `--room jia` 或 `--room yi` 标明固定厅别。值班台和两个厅台各用自己的库。厅库代表本厅现场，演练以现场当前场次为 A。已装妥的厅无需访问值班台。请求中的许可与回执由馆内服务签出，由操作员按原对象转交，题内不要求密码学签发。错误的轮、厅或发件即使原件本身有效也须拒绝。

| 请求 | JSON 字段及结果 |
| --- | --- |
| `POST /assurance-install` | `permit` 为发给本厅的完整对象。成功表示该件已可在本厅持久使用。重复装同一原件可复领，装入别厅件返回 409。 |
| `POST /assurance-execute` | `request_id`、`permit_id`、布尔 `apply_target`。`true` 为本厅改讲目标场，`false` 为本厅实守原场。采用现场裁决口径的后办厅另交 `lead_receipt`。缺先办原执返回 202，可用原请求号补交原件。成功响应含 `receipt`，现场实际状态与首执一致。 |

`receipt` 公开 `receipt_id`、`assurance_id`、`permit_id`、`change_id`、`room`、`before`、`target`、`after` 和布尔 `applied`。现场裁决口径的后办厅原执须带可供值班台核实的同组裁决出处。馆内转交完整 `receipt` 对象。各厅每组只办一次，首办后改动作或以新号重复实办都返回 409。办成的相同请求号和原参数在回包遗失或重开后仍可取得原件。各新增入口按已办原号复领，改参、串件或失格返回 409，待办返回 202，未知引用返回 404，无效领域字段返回 422。旧 HTTP 请求体及路径段的通用规则沿用 README。

## 本地演练

`python3 -B -m samples.assurance_lab baseline` 演练现有轮次。甲乙均从 A 申请换 B，适用 AB、BA 的普通提示待查，观众读口为 404。甲厅实办未确认，值班台重开后继续原轮，确认后结果为 BB。

`python3 -B -m samples.assurance_lab assurance` 演练新增接口。甲厅已实切但未确认时首发应被拒绝。另从相同前态开新轮，先发布承诺，再发件并装到两厅。值班台停止后，分别在独立轮兑现 BA 与 AB。重开各厅仍可原号复领。一份回执先回来时，查询仍待查、交班仍待核。另一轮原执不能替代欠件，两份正确凭据核齐后，可读到带原提示和原执的固定班末件。

运行清单使用无外部依赖的本地 HTTP 服务，`/health` 为就绪读口。所提供的 `verify` 和 `demo` 运行现有业务。交付时核验入口应继续运行原回归并核对守场链路，演示应展示真实首发、实办及交班结果。
