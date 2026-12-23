# Remote AGY

[中文](README.md) · [Quick Install](#quick-install) · [Getting Started](#getting-started) · [Config Template](examples/hosts.example.json) · [Security](SECURITY.md) · [MIT](LICENSE)

**Offload tasks from your local Antigravity chat to a remote Linux dev box—and get concise results delivered right back to the conversation you choose.**

**[Download the v1.4.1 installer](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip)** · [SHA-256 checksums](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt) · [Latest release](https://github.com/Junrongh/remote-agy/releases/latest)

## Why Remote AGY?

If you plan, debug, or write docs in Antigravity on your laptop while your actual repo, toolchain, GPUs, or test suite live on a remote Linux machine, you know the drill: switch windows, re-explain the context, wait for the run to finish, dig through hundreds of lines of terminal output, and copy-paste the takeaway back into your original chat. Juggling two or three tasks at once makes it even messier.

**Remote AGY turns remote execution into an async, fire-and-forget workflow:**

- **Stay in your flow**: Dispatch heavy or environment-specific work from your local conversation; the remote AGY Hub spins up an isolated session while you keep working locally.
- **No copy-pasting logs**: Once the remote job finishes, the plugin routes a clean summary—plus key file paths—straight back to your chosen local conversation.
- **Track multiple runs in one place**: See running, completed, and blocked jobs with elapsed time, and jump directly to either the remote trace or your local thread.

> **Heads-up:** Only your task instructions are sent—uncommitted local edits and chat history are not synced automatically. Make sure the target code is already on the remote machine, and spell out the branch, repro commands, or read-only boundaries in the prompt.

## Where It Shines

| Everyday Scenario | Example Task to Dispatch | Suggested Recipient |
| --- | --- | --- |
| **Run tests without blocking local work** | Checkout `fix/coupon` and run `pytest tests/test_coupon.py -q`. Don't edit files. Report pass/fail counts, failing test names, and file paths. | Current conversation |
| **Triage a huge failed build log** | Find the **first** actionable error that broke the build, with file path, line number, and a minimal repro command. Do not re-run the build. | Current debugging chat |
| **Check overnight runs or benchmarks** | Read the last two experiment summaries and list the top three metric changes. Mark missing values as unknown; do not re-run training. | Existing analysis chat |
| **Inspect remote server / container logs** | Scan the last 30 minutes of service error logs and summarize the recurring errors and config paths. Read-only. | New standalone chat |

## Screenshots

Example workflow: running tests remotely and sending the failure summary back to your local chat (demo data; panel UI is currently in Chinese; click to zoom):

<table>
<tr><th width="50%">1. Dispatch a task</th><th width="50%">2. Track progress</th></tr>
<tr>
<td valign="top"><a href="docs/screenshots/dispatch.png"><img src="docs/screenshots/dispatch.png" alt="Model, effort, project, task and local recipient in the dispatch form"></a></td>
<td valign="top"><a href="docs/screenshots/tasks.png"><img src="docs/screenshots/tasks.png" alt="Jobs in progress, completed and awaiting input with links to both conversations"></a></td>
</tr>
</table>

Once a job finishes, jump to the remote session (`远程会话`) for full logs or back to your local thread (`本机回执`). The receipt itself stays concise—just the result and relevant file paths:

<img src="docs/screenshots/receipt.png" width="520" alt="Receipt showing 23 passing tests, a failed threshold case and a relative file path">

## How It Works

No open public ports and no reverse connections back to your laptop:

1. **Dispatch over your existing SSH**: Send a task from the panel or via the MCP tool in chat. Remote AGY reuses your OpenSSH config (keys, jump hosts, aliases) to ask the remote AGY Hub for a fresh session.
2. **Run in isolation**: The remote agent executes inside the target project and writes its summary, open questions, and relevant file paths to a session-scoped receipt file.
3. **Pull results back automatically**: A local Sidecar polls progress over SSH and triggers your chosen local conversation to fetch the receipt as soon as the job finishes.

## Requirements

- **Local**: Antigravity desktop with global plugins, MCP Apps, Sidecars, and the bundled `agentapi` notification command; Python 3.10+ and OpenSSH reachable by the desktop app (`python` on Windows, `python3` on macOS/Linux, plus `ssh`).
- **Remote**: Linux with Python 3.8+, `procfs`, a running & authenticated Antigravity SSH Hub, and the target project already opened there. No standalone remote `agy` CLI is needed.
- **Non-interactive SSH**: Verify your SSH alias works without interactive prompts (host key trusted, key/jump-host config in OpenSSH). The plugin runs SSH with `BatchMode=yes`.
- **Platform notes**: Verified on **Windows desktop → Linux Hub**. macOS and Linux desktop support is experimental (macOS also requires `lsof`). Because the plugin relies on AGY's discovery format and session APIs, upstream desktop updates can affect compatibility.

## Quick Install

### Option 1: One-Prompt Install via Antigravity (Recommended)

Copy the whole prompt into your local Antigravity chat. No edits are needed.

```text
Please install Remote AGY on this computer from https://github.com/Junrongh/remote-agy

1. Open https://github.com/Junrongh/remote-agy/releases/latest
   Download the installer ZIP and SHA256SUMS.txt from the same release.
   If v1.4.1 is still the latest release, use these direct links.
   https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip
   https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt
2. Verify the ZIP's SHA-256 against the entry for its exact filename. Extract only if it matches.
3. In the directory containing install.py and plugin.json, run these commands in order.
   python -IB install.py
   python -IB install.py --check
   On macOS or Linux use python3 for both. If already installed, keep the existing version and explain how to upgrade.
4. Report the verification and installation results and how to enable the plugin in Antigravity.
   Do not connect to SSH hosts or dispatch tasks.
```

### Option 2: Manual Install

Download [remote-agy-1.4.1.zip](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/remote-agy-1.4.1.zip). Verify its SHA-256 against the matching filename in [SHA256SUMS.txt](https://github.com/Junrongh/remote-agy/releases/download/v1.4.1/SHA256SUMS.txt), then extract it. Run the commands below from the directory containing `install.py` and `plugin.json`. The installer uses the Python standard library and requires no Node.js, pip or elevated privileges.

```sh
# Windows (PowerShell)
python -IB install.py
python -IB install.py --check

# macOS / Linux
python3 -IB install.py
python3 -IB install.py --check
```

### Enable the Plugin

Files install into `~/.gemini/config/plugins/remote-agy/` (stops safely if an older version exists; `--check` only verifies local files and `python`/`ssh` without touching remote hosts).

Enable **Remote AGY**, its MCP server, and the tracker under **Plugins → Installed**. Restart Antigravity if it doesn't appear right away, and don't register a duplicate MCP server manually.

## Getting Started

1. **Authorize a remote project**: In a local chat, open **⋮ → Plugins → 远程委派**. Pick an SSH alias (type to filter), confirm the remote project, and click [**授权此项目**](docs/screenshots/authorize.png). Authorizations are saved locally and shared with MCP/Skill calls; reopening the panel reconnects to your last host and restores its saved project, model, and effort level.
2. **Write the task & pick a recipient**: Choose a model and effort level available on the remote account. For a quick smoke test, ask a read-only question like checking whether `README.md` exists without reading or editing anything. Under [**回执发送到**](docs/screenshots/recipient.png), pick where the report lands:
   - **当前会话** (current chat): Best for continuing the discussion right where you are.
   - **已有会话** (existing chat): Search by project or title to route results into another active thread.
   - **新建会话** (new inbox): Spin up a separate thread (uses one local Hydrogen Low turn to initialize).
3. **Send and keep working**: Click **发送任务**, then close the panel. Check **任务列表** anytime to monitor progress or answer **待确认** (awaiting input) prompts. Remote runs consume remote model quota and write receipts into the remote session's artifact directory.
4. **Or dispatch straight from chat**: Once a project is authorized, you can ask in natural language to preflight an SSH alias/project with `remote-agy` and then dispatch a task without opening the panel.

## Good to Know & Troubleshooting

- **Keep AGY & the Sidecar running** for automatic callbacks. Job records persist locally across restarts, though actual thread wakeup depends on host app capabilities and target chat state.
- **Empty project list or unreachable host**: Confirm the remote AGY Hub is running, the project has been opened there, and `ssh <alias>` works non-interactively under the same OS user.
- **Dispatch timed out? Don't blindly retry**: Check **任务列表** first and recover by job ID—resending immediately can spawn a duplicate remote run.
- **`cancel` is local-only**: Canceling stops local tracking; to abort an active remote execution, stop it inside the remote AGY instance.
- **Permissions**: Remote tasks inherit the permissions of the target AGY environment—only authorize projects you trust. Model availability depends on your remote account.

For multi-host configs, model allowlists, home mount points, MCP parameters, error codes, and recovery commands, see the [full Chinese guide](docs/guide.zh-CN.md).

## Upgrade & Uninstall

Wait until active jobs finish, disable the plugin in Antigravity, then run from an extracted release directory (use `python3` on macOS/Linux):

| Action | Command |
| --- | --- |
| Back up & upgrade | `python -IB install.py --upgrade` |
| Verify installed files | `python -IB install.py --check` |
| Uninstall from plugins dir | `python -IB install.py --uninstall` |

Backups go to timestamped folders under `~/.gemini/config/remote-agy-backups/`. Upgrading and uninstalling preserve your local config, job history (normally in `~/.config/remote-agy/`, configurable via `REMOTE_AGY_CONFIG` or `XDG_CONFIG_HOME`), and remote conversations.

## Development & License

- Offline tests: `python -IB -m unittest discover -s tests`
- Build release bundles & SHA-256 checksums: `python -IB tools/release.py`
- Rebuild panel UI: run `npm ci` and `npm run build` inside `panel/` with Node.js 20+

Independent community plugin released under the [MIT License](LICENSE). Third-party panel notices are listed in [THIRD_PARTY.txt](panel/THIRD_PARTY.txt).
