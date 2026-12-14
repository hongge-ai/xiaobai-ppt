# Windows: Launch Xiaobai PPT

[English](./windows-installation.md) | [Chinese](./zh/windows-installation.md)

## First run

1. [Download the full ZIP](https://github.com/hongge-ai/xiaobai-ppt/archive/refs/heads/main.zip). Right-click it and choose **Extract All** into a writable folder you plan to keep. Do not run inside the archive.
2. Find the folder containing `start.bat`, `scripts` and `skills`. Double-click **`start.bat`**. Stay online while the launcher obtains uv as needed and prepares Python and a project-specific `.venv`. You do not need to install Python, Git or Node.js manually.
3. Success means the local workbench home page opens. If not, paste the workbench address printed in the launch window into your browser, not the tool endpoint ending in `/mcp`. Use the same `start.bat` next time.
4. Open the AI assistant connection panel and follow [First deck](./getting-started.md). Starting the workbench does not install or sign in to an assistant.

## Stop, repair or switch installations

Wait for active tasks to finish. Before moving an installation, restore the selected assistant backups in the workbench and back up `projects` and local settings. In the extracted directory run `start.bat -Stop` to stop the server. Use `start.bat -Repair` to reinstall dependencies and open the workbench, or `start.bat -Unregister` to release the checkout registration without deleting files. For an update, extract the new version separately, transfer projects but not `.venv`, start it and reconnect the assistant. For npm installations use the [CLI maintenance commands](../packages/xiaobai-ppt-cli/README.md).

## If launch fails

- **Download failed:** check connectivity, proxy and free space, then retry in the same folder. If scripts are restricted, consult your administrator rather than disabling protection.
- **Another installation or version detected:** use the original installation shown. Let active jobs finish, explicitly stop the old service as prompted and restart. Closing a tab does not stop the service.
- **Still stuck:** keep the error message and check logs under `projects/.workbench/`. Redact keys, private paths and source material before asking for help. Back up `projects/` and local configuration before repairs; do not delete the installation to troubleshoot.

[Connection, relay and recovery](./faq.md)
