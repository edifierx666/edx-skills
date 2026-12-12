---
name: edx-grok-pptx
description: "Create, edit, inspect or combine PowerPoint decks and .pptx templates. Use when presentation content, slide layouts or a deck file are the task."
---

# PowerPoint 演示文稿

根据用户目标选择流程。下列脚本相对于技能目录，输出使用独立的任务工作目录。先确认所需工具可用，保留输入原件。

- **只读分析**　用 `python -m markitdown input.pptx` 提取文本，或用 `python scripts/thumbnail.py input.pptx` 看版式。需要结构时先解包，再运行 `python scripts/inspect_slide.py unpacked/ --summary --theme --media`。
- **修改现有演示稿、套用指定模板**　读[编辑流程](editing.md)，保留与本次修改无关的主题、版式、图像和备注。
- **新建演示稿**　读[创建流程](creating.md)，包括模板搜索、图片等比例缩放、图表和版面示例。中文或英文关键词均可检索。默认排除已知缺素材的模板，必要时用 `--include-reference` 查看设计参考及缺失项。
- 只把已有演示稿用作素材时，照用户要求处理。提到文件名不代表授权重做整份演示稿。

## 检查内容和版面

对新建或修改的文件核对页数、顺序、图表数值、图片、字体及占位文字。编辑时先检查解包目录，再打包。只读分析不要执行修复命令。

```bash
python scripts/office/unpack.py input.pptx unpacked/
python scripts/check_overlaps.py unpacked/
python scripts/office/pack.py unpacked/ output.pptx --original input.pptx
python scripts/detect_fonts.py output.pptx
python -m markitdown output.pptx
```

重叠检查退出码 `0` 表示检查范围内未发现问题，`1` 表示需要复核重叠或越界，`2` 表示输入错误或检查失败。单页缺少尺寸时不能判断越界。可在副本上用 `--fix` 尝试文字自适应，它无法消除几何重叠。修改后重新检查，并对照渲染图判断。

## 渲染与复核

```bash
python scripts/render_slides.py output.pptx --outdir slides --dpi 150 --cols 3
```

输出为逐页 JPEG 和总览图 `contact-sheet.jpg`。检查裁切、文字溢出、遮挡、图片比例、留白、可读性、模板残留和跨页一致性。按实际发现修正并复查受影响页，无需为了通过流程而虚构问题或制造无关改动。

## 依赖

- 编辑与校验需要 Python、`defusedxml`、`lxml`。文本提取用 `markitdown[pptx]`，字体检测用 `fc-list`。
- 渲染需要 LibreOffice、Pillow，以及 Poppler 或 `pypdfium2`。缺依赖时说明不能验证的范围。
- 新建需在任务目录可解析 `pptxgenjs`。按选中模板的实际导入补齐其他依赖，避免默认全局安装。
