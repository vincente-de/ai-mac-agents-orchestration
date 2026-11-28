# Vincente Function Design

## 1. Scope

This document describes the callable functions in the Vincente project, from application entry points through LangGraph routing, Ollama structured generation, MCP execution, macOS tools, and voice helpers.

The primary text and agent execution flow is in:

- [main.py](main.py)
- [llm.py](llm.py)
- [models.py](models.py)
- [agents/](agents/)
- [orchestration/engine.py](orchestration/engine.py)
- [orchestration/gateway.py](orchestration/gateway.py)
- [mcp_servers/mac_server.py](mcp_servers/mac_server.py)

The standalone voice flows are in:

- [main_voice.py](main_voice.py)
- [voice.py](voice.py)

## 2. End-to-End Function Call Graph

```mermaid
flowchart TD
    A[asyncio.run main] --> B[main]
    B --> C[build_graph]
    C --> D[supervisor node]
    D --> E[create_plan]
    E --> F[generate]
    F --> G[Ollama chat]
    G --> F
    F --> E
    E --> D
    D --> H[route]
    H -->|system| I[system node]
    H -->|file| J[file node]
    I --> K[run_worker]
    J --> K
    K --> L[system_agent.choose_action]
    K --> M[file_agent.choose_action]
    L --> N[generate]
    M --> N
    N --> O[Ollama chat]
    O --> N
    N --> K
    K --> P[execute gateway]
    P --> Q[session.call_tool]
    Q --> R[FastMCP macOS tool]
    R --> S[macOS subprocess or workspace]
```

## 3. StateGraph Design

The graph in [orchestration/engine.py](orchestration/engine.py) uses LangGraph `StateGraph`.

`StateGraph` manages typed state, named nodes, and conditional edges. It does not perform LLM calls or macOS operations itself.

### AgentState

| Field | Type | Initial Value | Meaning |
|---|---|---|---|
| `request` | `str` | User request | Original text supplied to the supervisor |
| `tasks` | `list[Task]` | `[]` | Ordered tasks produced by planning |
| `index` | `int` | `0` | Next task to execute |
| `results` | `list[dict]` | `[]` | Results from completed worker tasks |
| `error` | `str` | `""` | Worker or gateway execution error |
| `message` | `str` | `""` | Supervisor explanation when no tasks are executable |

### Graph structure

```text
START
  ↓
supervisor
  ↓
conditional route
  ├── system → system worker → conditional route
  ├── file   → file worker   → conditional route
  └── END
```

The graph returns to routing after every worker. Routing continues until all tasks are complete or an error is present.

## 4. Entry-Point Functions

## 4.1 `main()`

**Location:** [main.py](main.py:11)

**Type:** `async`

**Signature:**

```python
async def main() -> None
```

**Called by:** module runtime:

```python
asyncio.run(main())
```

**Calls:**

- `StdioServerParameters`
- `stdio_client`
- `ClientSession`
- `session.initialize`
- `session.list_tools`
- `build_graph`
- `asyncio.to_thread`
- `app.ainvoke`

### Functional behavior

1. Resolve [mcp_servers/mac_server.py](mcp_servers/mac_server.py).
2. Configure the MCP server to run through Python stdio.
3. Open an MCP stdio connection.
4. Initialize the MCP client session.
5. Discover available tools.
6. Build the LangGraph application.
7. Read terminal requests through `asyncio.to_thread`.
8. Initialize a fresh graph state for each request.
9. Invoke the graph.
10. Print results, unsupported-request messages, or errors.

### Input

Text entered at the `You:` terminal prompt.

### Output

Terminal text containing:

- available MCP tools,
- worker results,
- unsupported-request explanations,
- execution failures.

### Termination

The loop stops when the trimmed, case-insensitive request equals `exit`.

### Error behavior

Graph invocation failures are caught and printed as `Request failed: <exception>`.

---

## 5. LangGraph Functions

## 5.1 `build_graph(session)`

**Location:** [orchestration/engine.py](orchestration/engine.py:19)

**Type:** synchronous factory

**Signature:**

```python
def build_graph(session):
```

**Called by:** [`main()`](main.py:38)

**Calls:**

- `create_plan`
- `run_worker`
- `system_agent.choose_action`
- `file_agent.choose_action`
- `execute`
- `StateGraph`
- `graph.compile`

### Functional behavior

Creates and configures the supervisor, system, and file nodes. Registers routing edges and compiles the graph.

### Parameters

| Parameter | Purpose |
|---|---|
| `session` | Active MCP client session passed to the execution gateway |

### Return

A compiled LangGraph application supporting `app.ainvoke(...)`.

### Graph configuration

| Source node | Destination |
|---|---|
| `START` | `supervisor` |
| `supervisor` | conditional route |
| `system` | conditional route |
| `file` | conditional route |

Routes map to:

| Route | Destination |
|---|---|
| `system` | system worker |
| `file` | file worker |
| `finish` | `END` |

---

## 5.2 `supervisor(state)`

**Location:** [orchestration/engine.py](orchestration/engine.py:22)

**Type:** nested `async` LangGraph node

**Signature:**

```python
async def supervisor(state: AgentState)
```

**Called by:** LangGraph after `START`

**Calls:** [`create_plan()`](agents/supervisor.py:30)

### Input state

- `state["request"]`

### Process

1. Pass the original request to `create_plan`.
2. Receive a `Plan`.
3. Replace the task list with `plan.tasks`.
4. Reset `index` to `0`.
5. Copy `plan.message`.

### State update

```python
{
    "tasks": plan.tasks,
    "index": 0,
    "message": plan.message
}
```

LangGraph merges this update with the current state.

### Failure behavior

An exception raised here stops graph invocation unless handled by a higher-level caller. The graph does not currently convert supervisor exceptions into `state["error"]`.

---

## 5.3 `route(state)`

**Location:** [orchestration/engine.py](orchestration/engine.py:33)

**Type:** nested synchronous conditional router

**Signature:**

```python
def route(state: AgentState)
```

**Called by:** LangGraph after `supervisor`, `system`, and `file`

### Routing precedence

1. If `state["error"]` is present, return `"finish"`.
2. If `index >= len(tasks)`, return `"finish"`.
3. Read `tasks[index].agent`.
4. Return `"system"` or `"file"`.

### Output

One route key:

- `"system"`
- `"file"`
- `"finish"`

The route key is mapped to a named graph node or `END`.

---

## 5.4 `run_worker(state, agent, worker)`

**Location:** [orchestration/engine.py](orchestration/engine.py:46)

**Type:** nested `async` shared worker executor

**Signature:**

```python
async def run_worker(state, agent, worker)
```

**Called by:** nested `system()` and `file()` nodes

**Calls:**

- `worker(task.instruction)`
- `execute(session, agent, action, state["request"])`

### Parameters

| Parameter | Purpose |
|---|---|
| `state` | Current LangGraph state |
| `agent` | Permission and audit identity: `system` or `file` |
| `worker` | Agent-specific `choose_action` function |

### Process

1. Read the task at `state["index"]`.
2. Call the worker to convert the instruction into an action.
3. Send the action to the execution gateway.
4. Append the worker result.
5. Increment `index`.

### Success update

```python
{
    "results": state["results"] + [
        {
            "agent": agent,
            "task": task.instruction,
            "result": result
        }
    ],
    "index": state["index"] + 1
}
```

### Error update

```python
{
    "error": str(exc)
}
```

The next conditional route sees the error and ends execution.

---

## 5.5 `system(state)`

**Location:** [orchestration/engine.py](orchestration/engine.py:77)

**Type:** nested `async` LangGraph node

**Calls:** `run_worker(..., "system", system_agent.choose_action)`

**Purpose:** Connect the `system` graph node to the system agent implementation.

---

## 5.6 `file(state)`

**Location:** [orchestration/engine.py](orchestration/engine.py:84)

**Type:** nested `async` LangGraph node

**Calls:** `run_worker(..., "file", file_agent.choose_action)`

**Purpose:** Connect the `file` graph node to the file agent implementation.

## 6. Supervisor Function

## 6.1 `create_plan(user_request)`

**Location:** [agents/supervisor.py](agents/supervisor.py:30)

**Type:** `async`

**Signature:**

```python
async def create_plan(user_request: str) -> Plan
```

**Called by:** [`supervisor(state)`](orchestration/engine.py:24)

**Calls:** [`generate()`](llm.py:14)

**Schema:** [`Plan`](models.py:17)

### Input

The original user request.

### Process

1. Send `SYSTEM_PROMPT` as the supervisor system instruction.
2. Send the user request as the user prompt.
3. Request a JSON object matching `Plan`.
4. Return the Pydantic `Plan` instance.

### Rules encoded in the prompt

- produce at most five tasks,
- preserve execution order,
- assign only `system` or `file`,
- create atomic tasks,
- never invent capabilities,
- return no tasks with an explanation for unsupported requests,
- never execute actions directly.

### Output

```python
Plan(
    tasks=[Task(agent="system", instruction="...")],
    message=""
)
```

## 7. Worker Functions

## 7.1 `system_agent.choose_action(instruction)`

**Location:** [agents/system_agent.py](agents/system_agent.py:24)

**Type:** `async`

**Signature:**

```python
async def choose_action(instruction: str)
```

**Called by:** `run_worker()` for system tasks

**Calls:** [`generate()`](llm.py:14)

**Schema:** [`SystemAction`](models.py:39)

### Process

1. Convert the supervisor task into exactly one supported action.
2. Match the action against the `SystemAction` discriminated union.
3. Return `action.model_dump()`.

### Possible outputs

```python
{"tool": "open_application", "app_name": "Safari"}
```

```python
{"tool": "set_volume", "level": 50}
```

```python
{"tool": "unsupported"}
```

---

## 7.2 `file_agent.choose_action(instruction)`

**Location:** [agents/file_agent.py](agents/file_agent.py:19)

**Type:** `async`

**Signature:**

```python
async def choose_action(instruction: str)
```

**Called by:** `run_worker()` for file tasks

**Calls:** [`generate()`](llm.py:14)

**Schema:** [`FileAction`](models.py:43)

### Possible outputs

```python
{"tool": "list_workspace"}
```

```python
{"tool": "unsupported"}
```

The worker prompt forbids reading, modifying, or deleting files.

## 8. Ollama Function

## 8.1 `generate(system_prompt, user_prompt, schema)`

**Location:** [llm.py](llm.py:14)

**Type:** `async`

**Signature:**

```python
async def generate(system_prompt, user_prompt, schema)
```

**Called by:**

- `create_plan`
- `system_agent.choose_action`
- `file_agent.choose_action`

**Calls:** `AsyncClient.chat`

### Parameters

| Parameter | Purpose |
|---|---|
| `system_prompt` | Agent role, capabilities, and response rules |
| `user_prompt` | Original request or assigned task |
| `schema` | Pydantic model that defines expected JSON |

### Process

1. Generate the Pydantic JSON schema.
2. Append schema instructions to the system prompt.
3. Send system and user messages to Ollama.
4. Set the model with `VINCENTE_MODEL`, defaulting to `qwen2.5:7b`.
5. Set `format` to the Pydantic JSON schema.
6. Set temperature to `0`.
7. Validate returned JSON through `schema.model_validate_json`.

### Ollama configuration

```text
host: http://127.0.0.1:11434
timeout: 120 seconds
temperature: 0
```

### Return

A Pydantic model instance matching `schema`.

### Error behavior

Ollama connection, response, or Pydantic validation errors propagate to the caller.

- Supervisor errors may stop graph invocation.
- Worker errors are converted to `state["error"]` by `run_worker`.

## 9. Execution Gateway Function

## 9.1 `execute(session, agent, action, request)`

**Location:** [orchestration/gateway.py](orchestration/gateway.py:29)

**Type:** `async`

**Signature:**

```python
async def execute(session, agent, action, request)
```

**Called by:** [`run_worker()`](orchestration/engine.py:51)

**Calls:**

- logging functions,
- `voice.speak` and `voice.listen` when voice approval is enabled,
- `session.call_tool`,
- `TextContent` filtering.

### Parameters

| Parameter | Purpose |
|---|---|
| `session` | Active MCP client session |
| `agent` | `system` or `file` permission context |
| `action` | Validated tool action dictionary |
| `request` | Original user request for audit display |

### Functional steps

1. Extract `action["tool"]`.
2. Verify the tool is in the agent permission set.
3. Extract all keys except `tool` as MCP arguments.
4. Display request, agent, tool, and arguments.
5. Request approval.
6. Reject denied or timed-out approvals.
7. Log execution start.
8. Call the MCP tool.
9. Detect MCP tool errors.
10. Log success or failure.
11. Convert returned `TextContent` items into text strings.

### Permission table

| Agent | Permitted tools |
|---|---|
| `system` | `open_application`, `set_volume` |
| `file` | `list_workspace` |

### Approval mode

When `VINCENTE_VOICE=1`:

- import `speak` and `listen` from [voice.py](voice.py),
- speak the proposed action,
- listen for up to 8 seconds,
- accept only the exact phrase `approve action`,
- timeout or mismatch becomes denial.

Otherwise:

- use terminal `input("Approve this action? (y/n): ")`.

### MCP timeout

```python
read_timeout_seconds=timedelta(seconds=20)
```

### Return

```python
[
    "MCP text response",
    "Another text response"
]
```

### Exceptions

| Condition | Exception |
|---|---|
| Agent cannot use tool | `PermissionError` |
| User denies or approval times out | `PermissionError` |
| MCP result contains `isError` | `RuntimeError` |
| MCP call throws | Original exception |

All exceptions are propagated to `run_worker`, where they become `state["error"]`.

## 10. MCP Server Functions

## 10.1 `open_application(app_name)`

**Location:** [mcp_servers/mac_server.py](mcp_servers/mac_server.py:16)

**Signature:**

```python
def open_application(app_name: str) -> str
```

**Caller:** MCP client invoked by `execute()`

**Process:**

1. Reject any name outside `ALLOWED_APPS`.
2. Execute `/usr/bin/open -a <app_name>`.
3. Return a success string.

**Allowlist:**

- Safari
- Finder
- Notes
- Calendar
- Mail
- Calculator

**Failure:** raises `ValueError` or subprocess failure.

---

## 10.2 `set_volume(level)`

**Location:** [mcp_servers/mac_server.py](mcp_servers/mac_server.py:32)

**Signature:**

```python
def set_volume(level: int) -> str
```

**Caller:** MCP client invoked by `execute()`

**Process:**

1. Validate `0 <= level <= 100`.
2. Run `/usr/bin/osascript -e "set volume output volume <level>"`.
3. Return a success string.

**Failure:** raises `ValueError` or subprocess failure.

---

## 10.3 `list_workspace()`

**Location:** [mcp_servers/mac_server.py](mcp_servers/mac_server.py:52)

**Signature:**

```python
def list_workspace() -> list[str]
```

**Caller:** MCP client invoked by `execute()`

**Process:**

1. Reject `~/VincenteWorkspace` if it is a symlink.
2. Iterate its direct children.
3. Sort names.
4. Return at most 100 names.

**Failure:** raises `ValueError` for a symlinked workspace or filesystem errors.

## 11. Pydantic Contract Functions

Pydantic does not add callable application functions here. Its generated methods provide the contract behavior:

| Method | Used For |
|---|---|
| `model_json_schema()` | Send the expected JSON structure to Ollama |
| `model_validate_json()` | Validate and construct an LLM result |
| `model_dump()` | Convert a Pydantic action to a dictionary |

The schema classes are in [models.py](models.py):

| Class | Purpose |
|---|---|
| `Task` | One `system` or `file` instruction |
| `Plan` | Ordered tasks and optional supervisor message |
| `OpenApplication` | `open_application` action |
| `SetVolume` | `set_volume` action |
| `Unsupported` | Unsupported action |
| `SystemAction` | Discriminated system action union |
| `FileAction` | File action union |

Contracts prohibit extra fields where `Contract.model_config.extra == "forbid"`.

## 12. Main Voice Functions

## 12.1 `microphone()`

**Location:** [main_voice.py](main_voice.py:39)

**Caller:** `initialize()` and `listen()`

**Calls:** `speech_recognition.Microphone`

**Behavior:**

- use the default microphone when `VINCENTE_MIC_INDEX=-1`,
- otherwise create a microphone for the configured device index.

---

## 12.2 `initialize()`

**Location:** [main_voice.py](main_voice.py:49)

**Caller:** standalone module entry

**Calls:**

- `sr.Microphone.list_microphone_names`
- `microphone`
- `recognizer.adjust_for_ambient_noise`
- `WhisperModel`

**Behavior:**

1. print available microphones,
2. load faster-whisper,
3. calibrate ambient noise for 2 seconds,
4. print the resulting energy threshold.

---

## 12.3 `listen(timeout, phrase_time_limit)`

**Location:** [main_voice.py](main_voice.py:109)

**Caller:** `get_command()` and voice approval gateway

**Calls:**

- `microphone`
- `recognizer.listen`
- `model.transcribe`

**Behavior:**

1. open the microphone,
2. capture an utterance,
3. convert audio to 16 kHz 16-bit PCM,
4. convert it to a normalized NumPy float array,
5. transcribe it with faster-whisper,
6. return one combined text string.

**Return:** recognized text or `""`.

---

## 12.4 `speak(text)`

**Location:** [main_voice.py](main_voice.py:89)

**Caller:** readiness, approval, confirmation, and shutdown paths

**Calls:** `/usr/bin/say`

**Behavior:**

1. strip text,
2. print it,
3. invoke macOS text-to-speech,
4. wait 0.5 seconds to reduce echo.

---

## 12.5 `get_command()`

**Location:** [main_voice.py](main_voice.py:177)

**Caller:** standalone voice main loop

**Calls:** `listen`, `speak`

**Behavior:**

1. call `listen`,
2. match the Vincente wake-word regex,
3. return a command following the wake word,
4. ask for a second utterance when only the wake word was spoken.

## 13. Simple Voice Functions

[voice.py](voice.py) provides the same minimal pattern:

| Function | Caller | Calls | Purpose |
|---|---|---|---|
| `initialize` | module entry | `WhisperModel`, microphone calibration | Load base English Whisper |
| `speak` | `get_command`, gateway | `/usr/bin/say` | Output spoken text |
| `listen` | `get_command`, gateway | microphone, Whisper | Capture and transcribe speech |
| `get_command` | voice loop | `listen`, `speak` | Match `hey vincente` and return a command |

The default [voice.py](voice.py) wake regex is:

```regex
^\s*hey[\s,]+vincente\b[\s,.:!?-]*
```

## 14. Complete Text Request Call Chain

```text
main()
  -> build_graph(session)
  -> app.ainvoke(initial_state)
  -> supervisor(state)
  -> create_plan(request)
  -> generate(supervisor_prompt, request, Plan)
  -> Ollama
  -> Plan
  -> route(state)
  -> system(state) or file(state)
  -> run_worker(state, agent, choose_action)
  -> choose_action(instruction)
  -> generate(worker_prompt, instruction, ActionSchema)
  -> Ollama
  -> action
  -> execute(session, agent, action, request)
  -> permission check
  -> human approval
  -> session.call_tool(tool, arguments)
  -> MCP macOS server
  -> open_application / set_volume / list_workspace
  -> TextContent result
  -> run_worker
  -> route
  -> END
  -> main()
  -> terminal output
```

## 15. Function Error Propagation

| Function | Error Handling |
|---|---|
| `main` | catches graph invocation exceptions and prints `Request failed` |
| `supervisor` | currently propagates planning exceptions |
| `run_worker` | captures worker or gateway exceptions into `state["error"]` |
| `route` | stops graph routing whenever `state["error"]` is present |
| `generate` | propagates Ollama or Pydantic validation failures |
| `execute` | raises permission, denial, MCP, and runtime exceptions |
| `run_worker` | converts gateway exceptions into graph state |
| MCP tools | raise validation or subprocess exceptions |
| Voice `listen` | returns `""` for timeout or recognition failure |

## 16. Design Conventions

- LangGraph nodes communicate through `AgentState`.
- Agent instructions are converted to Pydantic actions before execution.
- `run_worker` is shared by system and file task execution.
- `execute` is the only gateway to MCP tool calls.
- MCP servers repeat validation for defense in depth.
- Ollama is external to LangGraph and is accessed only through `llm.generate`.
- Voice modules are separate entry points and are not connected to `app.ainvoke` today.
