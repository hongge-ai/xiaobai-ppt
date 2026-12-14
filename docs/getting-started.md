# Make your first deck

[English](./getting-started.md) | [Chinese](./zh/getting-started.md)

## Open the workbench and connect an assistant

On Windows, follow the [double-click guide](./windows-installation.md). On Linux, run `bash start.sh` in the extracted folder. The same generic script is available on macOS without dedicated platform support.

Install and sign in to your assistant. On the workbench home page, open the **AI assistant connection** panel. Select only the client you want, review the proposed changes and confirm. If automatic setup is unavailable, copy the MCP settings manually. Choose `stdio` for local command clients or Streamable HTTP for clients connecting to a running workbench (include `/mcp`). One transport is enough.

Restart or reload the client, send the panel’s verification prompt to list recent tasks in a new conversation, then **refresh the connection panel explicitly**. A successful list confirms tool access only. To produce slides, the agent also needs to read the bundled skill, read and write project files and execute commands. **Image settings** configure image services separately.

## Start from an example

1. Choose an example, attach material you can share and try: “Make five onboarding slides about leave requests and two common mistakes. Ask me about missing policies first.”
2. Submit and note the task ID. **Copy the relay prompt, paste it into your connected assistant and send it.** Copying does not send it. If the assistant started the task instead, follow its task link without submitting again.
3. Check questions and the outline on the task page. Try asking for the approver on the first slide. Review revisions before confirming to start production.
4. Preview each slide and check names, figures and images. Download the completed `.pptx`, edit a title in PowerPoint and save a copy.

If interrupted, [resume the original task](./faq.md). See [advanced topics](./README.md) for templates, animation and narration.
