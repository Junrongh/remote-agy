# 发布维护指南

## 源码布局

| 路径 | 用途 |
| --- | --- |
| `plugin.json`、`mcp_config.json`、`sidecars/`、`skills/` | AGY 入口和运行配置 |
| `scripts/transport.py`、`scripts/hub.py` | 本机 OpenSSH 传输和远端 Hub 适配 |
| `scripts/jobs.py`、`scripts/selection.py` | 本机任务库、跟踪和路由 |
| `scripts/panel*.py`、`scripts/local_app.py` | 面板工具、偏好与本机会话 |
| `panel/` | 面板源码、锁定的依赖、预构建 HTML 和第三方声明 |
| `tests/`、`tools/release.py` | 离线测试与白名单打包 |

## 生成发行包

在独立的干净工作区构建。使用 Python 3.10+、Node.js 20+ 和 npm。以下命令使用 `python`，Unix 环境可换成 `python3`。

```sh
cd panel
npm ci
npm run build
cd ..
python -IB -m unittest discover -s tests
python -IB tools/release.py
```

- 更新版本时同步修改 VERSION、MCP serverInfo、面板 App 版本和 CHANGELOG.md，并重新构建面板。新增文件需要检查安装器的 RUNTIME 和发布脚本的 PACKAGE、SOURCE 清单。
- README 截图放在 `docs/screenshots/`，并登记到 SCREENSHOTS。使用虚构数据填充真实面板，逐张检查文字和可见区域，避免截到桌面、个人项目、会话标识及凭证。打包脚本按二进制原样收录图片，检查 PNG 校验码并拒绝额外元数据。图片内可见的文字仍需人工复核。
- 构建脚本只读取清单内的文件，统一换行，固定 ZIP 时间戳。它检查部分常见敏感模式，可用环境变量 `REMOTE_AGY_PRIVATE_TERMS` 补充逐行匹配的本地敏感词。不要把真实秘密放进命令行、工作流或测试。自动检查不能代替人工复核。
- `dist/` 包含安装包、带 `-source` 后缀的完整源码包和 SHA256SUMS.txt。两个压缩包使用相同的顶层目录名，请分别解压。Windows 可使用 `Get-FileHash -Algorithm SHA256 文件名`，Linux 可在 dist 内使用 `sha256sum -c SHA256SUMS.txt`，macOS 可使用 `shasum -a 256 -c SHA256SUMS.txt`。
- 首次发布到 GitHub 时，推荐从独立解压的源码包根目录初始化仓库，保留点文件与 .github 工作流。检查 Git 作者姓名和邮箱，使用符合个人偏好的公开身份。确认暂存文件与源码清单一致后创建提交和对应版本标签。Release 附件选用安装包、源码包和校验文件。不要上传开发目录快照、安装备份或本机用户数据。
- CI 只执行构建与测试，不会推送、创建 Release、连接 SSH 或派发真实任务。发布前在隔离环境执行安装、校验、升级、卸载。需要验证真实回调时，仅使用有权访问的测试设备与项目。
