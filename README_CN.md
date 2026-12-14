# 小白 PPT：把手头的资料做成可编辑的 PowerPoint

[English](./README.md) | [Windows 安装](./docs/zh/windows-installation.md) | [第一份 PPT](./docs/zh/getting-started.md) | [常见问题](./docs/zh/faq.md)

你在本机浏览器里选示例、改大纲、看预览，自己的 AI 助手负责制作。下载 `.pptx` 后，还能在 PowerPoint 里改标题、移动形状、替换图片。

## 第一次打开

1. [下载 ZIP](https://github.com/hongge-ai/xiaobai-ppt/archive/refs/heads/main.zip)，全部解压到可写文件夹。Windows 双击 `start.bat`，首次联网自动准备环境，不用手动装 Python。Linux 可在解压目录运行 `bash start.sh`。
2. 打开工作台首页的 **连接 AI 助手**，只选择想接入的客户端，核对并确认配置，或按提示手动复制。重启或重载客户端，在新对话中发送验证提示，再回首页点「重新检测」刷新状态。AI 配图设置是单独的选项。
3. 请助手列出示例。MCP 是助手访问工作台的接口；只会调用 MCP 工具不代表能制作整份 PPT。完整制作还需要助手能读取技能、读写本地项目并运行命令。

## 试做一次季度汇报

选一个汇报示例，填写「给部门负责人讲清本季度进展和下季风险」并附上资料。提交后，**手动复制任务页的接力口令，粘贴到已连接的助手对话中并发送**。网页不会替你发送。也可以直接让已连接的助手发起任务，无需重复提交。

回工作台提出大纲修改意见，确认后逐页预览，完成后下载 PPTX。中断时回到原任务，用相同编号继续。项目和导出保存在本机，助手或配图服务可能向外部发送内容并收费。

[中文文档与进阶资料](./docs/zh/README.md) · [产品定位](./docs/zh/project-positioning.md)

## 精选成片预览

[![普利兹克建筑奖 · 建筑特写](./skills/ppt-master/scripts/workbench/static/examples/ppt169_pritzker_2026_quick/06.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_pritzker_2026_quick)

| 阿波罗登月 | 哥德堡变奏曲 | The Night Shelf |
| --- | --- | --- |
| [![阿波罗登月 · 纪实摄影](./skills/ppt-master/scripts/workbench/static/examples/ppt169_apollo_photo_essay/05.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_apollo_photo_essay) | [![哥德堡变奏曲 · 古典音乐](./skills/ppt-master/scripts/workbench/static/examples/ppt169_goldberg_variations/01.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_goldberg_variations) | [![The Night Shelf · 品牌提案](./skills/ppt-master/scripts/workbench/static/examples/ppt169_night_shelf_creative_pitch/01.webp)](https://hugohe3.github.io/ppt-master-examples/viewer.html?project=ppt169_night_shelf_creative_pitch) |

## 致谢与开源协议

小白 PPT 基于 Hugo He 的 [ppt-master](https://github.com/hugohe3/ppt-master) 开发。感谢上游贡献者提供可生成原生可编辑 PowerPoint 文件的工作流程。两个项目均采用 [MIT 许可证](./LICENSE)。
