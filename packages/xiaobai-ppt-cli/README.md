# xiaobai-ppt

Zero-dependency Node.js launcher (Node 18+). These commands refer to a published package; for a source checkout, replace `npx -y xiaobai-ppt` with `node packages/xiaobai-ppt-cli/bin/xiaobai-ppt.mjs`.

```bash
npx -y xiaobai-ppt init       # Install uv if necessary, sync dependencies, open Workbench
npx -y xiaobai-ppt start      # Reuse the local installation without downloading code
npx -y xiaobai-ppt status     # Show project location and running version
npx -y xiaobai-ppt stop       # Stop the verified local service
```

`start.bat`, `bash start.sh` and the CLI share `~/.xiaobai-ppt/installation.json`. The first launch registers a checkout or uses the existing `~/.xiaobai-ppt/app`. Use `XIAOBAI_PPT_HOME` consistently across launchers for a different location (`--dir` overrides this for one CLI invocation). Existing checkouts keep their projects in place. To avoid splitting projects a second checkout will not start under the same registration.

Without Git, installation downloads the official tarball with `curl` and unpacks it with `tar`. Use `init --source <local-directory-or-HTTPS-tar.gz>` for an alternative trusted source. `--core` omits optional dependency groups; `--no-browser` only prints the URL.

## Connect an assistant

Startup never edits client settings. Choose a client in Workbench or run `clients`, `configure <id>` and, when needed, `restore <id>`. For manual stdio MCP configuration:

```json
{
  "mcpServers": {
    "xiaobai-ppt": {
      "command": "npx",
      "args": ["-y", "xiaobai-ppt", "mcp"]
    }
  }
}
```

## Maintenance

Save work and run `stop` before maintenance or when the running version differs from the installed version. In a checkout use `start.bat -Stop` or `bash start.sh --stop`.

- `update` fast-forwards Git installs or refreshes managed files. For a custom local source repeat `--source` when updating. Update externally unpacked checkouts in place.
- `repair` reinstalls Python dependencies. Checkout equivalents: `start.bat -Repair` and `bash start.sh --repair`.
- `uninstall` moves the managed app, projects and settings together into a dated archive. `init` restores it. For external checkouts only the registration is removed. Client settings remain untouched; use `restore <id>` before uninstalling to undo a selected integration.
