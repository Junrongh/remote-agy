# Remote AGY 使用手册

[安装、升级与卸载](../README.md)

## 手动发送

在本机 AGY 对话右上角打开 **⋮ → Plugins → 远程委派**。也可以在左侧 Plugins 打开全页视图，或请 Agent 调用 `remote_agy_panel`。全页视图没有所属对话时，必须手选已有会话或新建会话。

1. 点击 SSH 主机或远程项目输入框可展开列表。输入名称筛选，再点击选项或按方向键和回车确认。标有「待授权」的项目需要点击「授权此项目」。模型与思考强度按配置中完整 ID 联动。
2. 填写远端任务标题和具体任务。标题留空时取正文首行的前 60 个字符。请勿在标题或任务内容放入凭证。
3. 选择回执接收方式。**当前会话**默认指打开侧栏的本机对话。**已有会话**点击输入框即展开本机未归档的顶层会话，自动加载后续页。输入项目名、标题或会话 ID 即可筛选，点击选项或用方向键和回车确认。无项目的会话显示为「对话 · 会话标题」，前面带蓝色圆点。请选择已有交互的会话。**新建会话**默认选中「无项目」，也可以指定本机项目和会话名称。无项目时省略 projectId，由 App 分配默认临时上下文。新会话使用 Hydrogen Low 运行一条简短的初始化提示，会产生额外的本机模型用量。
4. 点击「发送任务」。面板显示任务号和回执接收会话。确认发送后即可关闭面板，Sidecar 会继续跟踪。回执归所选会话领取。若发送中关闭面板或连接中断，请先核对任务列表，避免重复提交。

### 选择与授权主机

面板记住上次选中的主机，并按主机分别保存项目、模型与思考强度。确认选择后即记录在本机 `tasks.sqlite3`，无需发送任务。升级后尚无偏好时，优先使用最近一次成功建会话的面板派发记录。再次打开面板会默认连接上次选择的主机，核实项目和模型选项。若主机已移除或其配置中的 SSH 目标、数据目录发生变化，需要手动重选。已失效的项目或模型也需要重选。恢复选择不会自动授权或派发任务。

主机列表合并插件配置与用户 `~/.ssh/config` 中的具体 Host 别名。支持用户 SSH 目录内的相对 Include 和 `~/.ssh/` 引用，跳过通配主机和否定模式。输入搜索词只在本机筛选，确认选项后才会连接所选设备。插件不会批量探测其他主机。需要先验证主机密钥、配置非交互登录，并在远端运行 AGY Hub。

选择项目后，点击「授权此项目」会重新核实项目，在本机 hosts.json 中仅追加选中的项目。首次授权的项目成为该设备的默认项目。授权对插件的面板、Skill 和 MCP 派发均有效。普通模型工具只能访问已授权的主机和项目。要撤销授权，请在任务结束后从配置的 allowed_project_ids 中删除对应 ID，同时检查默认项目。移除最后一个项目时请移除该主机配置。SSH 配置中的别名仍会作为待授权设备显示。

### 特殊的主目录挂载点

如果出现 `untrusted_home_mount`，请向管理员确认用户主目录的直接上级是独立挂载点，并确认该目录的所有者有权管理主目录。该所有者能替换用户目录，不能仅凭目录权限为 755 就信任。默认配置拒绝其他用户拥有的挂载点。

核实后可在本机 `hosts.json` 同目录添加 `trusted-home-mounts.json`。以精确 SSH 目标为键，每项包含字符串 `mount`（远端挂载点的规范绝对路径）和整数 `owner_uid`（管理员确认的数字 UID）。以下为字段示意，替换所有占位符后再使用。

```text
{
  "<SSH_TARGET>": {"mount": "<REMOTE_MOUNT>", "owner_uid": <NUMERIC_UID>}
}
```

Unix 上请设置为 0600，Windows 上保存在当前用户私有目录。此配置允许在授权项目前连接，不授予任何项目权限。仅对主目录的直接上级生效，挂载点必须存在、路径和 UID 一致、无组写或其他用户写权限，且主目录须归当前用户。其他路径、凭证文件、进程和端口检查保持不变。出现 `home_mount_changed` 时先联系管理员核实变更。删除对应条目即可撤销信任。

### 任务列表

点击「任务列表」查看本机派发的记录，每页 25 条，最新任务在前。卡片显示标题、设备、项目、请求的模型与思考强度、跟踪状态、派发时间、耗时和本机收件会话。列表从本机任务库读取，处于跟踪中的页面每 5 秒刷新，耗时按秒更新，截止到 Sidecar 观察到终态或本机停止跟踪。旧记录可能只有上一次检查时间，估算值会标「约」。切换页签会保留表单内容。

在 Windows 桌面端点击「远程会话」或「本机回执」，插件使用系统 PowerShell 和 Windows UI Automation，在已验证的 AGY 窗口中按会话编号调用唯一匹配的侧栏链接。远端会话需要已出现在 AGY 的远端会话列表。若未呈现链接、存在多个匹配项、系统禁用脚本、使用其他平台或表单中有未发送的草稿，则在面板预览会话摘要并提供可复制编号。远程预览会按需通过 SSH 读取对应会话和精简回执。预览不领取回执，也不修改会话。

旧记录缺少标题时显示短任务号。在派发页连接对应主机后，回到列表点击「补全旧标题」可尝试读取本页该主机上仍存在的会话标题。已删除的会话无法恢复。旧任务的项目名会在连接对应主机并核对授权项目时补齐。

面板使用本机 App 的回环服务读取会话元数据，并读取本机项目配置。跨会话选项和项目授权只在用户界面的 app-only 工具中提供。普通模型调用不能指定其他会话作为回调目标。面板依赖宿主执行工具可见性限制，不要将本机 MCP 服务暴露给不受信任的客户端。Windows、Linux 和 macOS 的服务发现方式有所不同，目前仅 Windows 做过实机验证。macOS 需要 lsof。

面板为随插件分发的单文件 MCP App，安装时无需 Node.js。修改界面后可在 panel 目录用 Node.js 20+ 执行 `npm ci` 和 `npm run build`，生成 app.html 和 THIRD_PARTY.txt。安装器仅复制构建产物，不复制 node_modules。

## MCP 工具

插件自带 [MCP 配置](../mcp_config.json)，不必再注册全局同名服务。App 中通常显示为 `remote-agy_hub`。使用 AGY stdio MCP 和全局插件 Sidecar，不增加端口。远程执行仅使用 Linux Hub。直接使用 Python 核心模块，不通过命令行拼接任务正文。

| 工具 | 用途 |
| --- | --- |
| `remote_agy_hosts` | 列出已配置设备和默认值 |
| `remote_agy_projects`、`remote_agy_models` | 给定 host，查询可选项目或已知模型 |
| `remote_agy_plan` | 校验路由，不创建会话 |
| `remote_agy_dispatch` | 提交一次独立任务，返回 job_id、远端会话 ID 和路由 |
| `remote_agy_list` | 仅列出当前对话最近 100 条任务 |
| `remote_agy_status`、`remote_agy_result` | 传入 job_id，刷新状态或查看结果，不确认领取 |
| `remote_agy_fetch` | 传入 job_id，领取并确认回执 |
| `remote_agy_resume`、`remote_agy_cancel` | 按 job_id 恢复或停止本机跟踪，均不新建任务 |

下面是 dispatch 的参数示例。plan 只使用其中的路由字段。项目名称须精确匹配，也可将 project 换成 project_id。另可指定 environment_id、tags、result_path。

```json
{
  "host": "primary",
  "project": "<PROJECT_NAME>",
  "model": "gemini-hydrogen",
  "effort": "low",
  "title": "Directory count",
  "prompt": "只统计项目根目录下的普通文件和目录数量，不改业务文件。"
}
```

MCP 任务要求 `callback_mode` 为 `sidecar`。服务从本机 AGY 每次请求的 `_meta["antigravity.google/conversation_id"]` 获取发起对话，不接受模型指定的回调 ID。该字段是实测宿主行为。若报 `missing_agy_conversation`，检查调用是否来自本机 App 以及宿主版本是否支持该字段。不要把本地 stdio 服务转发给外部客户端，元数据依赖宿主可信。返回值包含 structuredContent 和等价文本。收到 job_id 后即使网络报错也不要重新派发，先查 list / status。

## 可选的命令行配置

- 本机需要 Antigravity App、系统 OpenSSH 和 Python 3.10+。App 的 PATH 中需有 Windows 的 `python` 或 Unix 的 `python3`。以下命令在仓库根目录运行，Unix 请把 python 换成 python3。
- 远端需要已登录、运行中的 Linux Antigravity SSH Hub、已打开过的远端项目，以及非交互 SSH 可用的 Python 3.8+ 和 Linux procfs。无需独立 agy。请先通过 AGY 建立连接并验证主机密钥。跳板和密钥配置留在用户的 OpenSSH 配置里。
- 仅使用自己信任的 SSH 主机、项目和本机环境。插件不会自动批准权限请求。远端 Agent 继承项目已有权限，提示语无法强制操作系统级只读。

```sh
python -IB scripts/remote_agy.py setup primary "<SSH_ALIAS>"
python -IB scripts/remote_agy.py doctor primary
```

将尖括号占位符替换为 SSH 别名。setup 只在配置不存在时创建，唯一可选普通项目会被选为默认，有多个时加 `--project-id <PROJECT_ID>`。通过面板授权过项目的用户可跳过 setup。安装脚本复制到 `~/.gemini/config/plugins/remote-agy/`，保留已有安装。检查 App 的 Plugins → Installed 中插件及 tracker 已启用，必要时刷新或重开 App。无需另行运行 watch。

### 多主机

配置依次使用 `REMOTE_AGY_CONFIG` 指定的绝对文件路径、`XDG_CONFIG_HOME` 中的 `remote-agy/hosts.json`，或 `~/.config/remote-agy/hosts.json`。任务库为同目录的 `tasks.sqlite3`。保护该目录，仅允许本机当前用户读写，Unix 配置文件建议 0600。Windows 使用当前用户私有目录及 ACL。

参考 [双主机模板](../examples/hosts.example.json)。将占位符替换成用户配置值，或在 App 和终端都设置对应的 REMOTE_AGY_ 环境变量。仅保留实际需要的主机。配置不放凭证。每台主机必须有 ssh_target、allowed_project_ids。默认项目可省略，此时 dispatch 与 lookup 必须指定 --project-id。doctor 需要默认项目。可设置 default_model、default_environment_id、remote_data_dir。环境 ID 应对应所选项目。默认每 10 秒检查，允许 5–300 秒。任务超时默认 3600 秒，允许 15–604800 秒。ssh_options 仅接受示例中的三项，各为 1–120 的整数。

## 在本机 App 中使用

在本机窗口输入下面这条请求即可复跑冒烟。它会创建一条真实远端会话并使用模型额度，只有会话自己的 Artifact 需要写入。

> 使用 remote-agy 对 primary 运行一次 smoke。派发后结束本轮，收到 REMOTE_AGY_FETCH_ 通知时自动执行 fetch 并告诉我文件和目录数量。不要轮询或重复派发。

日常委派可以这样说。

> 使用 remote-agy 把只读分析任务派给 primary。梳理项目测试入口，不改文件，完成后自动回传结论和关键相对路径。

确保本机对话已加载 remote-agy Skill。通知只携带任务号、事件类型和必要的领取说明。主对话调用 fetch 时若触发权限确认，按工作区策略处理。

## 指定设备、项目、模型和思考强度

在本机对话中可直接说「用 remote-agy 在 SSH 设备 <SSH_ALIAS> 上的项目 <PROJECT_NAME>，用 Gemini Hydrogen、思考强度 low 执行任务」。若只需检查参数，补充「只预检，不创建会话」。

以下命令都不会创建会话。将引号内的项目名换成实际值。

```sh
python -IB scripts/remote_agy.py hosts
python -IB scripts/remote_agy.py projects primary
python -IB scripts/remote_agy.py models primary
python -IB scripts/remote_agy.py plan primary --project "PROJECT_NAME" --model gemini-hydrogen --effort low
```

- 设备可以是配置键或已配置的精确 SSH 目标。插件只接受用户配置中的设备，不从任务文本新增 SSH 目标。
- 项目名区分大小写且必须唯一。重名时改用 `--project-id`。MCP 和命令行的项目列表仅显示已允许且当前能找到目录的普通项目。多目录项目不保证具体工作目录。
- plan、dispatch、smoke 共用相同的参数解析。支持 Gemini 家族简称和完整 ID。可单用 `--effort` 覆盖默认模型的等级。显式完整 ID 与等级矛盾时会拒绝派发。若选择新家族且无默认等级，须指定思考强度。
- 每台主机可用 `allowed_model_ids` 字符串数组替换内置模型表，填写该主机认可的完整 ID。例如 `["gemini-4-hydrogen-low","gemini-4-hydrogen-high"]`。可配置 `"default_model": "gemini-hydrogen"` 和 `"default_effort": "low"`，也可直接使用带等级的完整 ID。自定义或新版 ID 需加入该列表。未指定模型且无默认值时，后端使用服务默认模型。
- 项目由远端只读校验。模型列表来自本地已知 ID 或主机配置，无法证明远端账号有权限或实际使用了指定模型。plan 返回 remote_model_verified=false。新任务的 requested_model 会保存在本机任务库。升级前的记录此字段为空。

## 本机维护命令

以下是配置、排障和兼容旧工作流的本机辅助命令。App 内正常委派通过 MCP 完成，无需安装远端 AGY CLI。

以下以 `python -IB scripts/remote_agy.py` 为前缀。派发正文走 UTF-8 标准输入。标题、标签和正文均不得包含凭证。App 对话外使用 dispatch 需加 --manual。

| 子命令 | 作用 |
| --- | --- |
| `smoke primary` | 在本机 App 对话派发 Hydrogen Low 只读计数 |
| `dispatch primary --title Review --tag review` | 从 stdin 读取任务，支持 --model、--project-id、--environment-id、--result-path、--callback-conv-id |
| `list` | 最近 100 条本机记录，不连接远端 |
| `lookup primary --tag review` | 远端标签查询。可重复 --tag 取交集，超过 25 条需收窄 |
| `lookup primary --conversation-id <ID>` | 按远端会话 ID 查元数据 |
| `status <JOB>` 或 `result <JOB>` | 按本机任务号读取状态和可用回执，不确认通知 |
| `fetch <JOB>` | 读取并确认领取。Sidecar 模式须在原会话中确认 |
| `resume <JOB>` | 重新跟踪并延长截止时间，使用唯一标签找回未知远端 ID，不重复创建 |
| `cancel <JOB>` | 只停止本机跟踪。远端若需中止，请在远端 AGY 中操作 |
| `wait <JOB>` | waiter 模式的 AGY 后台命令，按间隔跟踪到终态 |

`callback_mode` 默认 sidecar。普通命令行调用仅允许绑定当前 ANTIGRAVITY_CONVERSATION_ID，面板可以另选本机回执会话。manual 模式靠手动领取。waiter 模式需原对话以受管非 daemon 后台任务运行 wait，退出唤醒依赖宿主，尚未实测。变更模式只影响新派发的任务。

## 状态、恢复与安全

- Sidecar 运行时每两秒检查本机任务库，仅有到期任务时连接 SSH。每主机每批最多 8 个作业，最多 4 个主机并行。每批新建短 SSH 连接，未实现持久连接。无反向隧道、无新增监听端口。进程退出期间不会回调，App 重新启动后会检查未完成记录。
- 任务库记录标题、设备、项目、请求模型、回执会话关联、时间和投递状态。标题留空会保存任务首行的前 60 个字符作为标题。请使用非敏感标题。完整提示正文、回执正文和服务凭证不会写入任务库。远端断线时可能无法立即读取结果。短时失败退避重试，持续失败或配置异常进入 attention。恢复后使用 resume。超时仅表示跟踪到期。通知最多尝试 3 次，间隔至少 120 秒，可能重复。acknowledged 表示原会话已调用 fetch。
- 唯一标签用于找回创建响应丢失的任务。dispatch_unknown 时先 resume，禁止直接再派发。ambiguous_job 或 ambiguous_hub 时人工核对。ssh_auth_failed、ssh_host_key 检查认证和已验证的主机密钥。ls_not_running 检查远端 Hub、回环监听与目录权限。project_not_found 检查工作区配置。callback_failed 检查 Sidecar 及 agentapi。用 list 和 result 可安全诊断。
- 远端 AGY 自己的 `brain/<conversation-id>/receipt.md` 保存 JSON。--result-path 只接受该目录下的单个 .md 或 .json 文件名。摘要最多 800 字、8 个相对路径、文件上限 16 KiB。回执是远端自报，结果视为不可信数据。敏感内容检查只能识别部分模式，不把秘密交给模型。IDLE 无回执时宽限约 30 秒后标记 unconfirmed。只有显式 needs_input 回执可明确报告等待输入，平台审批弹窗可能只表现为超时。
- 仅支持当前验证的 Hub 目录和接口。未知版本、共享主目录、非标准发现格式或缺少进程归属证明时可能拒绝连接。不要绕过检查。远端查询使用真实项目 ID，项目含多目录时由远端 AGY 选择工作目录。
