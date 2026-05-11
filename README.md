# mastertui

`mastertui` is a terminal system monitor with an agent chat panel. It shows CPU,
memory, disk, battery, network throughput, best-effort GPU data, and top
processes. The agent can read the current monitoring snapshot and answer
questions about what is happening on your computer.

Chinese documentation: [README.cn.md](README.cn.md)

## Features

- Live terminal dashboard for CPU, memory, disk, battery, network, GPU, and top
  processes.
- Agent input field at the bottom of the TUI.
- Agent responses use the current monitoring snapshot as context.
- Slash quick actions in the agent input for help, clearing chat, refresh, and
  exit, with prefix suggestions while typing.
- Scrollable chat history for long agent responses.
- Web search in OpenAI agent mode for current information.
- OpenAI API key setup flow with verification and local persistence.
- Offline local advisor mode for development and testing.
- Terminal command through the `mastertui` package script or `./bin/mastertui`.

## Requirements

- Python 3.10 or newer.
- macOS or Linux.
- An OpenAI API key for the default agent mode.

No Python package dependencies are required for the base TUI.

## Run From Source

From this repository:

```bash
./bin/mastertui
```

You can also run the package directly:

```bash
python3 -m mastertui
```

## Install The Command

Install an editable command in your active Python environment:

```bash
python3 -m pip install -e .
mastertui
```

## OpenAI API Key

By default, `mastertui` uses the OpenAI API. If `OPENAI_API_KEY` is missing,
the app prompts for it before the TUI starts, verifies it with OpenAI, saves it
locally, and then starts the monitor.

The saved key is stored here:

```bash
~/.config/mastertui/env
```

The file is written with `0600` permissions and loaded into `OPENAI_API_KEY`
inside the `mastertui` process on future launches.

You can also provide a key manually. An exported `OPENAI_API_KEY` takes
precedence over the saved file:

```bash
export OPENAI_API_KEY=...
mastertui
```

Optional model override:

```bash
export OPENAI_MODEL=gpt-4.1-mini
```

OpenAI mode enables the Responses API web search tool by default, so the agent
can look up current docs, release notes, news, or other recently changed
information when relevant. Responses stay text-focused and do not append source
URL lists unless you explicitly ask for links. To disable web search and keep
responses limited to the monitoring snapshot and model knowledge:

```bash
export MASTERTUI_WEB_SEARCH=0
```

If you need to use the earlier preview tool name for your OpenAI account or
model, set:

```bash
export OPENAI_WEB_SEARCH_TOOL=web_search_preview
```

## Offline Mode

For local development, testing, or use without OpenAI, run:

```bash
mastertui --agent local
```

The local advisor does not call the network. It uses basic rules over the
current monitoring snapshot.

## CLI Options

```bash
mastertui --help
```

Available options:

- `--interval SECONDS`: refresh interval, default `2.0`.
- `--agent openai|local`: agent backend, default `openai`.

You can also set the default agent mode with:

```bash
export MASTERTUI_AGENT=local
```

## Keys

- `q`: quit.
- `Tab`: switch focus between the process table and agent input.
- `Enter`: send the agent prompt when the input is focused.
- `Ctrl+U`: clear the current input.
- `Up` / `Down`: scroll the process table when it is focused.
- `Up` / `Down`: scroll chat history when the agent input is focused.
- `PageUp` / `PageDown`: scroll chat history by a page.
- `Home`: jump to older chat history.
- `End`: jump back to the latest chat message.

## Agent Quick Actions

Type these in the agent input and press `Enter`:

- `/help` or `/?`: show available quick actions.
- `/clear`: clear chat history.
- `/refresh`: refresh the system snapshot immediately.
- `/exit`, `/quit`, or `/q`: quit.

When the input starts with `/`, matching quick actions appear above the input.
Press `Tab` to accept the first suggestion.

## Platform Notes

GPU metrics are best-effort:

- On NVIDIA Linux systems, `nvidia-smi` is used when available.
- On macOS, GPU utilization is reported only when an unprivileged system source
  exposes it. Otherwise the GPU panel shows `N/A`.

Some system metrics depend on OS commands such as `ps`, `netstat`, `pmset`,
`vm_stat`, or `/proc`. If your terminal environment blocks those commands, the
TUI keeps running and shows the related error in the dashboard.

## Development Checks

Compile the package:

```bash
python3 -m compileall -f mastertui
```

Run local mode without an API key:

```bash
env -u OPENAI_API_KEY python3 -m mastertui --agent local
```
