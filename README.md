# 科学馆双厅讲解服务

每天开班时，编排员录入讲解场次、适用厅与审定文案。甲厅和乙厅各自准备。本轮具备准备凭据后，值班员办理共同或独立换场。现场即使已经完成切换，结果也可能仍待查。值班员可以先发布在所有可能结局中均适用的提示，交班员在指定换场全部结清后冻结实执及提示原件。

## 运行

在项目根目录使用 Python 3.11。运行清单所用的回归入口随平台物化提供。

```sh
python3 -B check_project.py
python3 -B -m samples.demo
python3 -B -m switch.service --db hall.sqlite3 --port 8765
```

服务只监听 `127.0.0.1`。命令行入口负责启动服务。业务通过 JSON HTTP 使用。`samples/defaults.json` 为缺项补入默认场次、文案和初始厅状态。重开同一数据库保留馆员修改、当前场次与已办原件。`samples/arrange.json`、`samples/publish.json`、`samples/handover.json` 供 demo 发送真实环回请求。

## 请求

| 方法与路径 | JSON 参数 |
| --- | --- |
| `POST /register` | `scenes` 为可选数组，元素含 `scene_id`、`name`、`rooms`。`texts` 为可选数组，元素含 `text_id`、`revision`、`body`。至少登记一项。显式登记已有场次会更新名称和适用厅。已有文案修订只能同内容重复登记。 |
| `POST /prepare` | `change_id`、`room`、`scene_id`。返回 `preparation_id` 和三项绑定。相同绑定可复领。 |
| `POST /change` | `change_id`、`before`、`target`、`mode`、`preparations`。方式为 `joint` 或 `independent`。`preparations` 以厅别为键，以准备凭据的整数号为值。共同办理需要两厅凭据。独立办理中实际申请切场的厅需要凭据。 |
| `GET /changes/{change_id}` | 按原号读取已核实实执。结清时返回 `result` 和两厅 `receipts`。待查时返回按厅展示的 `room_candidates` 和已核实的 `receipts`。 |
| `POST /apply_notice` | `notice_id`、`change_id`、`text_id`、`revision`、`applies_to`。适用组合是场次对的数组，按集合绑定。 |
| `GET /notices/{notice_id}` | 读取首次发布的 `body`、`revision`、`text_id`、`notice_id` 和 `change_id`。 |
| `POST /close_shift` | `shift_id`、`change_ids`，后者为非空、无重复的原换场号数组。未结清时返回待查原号。冻结后返回原范围、实执、已公开提示及其出处。 |
| `GET /shifts/{shift_id}` | 复领固定班末件。 |

厅别标识为 `jia` 和 `yi`。场次对均按先甲后乙排列，例如 `["A","B"]` 表示甲厅 A、乙厅 B。标识须为非空且首尾无空白的字符串，放入路径时按单个路径段编码。POST 使用 JSON 对象。请求体上限为 128 KiB。

换场接受时核对原前态、目标资格和准备凭据，执行时再核对原前态以及已接受的凭据绑定。准备本身不改变正式场次。共同决定只有两厅落实目标或两厅沿用原场两种结果。独立办理允许一厅保留、一厅切场。一轮的现场动作全部结束后可以办理下一轮，即使旧轮仍有结果待核。原号查询读取本轮实执，同号同参只补办未执行的动作，已办结果按原号复领。

例如两厅从 `AA` 办理到 `BB`。共同轮待查时可达结局只有 `AA`、`BB`。独立轮两厅均待查时有 `AA`、`AB`、`BA`、`BB`。提示覆盖可靠可达集合时首发，覆盖一部分时待查，无交集时拒绝。空适用集合在有可靠结局时拒绝。无可靠结局时返回待查。后续核实只会收窄同轮结局。已发布件和已冻结班末件均保留当时的原文和原出处。冻结后新发布的提示留在观众读口，既有班末件继续返回原件。

正常成功为 200，待查为 202。缺正文、未知换场和未冻结件为 404。请求号改参、正式前态冲突或现场尚有未执行轮次为 409。无效领域输入和全不适用的提示为 422。常规错误含 `code` 和 `message`，全不适用的提示另带 `status: rejected`，可按原参复领拒绝结果。

## 现场确认与回归

默认 `automatic` 方式实际执行并立即确认。嵌入时可用 `switch.service.create_server` 配置 `manual` 或 `held`。`manual` 接收请求后由现场适配器办理实际结果，`held` 实际执行但等待结果确认。现场适配器在 `switch.storage.transaction` 写事务中调用 `switch.decision.commit_joint_decision` 或 `commit_independent_room`，随后调用 `confirm_change` 使持久结果可核回。这些本机接入函数供现场和确定性样例使用。HTTP 的业务接口保持统一。

回归覆盖登记范围、准备绑定、共同提交中断、提交前后待查、按厅核实、提示首发及续办、跨轮封班和初始化保留。共同提交中断用显式检查点触发事务回滚。重开用关闭服务后在同一数据库上创建新服务检验。
