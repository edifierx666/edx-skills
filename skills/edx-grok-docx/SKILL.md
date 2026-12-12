---
name: edx-grok-docx
description: "Create, inspect or edit Word documents and templates (.docx, .dotx), including formatting, tracked changes and comments. Use for Word artifacts, not generic reports or code documentation."
---

# Word 文档与模板

按用户指定的交付物选择工作流。只读提取不修改文件。模板填充保留原有样式、页眉页脚、媒体与分节，输出到新文件。下列脚本均相对于技能目录，输入输出使用任务工作目录。

| 任务 | 读取与执行 |
|---|---|
| 读内容 | 普通文档可用 `pandoc --track-changes=all`。文档或模板也可用 `python scripts/inspect_doc.py input.dotx --text --sections` |
| 使用指定模板或替换内容 | 按[模板编辑](editing.md)检查、替换和打包。保留模板选 `.dotx`，交付普通文档选 `.docx`，打包时同步包内类型 |
| 从零创建 | 只在新建时读[排版与创建示例](references/creating.md)，包含版心、表格、列表、图片和页眉页脚 |
| 批注、生成修订、复杂结构编辑 | 按需读[文档结构与修订](references/xml.md)，保留不相关格式和已有修订 |
| 接受全部修订 | 只在明确要求时执行 `python scripts/accept_changes.py input.docx accepted.docx`。脚本使用独立配置，核验修订标记后再发布 |
| 旧式文档转换 | `python scripts/convert_doc.py legacy.doc --to docx`。含宏模板需单独确认保留方式，不能直接换扩展名 |

## 验证与依赖

- 解包和校验需要 Python、`defusedxml` 和 `lxml`。用 `python scripts/office/validate.py output.docx` 验证新建文件。修改现有文档时加 `--original input.dotx` 或相应源文件。
- 对生成或修改的文件重新打开，核对目标段落、模板类型、保留的样式及未替换的占位符。接受修订时同时核对新增内容保留、删除内容消失。
- 转换与修订处理需 LibreOffice。可视检查使用 `python scripts/render_doc.py output.docx`，逐页图使用 `python scripts/convert_doc.py output.docx --to images`。需要 Pillow 和 Poppler 或 `pypdfium2`。
- 缺少依赖、超时、核验失败或未能渲染时，明确说明影响与未验项。不要以文件存在作为已完成的证据。
