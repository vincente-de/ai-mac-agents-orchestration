# Vincente AI Agents Architecture

## 1. Purpose

This repository is a local, agent-based macOS automation system. It combines:

- structured requests to a local Ollama model,
- LangGraph task routing,
- Pydantic-validated model output,
- MCP tool execution,
- permission and human-approval checks,
- optional voice input and macOS speech output.

The supported actions are intentionally narrow: open approved applications, change macOS output volume, and list files in an approved workspace.

## 2. Runtime Entry Points

### Primary text-flow entry point

[main.py](main.py) starts the full agent orchestration system:

1. constructs an MCP stdio server for [mac_server.py](mcp_servers/mac_server.py),
2. initializes an MCP client session,
3. discovers available MCP tools,
4. compiles the LangGraph application,
5. accepts terminal prompts,
6. invokes the graph, and
7. prints results or execution errors.

Start it with:

```bash
./.venv/bin/python main.py
```

### Standalone voice entry points

[main_voice.py](main_voice.py) and [voice.py](voice.py) provide microphone wake-word listeners, but they are currently not wired into [main.py](main.py). They only recognize commands and echo what was heard through macOS speech.

[main_voice.py](main_voice.py) is the fuller voice prototype:

- selects a microphone and Whisper model,
- recognizes speech with faster-whisper,
- detects wake-word variations,
- supports `exit`, `go offline`, and `shutdown vincente`,
- can print recognized levels and diagnostics.

[voice.py](voice.py) is a simpler voice prototype:

- uses the default microphone,
- uses Whisper `base.en`,
- detects `hey vincente`,
- speaks a confirmation and echoes the command.

## 3. High-Level Architecture

```mermaid
flowchart LR
    U[User] -->|Terminal text| M[main.py]
    U -->|Speech, standalone mode| MV[main_voice.py / voice.py]

    M --> LG[LangGraph orchestration engine]
    LG --> S[Supervisor agent]
    S -->|Ollama JSON plan| LLM[llm.py / Ollama]
    S --> SYS[System worker]
    S --> FILE[File worker]

    SYS -->|Validated system action| GW[Execution gateway]
    FILE -->|Validated file action| GW

    GW -->|Permission + approval| MCP[MCP client session]
    MCP -->|stdio| MS[macOS MCP server]
    MS --> MAC[/usr/bin/open<br/>osascript<br/>workspace listing/]

    GW --> LOG[vincente-audit.log]
```

The primary text flow does not call the supervisor and workers directly without LangGraph. The graph decides which worker handles each planned task and processes tasks sequentially in plan order.

## 4. Source File Map

| File | Responsibility |
|---|---|
| [main.py](main.py) | Terminal entry point; starts the MCP server and LangGraph loop |
| [llm.py](llm.py) | Async Ollama client; requests and validates schema-constrained JSON |
| [models.py](models.py) | Pydantic contracts for plans, tasks, and supported MCP actions |
| [orchestration/engine.py](orchestration/engine.py) | Builds the LangGraph state machine and routes tasks |
| [orchestration/gateway.py](orchestration/gateway.py) | Permission enforcement, approvals, MCP calls, and audit logging |
| [agents/supervisor.py](agents/supervisor.py) | Converts a user request into an ordered multi-agent plan |
| [agents/system_agent.py](agents/system_agent.py) | Converts a system task into an application or volume action |
| [agents/file_agent.py](agents/file_agent.py) | Converts a file task into `list_workspace` or unsupported |
| [mcp_servers/mac_server.py](mcp_servers/mac_server.py) | FastMCP server exposing approved macOS tools |
| [main_voice.py](main_voice.py) | Full standalone wake-word and Whisper voice prototype |
| [voice.py](voice.py) | Minimal standalone wake-word voice prototype |
| [vincente-audit.log](vincente-audit.log) | Generated HTTP and MCP execution audit trail |
| [.venv/](.venv/) | Local Python environment and installed dependencies |

## 5. Request-to-Execution Flow

```mermaid
sequenceDiagram
    participant User
    participant Main as main.py
    participant Graph as LangGraph
    participant Ollama
    participant Worker
    participant Gateway
    participant MCP
    participant macOS

    User->>Main: Enter text request
    Main->>Graph: ainvoke(initial AgentState)
    Graph->>Ollama: Supervisor plan request
    Ollama-->>Graph: Plan(tasks, message)
    Graph->>Graph: Route by task.agent
    Graph->>Ollama: Worker action request
    Ollama-->>Worker: Typed action JSON
    Worker-->>Gateway: action dict
    Gateway->>Gateway: Check agent permission
    Gateway->>User: Approve action y/n
    User-->>Gateway: Approval
    Gateway->>MCP: call_tool(tool, arguments)
    MCP->>macOS: subprocess or workspace operation
    macOS-->>MCP: Success or error
    MCP-->>Gateway: MCP result
    Gateway-->>Graph: Text result
    Graph-->>Main: results, message, error
    Main-->>User: Printed response
```

### Step-by-step flow

1. [main.py](main.py) starts [mac_server.py](mcp_servers/mac_server.py) as a subprocess using MCP stdio.
2. It initializes the MCP session and discovers tools.
3. [orchestration/engine.py](orchestration/engine.py) creates the graph with a supervisor and two worker nodes.
4. The initial state contains:
   - the request,
   - an empty task list,
   - index `0`,
   - an empty result list,
   - an empty error,
   - an empty message.
5. The supervisor calls [agents/supervisor.py](agents/supervisor.py), which asks Ollama to produce a [Plan](models.py).
6. Conditional routing sends each task to:
   - `system` for macOS actions,
   - `file` for workspace actions,
   - `END` when the task list is complete or an error occurs.
7. The worker calls Ollama and returns a Pydantic-validated action dictionary.
8. [orchestration/gateway.py](orchestration/gateway.py) checks whether the agent is permitted to use the tool.
9. The user approves or rejects the action.
10. The gateway calls the MCP tool, validates success, and logs the result.
11. [main.py](main.py) prints all worker results.

## 6. LangGraph State and Routing

[orchestration/engine.py](orchestration/engine.py) defines `AgentState`:

| Field | Type | Purpose |
|---|---|---|
| `request` | `str` | Original user request |
| `tasks` | `list[Task]` | Supervisor-generated tasks |
| `index` | `int` | Next task position |
| `results` | `list[dict]` | Worker execution results |
| `error` | `str` | Execution failure message |
| `message` | `str` | Supervisor explanation for no tasks or unsupported requests |

Routing rules:

- stop on a non-empty error,
- stop when `index` reaches the task count,
- otherwise route the current task to its assigned agent.

Workers append one result and increment `index`; they return an error and stop routing when an exception occurs.

## 7. Pydantic Contracts

[models.py](models.py) is the boundary that constrains LLM output.

### Plan contracts

- `Task.agent`: only `system` or `file`
- `Task.instruction`: text assigned to the worker
- `Plan.tasks`: ordered list of at most five tasks
- `Plan.message`: optional explanation

### System actions

- `open_application`: Safari, Finder, Notes, Calendar, Mail, or Calculator
- `set_volume`: integer between `0` and `100`
- `unsupported`: no operation

### File actions

- `list_workspace`: list workspace entries
- `unsupported`: no operation

The common contract forbids extra fields, while discriminated unions prevent ambiguous system actions.

## 8. Ollama Integration

[llm.py](llm.py) sends all structured model requests to:

```text
http://127.0.0.1:11434
```

Default model: `qwen2.5:7b`

Each request includes:

- a role-specific system prompt,
- the user or worker instruction,
- the Pydantic JSON schema,
- Ollama structured output format,
- temperature `0`.

`VINCENTE_MODEL` overrides the Ollama model name.

This is a local-only inference path. The gateway, Pydantic validation, MCP session, and macOS tools remain in the Python process.

## 9. MCP and macOS Tool Surface

[mcp_servers/mac_server.py](mcp_servers/mac_server.py) creates a `FastMCP` server named `Vincente-Mac-Control` and exposes three tools.

| Tool | Arguments | Implementation | Limits |
|---|---|---|---|
| `open_application` | `app_name` | `/usr/bin/open -a <app>` | Six-application allowlist in the MCP server |
| `set_volume` | `level` | `/usr/bin/osascript -e "set volume output volume <level>"` | Integer `0` through `100` |
| `list_workspace` | none | `Path.iterdir()` | `~/VincenteWorkspace`, symlinks denied, 100 names maximum |

The allowlist is enforced again at the MCP server, even though the gateway and Pydantic models already validate actions. This is the final execution boundary.

## 10. Permission and Approval Controls

[orchestration/gateway.py](orchestration/gateway.py) enforces agent-level tool permissions:

| Agent | Permitted tools |
|---|---|
| `system` | `open_application`, `set_volume` |
| `file` | `list_workspace` |

Before every tool call, the gateway:

1. verifies agent/tool permission,
2. extracts arguments,
3. prints request and execution details,
4. requires explicit approval,
5. logs the start,
6. calls MCP with a 20-second read timeout,
7. rejects MCP `isError` responses,
8. logs successful completion or failure.

Approval is keyboard-based by default.

Set `VINCENTE_VOICE=1` to use [voice.py](voice.py) for approval:

- the gateway speaks the requested action,
- listens for at most 8 seconds,
- accepts exactly `approve action`,
- rejects missing, mismatched, or timed-out answers.

## 11. Voice Data Flow

```mermaid
sequenceDiagram
    participant Mic
    participant Voice as main_voice.py / voice.py
    participant Whisper as faster-whisper
    participant Speech as /usr/bin/say
    participant User

    Voice->>Mic: Capture audio
    Mic-->>Voice: Raw PCM audio
    Voice->>Whisper: 16 kHz float samples
    Whisper-->>Voice: Transcript
    Voice->>Voice: Match Vincente wake word
    Voice->>Speech: Speak status or confirmation
    Speech-->>User: Audio response
```

### main_voice.py configuration

| Environment variable | Default | Purpose |
|---|---|---|
| `VINCENTE_MIC_INDEX` | `-1` | Microphone index; `-1` uses the default microphone |
| `VINCENTE_WHISPER_MODEL` | `small.en` | faster-whisper model |

### Voice module comparison

| Feature | [main_voice.py](main_voice.py) | [voice.py](voice.py) |
|---|---|---|
| Whisper model | Environment-selectable, default `small.en` | Fixed `base.en` |
| Microphone | Configurable device index | Default device |
| Wake variants | Vincente, Vincent, Vicente | Vincente only |
| Diagnostics | Extensive | Minimal |
| Shutdown handling | Built in | Not built in |
| Orchestration connection | None | None |

## 12. Audit and Generated Artifacts

[vincente-audit.log](vincente-audit.log) records:

- Ollama HTTP 200 responses,
- tool start events,
- tool completion events,
- denied actions,
- failures and exceptions.

The log does not contain tool output values beyond the gateway's normal logging fields. It is also configured as a workspace-relative file by [orchestration/gateway.py](orchestration/gateway.py).

Python cache directories and `.pyc` files under `__pycache__` are generated runtime artifacts and are not architecture components.

## 13. Naming and Integration Notes

The public and internal project branding has been changed to **Vincente**:

- environment variables: `VINCENTE_MODEL`, `VINCENTE_MIC_INDEX`, `VINCENTE_WHISPER_MODEL`, `VINCENTE_VOICE`,
- MCP server name: `Vincente-Mac-Control`,
- workspace path: `~/VincenteWorkspace`,
- audit log: `vincente-audit.log`,
- prompts and terminal messages.

The wake word and readiness text in [main_voice.py](main_voice.py) and [voice.py](voice.py) use Vincente.

There is also no direct link from the voice listener to the LangGraph orchestrator:

- `main.py` provides text-to-agent execution,
- `main_voice.py` provides speech recognition and echo behavior,
- `voice.py` provides approval-listening helpers and echo behavior.

A future end-to-end voice integration would send `get_command()` or equivalent transcript text into the same `app.ainvoke(...)` call used by [main.py](main.py).

## 14. Security and Safety Boundaries

The system has four defense layers:

1. Pydantic schemas limit action shape and values.
2. The supervisor is instructed not to invent capabilities.
3. The gateway restricts tools per agent and requires user approval.
4. The MCP server revalidates applications, volume values, and workspace access.

The MCP server also rejects symlink workspace roots and opens only approved macOS applications.

No shell-command generation is delegated to the LLM. Only fixed, audited subprocess arguments are executed by the MCP server.
