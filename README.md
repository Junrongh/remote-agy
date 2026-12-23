# Remote AGY

[English](README.en.md) · [快速安装](#快速安装) · [上手指南](#上手指南) · [使用手册](docs/guide.zh-CN.md) · [安全说明](SECURITY.md) · [MIT](LICENSE)

**在本机 Antigravity 对话里直接给远端 Linux 开发机派活，跑完自动把结果送回你指定的对话。**

**[下载 v1.4.1 安装包](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip)** · [SHA-256 校验文件](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt) · [查看最新 Release](https://github.com/Junrongh/remote-agy/releases/latest)

## 解决什么痛点？

很多人的开发日常都有点割裂：本地电脑开着 Antigravity 理思路、看需求、写方案，但真正能跑编译、单测、依赖或 GPU 的环境全在远端 Linux 服务器上。

没有这个插件之前，只要想在远端跑点东西，流程通常很折腾：

1. 切到远端窗口，把当前上下文重新讲一遍；
2. 干等它跑完，再从几百上千行输出里翻出真正有用的报错；
3. 手动把结论复制回本机对话继续聊。

要是手上同时并行查两三个问题，光是记“哪个窗口在跑哪件事”就够头疼的。

**Remote AGY 干的就是“跨机器异步派活 + 自动交卷”的事：**

- **不打断本地节奏**：直接在当前对话里把重活甩给远端 AGY，远端会新开一个独立会话去跑，你继续在本机写代码或查文档。
- **结果自动送回来**：远端跑完后，插件会把精简结论和关键文件路径直接推回你指定的本机对话，不用人工复制粘贴，也不用隔两分钟切过去问“跑完了吗”。
- **多任务集中盯进度**：在面板里统一看所有远端任务的耗时、状态和待确认问题，一键跳去远端会话看细节，或回到本机原对话接着聊。

> **提前避坑：** 发过去的是**任务指令**，不会自动同步你本地未提交的代码，也不会把整段聊天记录带过去。要测的改动记得先推到远端；分支名、复现命令、哪些文件不要动，最好直接写进任务里。

## 日常开发哪些时候最好用？

| 常见场景 | 可以直接派给远端的任务 | 回执放哪儿合适 |
| --- | --- | --- |
| **本地改完方案，想在远端跑单测** | 切到 `fix/coupon` 分支跑一遍单测，先别改代码。跑完告诉我通过/失败数、失败用例名、报错原因和文件路径。 | 当前开发会话 |
| **远端编译/构建挂了，日志几千行** | 找出导致构建失败的**第一处**根因错误，给出文件、行号和最小复现命令。不要重跑构建。 | 当前排障会话 |
| **服务器跑了一晚上实验/压测** | 读取最近两次运行的汇总文件，列出变化最大的三项指标；缺失字段标为未知，不要重新跑任务。 | 已有的实验分析会话 |
| **排查远端环境或容器日志** | 检查最近 30 分钟的服务错误日志，汇总报错类型和对应配置路径，只查不改。 | 新建一个独立会话 |

## 界面预览

以在远端跑单测并把结果送回本机为例（截图为演示数据，点击可看大图）：

<table>
<tr><th width="50%">① 派发任务</th><th width="50%">② 任务列表</th></tr>
<tr>
<td valign="top"><a href="docs/screenshots/dispatch.png"><img src="docs/screenshots/dispatch.png" alt="选择远程商城项目、Hydrogen Low，填写优惠券测试任务，回执发往当前会话"></a></td>
<td valign="top"><a href="docs/screenshots/tasks.png"><img src="docs/screenshots/tasks.png" alt="任务列表同时显示运行中、已完成和待确认的任务，以及耗时和两个会话入口"></a></td>
</tr>
</table>

跑完后可以直接点「远程会话」看完整过程，或点「本机回执」回到原对话；回执本身只保留结论和关键路径，不刷屏：

<img src="docs/screenshots/receipt.png" width="520" alt="远端回执摘要示例，24 个用例中有 1 个失败，订单应付 90 元，实际支付 100 元">

## 底层是怎么跑通的？

不需要开放公网端口，也不需要远端服务器反连你的电脑：

1. **本机派活**：在面板点发送，或者直接在对话里让 Skill 调 MCP 工具。插件直接复用你现有的 OpenSSH 配置，通知远端 AGY Hub 新开一个独立会话。
2. **远端独立跑**：远端 AGY 在目标项目里干活，把结论、需要你拍板的问题、相关文件路径写进该会话专属的回执文件。
3. **本机后台取回**：插件自带一个轻量后台进程（Sidecar），定期走 SSH 查进度；一发现跑完，就通知你指定的本机会话去拉回执。

## 安装前确认

- **本机**：支持全局插件、MCP Apps 和 Sidecar 的 Antigravity 桌面端（自动通知依赖内置的 `agentapi`），以及 Python 3.10+ 和 OpenSSH。确保 AGY 进程能找到 `ssh` 以及 `python`（Windows）或 `python3`（macOS / Linux）。
- **远端**：Linux 系统、Python 3.8+、可用的 `procfs`，以及已登录并运行中的 AGY SSH Hub，且目标项目已在 AGY 中打开过。**远端不需要额外安装独立版 `agy` CLI。**
- **SSH 免密**：先确保你用自己的 SSH 别名能直接免交互登录（主机密钥已信任、公钥或跳板机配置正常）。插件走 `BatchMode=yes`，所有代理/跳板机配置都留在你自己的 OpenSSH 里。
- **平台兼容说明**：目前在 **Windows 本机 + Linux 远端** 上实测跑通；macOS 和 Linux 桌面端还没做同等实机验证（macOS 还需要装好 `lsof`）。因为插件依赖 AGY 的服务发现格式与会话接口，桌面端升级时可能会有兼容性变动。

## 快速安装

### 方式一 · 复制提示词让 Antigravity 安装（推荐）

复制下面整段内容，直接发给本机 Antigravity，无需修改。

```text
请在本机安装 Remote AGY 插件，仓库为 https://github.com/Junrongh/remote-agy

1. 打开 https://github.com/Junrongh/remote-agy/releases/latest
   下载同一版本的安装包和 SHA256SUMS.txt。若最新版为 v1.4.1，可直接下载以下两个文件。
   https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip
   https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt
2. 核对安装包文件名对应的 SHA-256，只有校验通过后才解压。
3. 进入包含 install.py 和 plugin.json 的目录，依次运行
   python -IB install.py
   python -IB install.py --check
   macOS 或 Linux 上两条命令都用 python3。若已有安装，请保留原版本并告诉我如何升级。
4. 告诉我校验和安装结果，以及如何在 Antigravity 里启用插件。无需连接 SSH 主机或派发任务。
```

### 方式二：手动安装

下载 [remote-agy-1.4.1.zip](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip)，与 [SHA256SUMS.txt](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt) 中同名文件的 SHA-256 核对一致后解压。进入包含 `install.py` 和 `plugin.json` 的目录运行安装命令。脚本只用 Python 标准库，无需 Node.js、pip 或管理员权限。

**Windows (PowerShell)**

```powershell
python -IB install.py
python -IB install.py --check
```

**macOS / Linux**

```sh
python3 -IB install.py
python3 -IB install.py --check
```

### 启用插件

插件默认安装到 `~/.gemini/config/plugins/remote-agy/`（遇到旧版本会自动停下避免覆盖；`--check` 只校验本地文件和 `python`/`ssh`，不会连远端）。

装完后在 AGY 的 **Plugins → Installed** 里开启 Remote AGY，确认 MCP 服务和 tracker 已启用；没看到入口就重启一下桌面端，不用手动注册同名 MCP 服务。

## 上手指南

### 1. 选一台机器，只授权要用的项目

在本机对话右上角打开 **⋮ → Plugins → 远程委派**。点开「SSH 主机」就能看到你本机的 SSH 别名，支持打字筛选。选中后插件才会连过去拉取远端 AGY 项目列表，核对无误后点「授权此项目」。

<img src="docs/screenshots/authorize.png" width="448" alt="在远端执行区域核对 SSH 主机和远程项目，点击授权此项目">

授权记录存在本地，面板和对话里的工具共用。下次打开面板会自动重连上次选的主机，并恢复对应的项目、模型和思考强度，不会去批量扫描你的其他机器。

### 2. 写清楚干什么，以及结果发给谁

选一个远端账号可用的模型和思考强度。第一次用，可以先发个不改代码的只读小任务试水，确认通路没问题：

**标题**：检查项目说明文件

**任务内容**：

```text
只检查当前项目根目录是否存在 README.md。
不要读取文件内容，不要修改项目。
完成后只回报“存在”或“不存在”。
```

然后在「回执发送到」里指定收件人。简单区分一下：**上面的「远程项目」管在哪儿跑，这里的「回执发送到」管结果交给谁。**

<img src="docs/screenshots/recipient.png" width="448" alt="在已有会话下拉框中按项目名和会话标题选择本机收件会话">

- **当前会话**：最常用，结果直接回到你正在聊的窗口（从对话侧栏打开时默认选中）。
- **已有会话**：把结果送进另一个正在讨论的会话（可按项目名或标题搜索，请选已经有过对话记录的会话）。
- **新建会话**：单独开个干净窗口收结果（默认无项目，也可指定本机项目；插件会先用 Hydrogen Low 初始化一次该会话，多消耗一次本机调用）。

> 如果你是从左侧 Plugins 全页入口打开的，面板可能识别不到“当前会话”，手动挑一个已有会话或新建即可。

### 3. 点发送，然后该干嘛干嘛

看到生成任务号和回执目标后，直接关掉面板就行。**只要保持本机 AGY 和 Sidecar 开着**，跑完就会自动通知。注意，远端执行消耗的是远端账号的模型额度，回执文件会写在该远端会话的专属目录里。

随时可以打开「任务列表」看进度；如果远端卡住了，状态会变成「待确认」，点进去看它问了什么。在 Windows 上支持一键跳到 AGY 侧栏里对应的会话；如果当前窗口有未发送草稿、找不到匹配链接或在其他系统上，面板会直接展示摘要和可复制的会话编号。

### 4. 懒得点面板？直接在对话里说

只要项目授权过一次，后面就能直接用自然语言派活。把下面的占位符换成你的 SSH 别名和项目名（第一句先核对路由，确认无误后第二句再真正派发）：

> 用 remote-agy 预检 SSH 主机 `<SSH_ALIAS>` 上的 `<PROJECT_NAME>` 项目，模型 gemini-hydrogen，思考强度 low。只预检，不创建会话。

> 按刚才确认的设置派发任务。只找出这个项目的测试入口，告诉我最小测试命令和对应文档路径。不要运行测试，不要改文件，结果发回当前对话。

## 日常使用与排障须知

- **自动回传的前提**：远端完成后，Sidecar 会唤醒本机收件会话，由 Skill 调用 `remote_agy_fetch` 拉取结果，所以请保持 AGY 和 Sidecar 运行。任务记录存在本机，重启后仍可继续跟踪（具体唤醒效果取决于宿主版本、权限及目标会话状态）。
- **连不上或看不到项目**：项目列表为空，先检查远端 AGY Hub 是否在跑、项目是否在远端打开过、以及是否已授权；主机不可达，先在终端用同一账号测试 `ssh <别名>` 能否免交互登录。
- **超时别急着重发**：派发请求超时时，先去任务列表确认一下，按任务号恢复，直接重发可能会在远端多建一条重复任务。
- **取消只停本地**：`cancel` 只会停止本机跟踪，真要中止正在跑的远端任务，需要去远端 AGY 里停掉。
- **权限与模型**：远端任务直接继承目标环境的权限，**只授权你信任的项目**。面板里的模型列表来自预设 ID 或主机配置，实际能不能用取决于远端账号权限。

更多进阶配置（多主机、模型白名单、主目录挂载点、MCP 参数、错误码与恢复命令）请看[使用手册](docs/guide.zh-CN.md)。

## 升级与卸载

先确认没有还在跟踪的活跃任务，在 AGY 里停用插件，然后在解压后的发行包目录运行以下命令（macOS / Linux 请把 `python` 换成 `python3`）：

| 操作 | 命令 |
| --- | --- |
| 备份旧版并升级 | `python -IB install.py --upgrade` |
| 核对当前安装文件 | `python -IB install.py --check` |
| 移出插件目录（卸载） | `python -IB install.py --uninstall` |

旧版本会按时间戳备份在 `~/.gemini/config/remote-agy-backups/`，升级完重新启用插件即可。升级和卸载都不会删你的本机配置、任务记录和远端会话（用户数据默认在 `~/.config/remote-agy/`，也支持通过 `REMOTE_AGY_CONFIG` 或 `XDG_CONFIG_HOME` 自定义），需要彻底清理时再手动删除。

## 本地开发与许可

- 离线测试：`python -IB -m unittest discover -s tests`
- 打包发布（生成安装包、源码包及 SHA-256 校验文件）：`python -IB tools/release.py`
- 修改前端面板：进入 `panel/` 目录，使用 Node.js 20+ 运行 `npm ci` 和 `npm run build`

本项目为独立开发的社区插件，基于 [MIT 许可证](LICENSE) 开源。面板使用的第三方开源组件许可见 [THIRD_PARTY.txt](panel/THIRD_PARTY.txt)。
