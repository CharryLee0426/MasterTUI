# mastertui

`mastertui` 是一个终端系统监控 TUI，底部带有 Agent 聊天输入框。它可以显示
CPU、内存、磁盘、电池、网络吞吐、尽力而为的 GPU 数据，以及 CPU 占用最高的进程。
Agent 会读取当前监控快照，并回答你关于电脑状态的问题。

English documentation: [README.md](README.md)

## 功能

- 实时终端面板：CPU、内存、磁盘、电池、网络、GPU、进程列表。
- TUI 底部提供 Agent 输入框。
- Agent 回复会使用当前监控数据作为上下文。
- Agent 输入框支持斜杠快捷操作，可查看帮助、清空聊天、刷新快照和退出，并在输入时显示前缀建议。
- 支持滚动查看较长的 Agent 回复。
- OpenAI Agent 模式支持网页搜索，可查询当前信息。
- OpenAI API Key 启动引导：输入、验证、本地保存。
- 支持离线本地 Advisor 模式，方便开发和测试。
- 支持通过 `mastertui` 命令或 `./bin/mastertui` 从终端启动。

## 环境要求

- Python 3.10 或更高版本。
- macOS 或 Linux。
- 默认 Agent 模式需要 OpenAI API Key。

基础 TUI 不需要额外 Python 依赖包。

## 从源码运行

在本仓库目录下执行：

```bash
./bin/mastertui
```

也可以直接运行 Python 包：

```bash
python3 -m mastertui
```

## 安装命令

在当前 Python 环境中以可编辑模式安装：

```bash
python3 -m pip install -e .
mastertui
```

## OpenAI API Key

默认情况下，`mastertui` 使用 OpenAI API。如果没有检测到 `OPENAI_API_KEY`，
程序会在 TUI 启动前提示你输入，随后向 OpenAI 验证该 Key 是否可用。验证通过后，
程序会把 Key 保存到本地，并继续启动监控界面。

保存位置：

```bash
~/.config/mastertui/env
```

该文件会使用 `0600` 权限写入。之后启动 `mastertui` 时，程序会把保存的 Key
加载到当前进程的 `OPENAI_API_KEY` 环境变量中。

你也可以手动提供环境变量。手动导出的 `OPENAI_API_KEY` 优先级高于本地保存文件：

```bash
export OPENAI_API_KEY=...
mastertui
```

可选模型配置：

```bash
export OPENAI_MODEL=gpt-4.1-mini
```

OpenAI 模式默认启用 Responses API 的网页搜索工具，因此 Agent 可以在需要时查询当前文档、
发布说明、新闻或其他近期可能变化的信息。默认回复会聚焦文本内容，不会追加来源 URL 列表，
除非你明确要求链接。如果希望禁用网页搜索，让回复只基于监控快照和模型知识：

```bash
export MASTERTUI_WEB_SEARCH=0
```

如果你的 OpenAI 账号或模型需要使用较早的 preview 工具名，可以设置：

```bash
export OPENAI_WEB_SEARCH_TOOL=web_search_preview
```

## 离线模式

如果你想在没有 OpenAI API Key 的情况下开发、测试或使用，可以执行：

```bash
mastertui --agent local
```

本地 Advisor 不会访问网络，只会基于当前监控快照做简单规则分析。

## CLI 参数

查看帮助：

```bash
mastertui --help
```

可用参数：

- `--interval SECONDS`：刷新间隔，默认 `2.0` 秒。
- `--agent openai|local`：Agent 后端，默认 `openai`。

也可以通过环境变量设置默认 Agent 模式：

```bash
export MASTERTUI_AGENT=local
```

## 快捷键

- `q`：退出。
- `Tab`：在进程表和 Agent 输入框之间切换焦点。
- `Enter`：当输入框获得焦点时，发送 Agent 问题。
- `Ctrl+U`：清空当前输入。
- `Up` / `Down`：当进程表获得焦点时，滚动进程表。
- `Up` / `Down`：当 Agent 输入框获得焦点时，滚动聊天历史。
- `PageUp` / `PageDown`：按页滚动聊天历史。
- `Home`：跳转到更早的聊天历史。
- `End`：回到最新聊天消息。

## Agent 快捷操作

在 Agent 输入框输入以下命令并按 `Enter`：

- `/help` 或 `/?`：显示可用快捷操作。
- `/clear`：清空聊天历史。
- `/refresh`：立即刷新系统快照。
- `/exit`、`/quit` 或 `/q`：退出。

当输入内容以 `/` 开头时，匹配的快捷操作会显示在输入框上方。按 `Tab` 可接受第一个建议。

## 平台说明

GPU 指标是尽力而为的：

- 在 NVIDIA Linux 系统上，如果存在 `nvidia-smi`，会使用它读取 GPU 数据。
- 在 macOS 上，只有当系统提供非特权 GPU 数据源时才显示 GPU 利用率；否则显示
  `N/A`。

部分系统指标依赖系统命令或接口，例如 `ps`、`netstat`、`pmset`、`vm_stat`
或 `/proc`。如果当前终端环境阻止这些命令，TUI 会继续运行，并在面板中显示相关错误。

## 开发检查

编译检查：

```bash
python3 -m compileall -f mastertui
```

在没有 API Key 的情况下运行本地模式：

```bash
env -u OPENAI_API_KEY python3 -m mastertui --agent local
```
