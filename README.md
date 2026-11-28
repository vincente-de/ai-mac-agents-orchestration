# Vincente AI Agents Orchestration

Vincente is a local macOS AI-agent system that converts natural-language requests into validated, approved actions.

The project combines:

- [LangGraph](orchestration/engine.py) for task planning and routing
- Local [Ollama](llm.py) structured JSON responses
- [Pydantic](models.py) action and plan validation
- [FastMCP](mcp_servers/mac_server.py) for macOS tool execution
- Optional [voice input](main_voice.py) with faster-whisper
- macOS text-to-speech through `/usr/bin/say`

Supported operations are limited to opening approved applications, changing system volume, and listing a workspace directory.

## Architecture

```mermaid
flowchart LR
    User -->|Text| Main[main.py]
    VoiceUser[Voice user] -->|Speech| Voice[main_voice.py]

    Main --> Graph[LangGraph StateGraph]
    Graph --> Supervisor[Supervisor agent]
    Supervisor --> Ollama[Local Ollama model]
    Ollama --> Supervisor

    Supervisor --> System[System agent]
    Supervisor --> File[File agent]
    System --> Gateway[Execution gateway]
    File --> Gateway

    Gateway -->|Approval| MCP[FastMCP client]
    MCP -->|stdio| Server[macOS MCP server]
    Server --> macOS[macOS applications, volume, workspace]
    Gateway --> Audit[vincente-audit.log]
```

Request flow:

```text
User request
  -> LangGraph supervisor
  -> Ollama Plan
  -> System or file worker
  -> Pydantic action
  -> Permission check
  -> Human approval
  -> MCP tool
  -> macOS
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system design and [FUNCTION_DESIGN.md](FUNCTION_DESIGN.md) for function-level documentation.

## Repository Layout

| Path | Purpose |
|---|---|
| [main.py](main.py) | Terminal entry point for agent orchestration |
| [llm.py](llm.py) | Async Ollama client |
| [models.py](models.py) | Pydantic request, plan, and action schemas |
| [orchestration/engine.py](orchestration/engine.py) | LangGraph state and routing |
| [orchestration/gateway.py](orchestration/gateway.py) | Permissions, approval, MCP execution, and audit |
| [agents/supervisor.py](agents/supervisor.py) | Converts requests into ordered tasks |
| [agents/system_agent.py](agents/system_agent.py) | Produces system actions |
| [agents/file_agent.py](agents/file_agent.py) | Produces workspace-list actions |
| [mcp_servers/mac_server.py](mcp_servers/mac_server.py) | macOS FastMCP tool server |
| [main_voice.py](main_voice.py) | Standalone voice recognition prototype |
| [voice.py](voice.py) | Simple voice wake-word and approval module |
| [requirements.txt](requirements.txt) | Pinned Python dependencies |

## Requirements

- macOS
- Python 3.13 or a compatible Python version
- [Ollama](https://ollama.com/) running locally
- Microphone and speaker permissions for voice mode
- The following macOS command-line tools:
  - `/usr/bin/open`
  - `/usr/bin/osascript`
  - `/usr/bin/say`

Python packages are listed in [requirements.txt](requirements.txt).

## Installation

Create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Install and start the Ollama model:

```bash
ollama pull qwen2.5:7b
ollama serve
```

Create the approved workspace:

```bash
mkdir -p "$HOME/VincenteWorkspace"
```

## Run the Text Application

```bash
./.venv/bin/python main.py
```

Example requests:

```text
Open Safari
Set the volume to 40
Open Notes and set the volume to 25
List my Vincente workspace
```

Before each MCP action, the application asks:

```text
Approve this action? (y/n):
```

Enter `y` to execute or `n` to deny. Use `exit` to stop.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `VINCENTE_MODEL` | `qwen2.5:7b` | Ollama model used for planning and action generation |
| `VINCENTE_MIC_INDEX` | `-1` | Microphone index in `main_voice.py`; `-1` uses the default |
| `VINCENTE_WHISPER_MODEL` | `small.en` | faster-whisper model for `main_voice.py` |
| `VINCENTE_VOICE` | unset | Set to `1` to use voice approval instead of terminal approval |

Example:

```bash
export VINCENTE_MODEL=qwen2.5:7b
export VINCENTE_MIC_INDEX=1
export VINCENTE_WHISPER_MODEL=small.en
```

## Voice Mode

Run the standalone voice listener:

```bash
./.venv/bin/python main_voice.py
```

Wake-word variants include:

- `Hey Vincente`
- `Hey Vincent`
- `Hey Vicente`

Supported shutdown phrases:

- `exit`
- `go offline`
- `shutdown Vincente`

The standalone voice scripts currently recognize and speak text; they are not directly connected to `app.ainvoke()` in [main.py](main.py).

To use voice approval with the text agent system:

```bash
export VINCENTE_VOICE=1
./.venv/bin/python main.py
```

The gateway speaks the proposed action and expects the exact phrase:

```text
approve action
```

## Supported MCP Tools

| Tool | Arguments | Operation |
|---|---|---|
| `open_application` | `app_name` | Opens an approved application |
| `set_volume` | `level` | Sets volume from `0` to `100` |
| `list_workspace` | None | Lists up to 100 names in `~/VincenteWorkspace` |

Approved applications:

- Safari
- Finder
- Notes
- Calendar
- Mail
- Calculator

## Safety and Validation

The system has multiple boundaries:

1. Pydantic validates plan and action shapes.
2. Ollama is instructed not to invent capabilities.
3. LangGraph routes work only to `system` or `file`.
4. The gateway allows only agent-specific MCP tools.
5. Every action requires explicit approval.
6. The MCP server revalidates applications and volume values.
7. Workspace operations reject a symlinked workspace root.
8. MCP execution results and denied actions are audit logged.

Audit output is written to [vincente-audit.log](vincente-audit.log).

## LangGraph Functions

The graph is built by `build_graph(session)` in [orchestration/engine.py](orchestration/engine.py).

Main nodes:

- `supervisor`: creates an ordered plan
- `system`: converts system tasks into macOS actions
- `file`: converts file tasks into workspace actions

Shared execution:

- `run_worker`: executes the selected worker and advances `index`
- `route`: routes to `system`, `file`, or `END`
- `execute`: checks permissions, obtains approval, and calls MCP

See [FUNCTION_DESIGN.md](FUNCTION_DESIGN.md) for complete function signatures and call chains.

## Development Checks

Compile Python files:

```bash
./.venv/bin/python -m py_compile \
  main.py main_voice.py voice.py llm.py models.py \
  agents/*.py mcp_servers/*.py orchestration/*.py
```

Check package consistency:

```bash
./.venv/bin/python -m pip check
```

Verify requirements resolution:

```bash
./.venv/bin/python -m pip install --dry-run -r requirements.txt
```

## Known Limitations

- Voice recognition is a separate entry point from the LangGraph terminal application.
- The graph has no persistent memory or conversation state.
- Plans are limited to five tasks.
- The file agent can only list workspace names.
- No HTTP or remote API is provided.
- Voice approval requires the exact phrase `approve action`.
