# Local Workbench MCP server

The Workbench task page provides a relay prompt and two configuration snippets
with the checkout path and current port filled in. Paste the prompt into a
connected assistant to claim a browser-created task. To start from the
assistant, call `workbench_status` with `open_browser: true` or browse
`list_examples` and submit a topic with `create_task`.

## Connect a client

In the examples below, replace `/absolute/path/to/xiaobai-ppt` with the
checkout and `7070` with the port shown in the Workbench. The stdio adapter
checks the repository's daemon and starts it when needed. HTTP clients
connect to an already running Workbench.

**Codex** accepts the following TOML in its MCP configuration.

```toml
[mcp_servers.xiaobai-ppt]
command = "uv"
args = ["--directory", "/absolute/path/to/xiaobai-ppt", "run", "python", "skills/ppt-master/scripts/mcp_server.py"]
```

For Streamable HTTP use the following entry instead.

```toml
[mcp_servers.xiaobai-ppt]
url = "http://127.0.0.1:7070/mcp"
```

**Claude Code** accepts either registration command.

```sh
claude mcp add --transport http xiaobai-ppt http://127.0.0.1:7070/mcp
claude mcp add --transport stdio xiaobai-ppt -- uv --directory "/absolute/path/to/xiaobai-ppt" run python skills/ppt-master/scripts/mcp_server.py
```

**AGY, Trae, Qoder and WorkBuddy** can use the local command in their MCP
server settings. For editors accepting a server map, copy the following JSON.
In a form-based editor enter the name, command and each argument separately.
Use the same fields in MCP-enabled editions of the Doubao workspace.

```json
{
  "mcpServers": {
    "xiaobai-ppt": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/xiaobai-ppt", "run", "python", "skills/ppt-master/scripts/mcp_server.py"]
    }
  }
}
```

| Client | Where to enter the server map |
|---|---|
| AGY | Use the workspace `.agents/mcp_config.json`. [Antigravity MCP settings](https://antigravity.google/docs/ide-mcp/) |
| Trae | Add a custom server in the MCP settings and use the stdio configuration above. |
| Qoder | Open Connectors, choose Add Connector, then paste the JSON in the custom MCP editor. [Qoder connectors](https://docs.qoder.com/qoder/connectors) |
| WorkBuddy | Use the project-level `.workbuddy/mcp.json` or the MCP server configuration editor. [WorkBuddy MCP guide](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/MCP-Guide) |

Where the client offers a Streamable HTTP transport, set its endpoint to
`http://127.0.0.1:7070/mcp`. Reconnect and request `tools/list` to verify
discovery.

## Protocol

Both transports use JSON-RPC 2.0. Start with `initialize` (supported
versions `2025-03-26` and `2024-11-05`) followed by the
`notifications/initialized` notification. The server supports `ping`,
`tools/list` and `tools/call`. Tool results carry JSON as a text content
item. A tool execution error sets `isError`; malformed messages and unknown
methods return JSON-RPC errors.

Stdio uses one UTF-8 message per line. The adapter sends requests to the same
dispatcher as HTTP clients and keeps its session across lines. On HTTP, POST
JSON to `/mcp`, accept JSON and event streams, and retain the
`Mcp-Session-Id` response header from initialization for subsequent calls.
Notifications receive HTTP 202 with an empty body. GET returns 405. Both
Host and Origin are checked by the Workbench. See the
[MCP transport specification](https://modelcontextprotocol.io/specification/2025-03-26/basic/transports).

## Tools

| Tool | Inputs and result |
|---|---|
| `workbench_status` | Optional `open_browser`. Returns service URLs, active port, repository root and task count. |
| `list_examples` | Returns example IDs, titles, styles, canvas formats, page counts and preview URLs. |
| `list_tasks` | Lists recent tasks and their runtime summaries. |
| `create_task` | Takes `example_id`, `topic`, optional `display_title`, `params` and `submit` (default true). For upload-only work, create a draft with an empty topic and finish submission in the browser. |
| `get_task` | Takes `task_id`. Returns task metadata, progress, outline, inbox and exports. |
| `claim_task` | Takes `task_id`. Binds a submitted task to the session and returns its project directory and task URL. Repeat with the same session to retrieve the binding. |
| `submit_outline` | Takes `task_id` and `markdown`. Publishes a draft or revision and returns its review URL. |
| `get_outline_status` | Takes `task_id`. Returns markdown, review status and pending revision comments. Wait for confirmation before producing slides. |
| `report_progress` | Takes `task_id` and a `stage`, `done` count or human-readable `message`. Optional `total` and `unit` describe the count. |
| `ask_user` | Takes `task_id` and `question`. Returns a blocking inbox request ID and task URL. Read the response through `get_task` before continuing. |
| `get_exports` | Takes `task_id`. Returns PPTX download and preview links. |
| `finish_task` | Takes `task_id` in the session that claimed it. Set `status` to `done` (default) or `failed`. Optional `summary` adds a run note. Optional `error` records the failure message when status is `failed`. Releases the lease and returns `runtime` and `exports`. |

While waiting on a review, poll the task or outline within the runtime lease
interval (60 seconds). If the task becomes interrupted, call `claim_task`
again to resume the existing project.

Use the project path returned by the claim for the existing Generate workflow.
Project file locations, outline confirmation and delivery follow the
[Workbench contract](workbench.md).

## Material handoff and recovery

`claim_task` returns `uploads_dir`, `sources_dir`, `materials` and
`material_instructions`. Each submitted file carries its name, size, absolute
path and status. Pass only `staged` paths to `project_manager.py import-sources
<project_dir> <paths...> --copy`. Repeat the claim after a partial import.
Reuse `imported` files and check conversion results; matching names and sizes
indicate presence, not successful conversion. For `missing` entries (null path),
check renamed sources or ask the user before proceeding.

`finish_task` with `done` requires a confirmed, unchanged outline and a readable
PPTX in `exports/` produced after confirmation with the confirmed slide count.
When SVG pages or a quality report exist, run the final canonical quality check
with `--json` and export afterwards. The report must pass the exporter's gate
for the current pages.

Generate projects also require [visual review](../../workflows/stages/visual-review.md)
of every rendered page before export. Any of `design_spec.md`,
`example_reference.json` or `template_install.json` identifies such a project;
omitting the design spec does not exempt a curated example. `finish_task` checks
[current page evidence](svg-pipeline.md#visual_reviewpy) and rejects missing
pages, stale renders, unresolved findings or a PPTX older than the reviews.
After repairs, repeat the final check, render and inspect affected pages again,
update their `.review/<stem>.json` reports, then re-export before retrying.

Rejection keeps the run open for repair and retry;
`failed` does not require a deliverable. Cancelled tasks cannot be reclaimed
or updated. Completed task views omit invalid or stale exports.

After a daemon restart, stdio renews its session on an explicit expired-session
response. It does not replay writes after an uncertain connection failure:
inspect `list_tasks` or `get_task` before retrying. A new session does not
inherit claims; reclaim interrupted work when its lease expires. Workbench
records initialization time, client name and tool activity in memory; this is
recent activity, not proof of a live connection.
