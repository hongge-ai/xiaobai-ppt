# Xiaobai PPT: Turn your material into editable PowerPoint slides

[中文](./README_CN.md) | [Windows setup](./docs/windows-installation.md) | [First deck](./docs/getting-started.md) | [Troubleshooting](./docs/faq.md)

Choose an example, review an outline and preview slides in a local browser while your AI assistant builds the deck. Download the `.pptx` to change titles, move shapes and replace pictures in PowerPoint.

## First launch

1. [Download the ZIP](https://github.com/hongge-ai/xiaobai-ppt/archive/refs/heads/main.zip) and extract everything into a writable folder. On Windows, double-click `start.bat`. First launch needs internet access but no manual Python installation. On Linux, run `bash start.sh` in the extracted folder.
2. Open the home page’s AI assistant connection panel. Select only the client you want and review changes before confirming, or copy the settings manually. Reload or restart the client, send the verification prompt in a new conversation and explicitly refresh the panel. Image settings are separate.
3. Ask the assistant to list examples. MCP lets an assistant interact with the workbench. Full production also requires an agent that can read the skill, access local project files and run commands.

## Try a quarterly review

Choose a reporting example, add your notes and specify the audience and decision. After submission, **copy the relay prompt from the task page, paste it into your connected assistant and send it yourself**. The browser does not send it. Alternatively, start from the connected assistant without submitting twice.

Review and confirm the outline in the workbench, preview slides and download the PPTX. If interrupted, resume the same task ID. Files and exports stay on disk, but assistants and image providers may process material remotely and charge fees.

[Documentation and advanced topics](./docs/README.md) · [Product scope](./docs/project-positioning.md)

## Featured presentations

[![Pritzker Prize](./skills/ppt-master/scripts/workbench/static/examples/ppt169_pritzker_2026_quick/06.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_pritzker_2026_quick)

| Apollo | Goldberg Variations | The Night Shelf |
| --- | --- | --- |
| [![Apollo](./skills/ppt-master/scripts/workbench/static/examples/ppt169_apollo_photo_essay/05.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_apollo_photo_essay) | [![Goldberg Variations](./skills/ppt-master/scripts/workbench/static/examples/ppt169_goldberg_variations/01.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_goldberg_variations) | [![The Night Shelf](./skills/ppt-master/scripts/workbench/static/examples/ppt169_night_shelf_creative_pitch/01.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_night_shelf_creative_pitch) |

## Acknowledgments and license

Xiaobai PPT builds on Hugo He’s [ppt-master](https://github.com/hugohe3/ppt-master). We thank the upstream contributors for the editable PowerPoint export workflow. Both projects use the [MIT license](./LICENSE).
