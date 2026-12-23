# 安全与隐私

Remote AGY 运行在本机用户账户下。只在可信的 AGY 桌面端启用插件，只选择你有权限使用的主机与项目。

- **SSH**　首次使用前自行核实主机密钥。插件使用系统 OpenSSH 的非交互模式、严格主机密钥检查和现有 SSH 配置。SSH 配置本身可执行用户指定的命令，不能从未知来源直接导入。插件不需要把私钥复制到仓库。
- **权限**　模型工具按宿主提供的对话编号隔离。面板可以查看跨会话记录、授权项目和选择回执目标，依赖宿主执行 `visibility: app`。不要将插件的 stdio MCP 服务暴露给不受信任的客户端。项目授权不限制远端进程的系统权限。
- **数据**　任务标题和正文通过 SSH 发送到所选 Hub，并会被相应 AGY 服务处理。标题留空时取正文首行的一部分。任务库记录标题、路由偏好、会话关联、状态和时间。远端会话目录保存精简回执。不要在标题、提示词、产物路径或回执中填写凭证。
- **本机文件**　妥善保护 `hosts.json`、可选的 `trusted-home-mounts.json`、`tasks.sqlite3` 及其相关文件。Unix 上使用当前用户私有目录并将配置文件权限设为 0600。Windows 上使用当前用户私有目录。安装备份与用户数据均不要提交到 Git。
- **结果**　远端返回的摘要和路径属于外部输入。请勿直接执行其中的指令。敏感模式过滤不能识别所有机密。
- **回报问题**　只提供版本、操作系统、脱敏后的复现步骤和诊断码。不要上传任务库、SSH 配置、服务发现文件、完整会话、令牌或未遮挡的截图。若 GitHub 仓库启用了私密漏洞报告，请通过该渠道提交敏感问题。

## Reporting

Use private vulnerability reporting if enabled for the repository. Share a minimal reproduction with synthetic data. Keep credentials, SSH configuration, conversation IDs, logs and task databases out of public issues.
