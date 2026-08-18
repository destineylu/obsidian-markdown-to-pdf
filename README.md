# Obsidian Markdown to PDF

一个通用的 Markdown/Obsidian 转 PDF 工具：使用 Python 处理语法和图片，再调用本机 Chrome、Edge 或 Chromium 打印。无需 Node.js、Pandoc、LaTeX，也不依赖 Obsidian 插件。

## 适用场景

- 单篇 Markdown 转 PDF
- 整个文件夹批量转换并保留子目录结构
- Obsidian Vault 中带图片嵌入、Wiki 链接、高亮的笔记
- 含大量本地或远程图片的长文
- Windows、macOS、Linux 自动化工作流

## 主要能力

- 标准 Markdown：表格、脚注、任务列表、代码高亮、标题目录
- Obsidian：图片嵌入、Wiki 链接、高亮、Callout 基础降级、页面分隔
- 图片：本地相对路径、Vault 附件搜索、远程图片并发临时缓存
- PDF：A3/A4/A5/Letter/Legal/Tabloid、自定义页边距和 CSS
- 批量：文件、多文件、目录、递归目录，错误隔离及 JSON 报告
- 安全：默认清理 Markdown 中的脚本和危险 HTML；可显式关闭
- 配置：命令行或 YAML front matter
- 输出：PDF 完整性检查，可保留中间 HTML

图片没有人为设置数量上限；实际容量由图片总大小、内存、磁盘和浏览器能力决定。

## 安装

需要 Python 3.10+，以及 Chrome、Edge 或 Chromium 中任意一个。

### Windows 一键入口

~~~powershell
git clone https://github.com/destineylu/obsidian-markdown-to-pdf.git
cd obsidian-markdown-to-pdf
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md"
~~~

PowerShell 脚本会在首次运行时安装 Python 依赖。

### 跨平台 CLI

~~~bash
python -m pip install .
md2pdf article.md
~~~

也可直接运行：

~~~bash
python md_to_pdf.py article.md
~~~

## 常用命令

指定输出并覆盖：

~~~powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md" "D:\Exports\article.pdf" -Force
~~~

递归转换目录并保留结构：

~~~powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes" -Recursive -OutputDir "D:\Exports" -Force
~~~

转换多个文件、生成目录、严格检查图片：

~~~powershell
.\Convert-MarkdownToPdf.ps1 @("a.md", "b.md") -OutputDir ".\pdf" -Toc -StrictImages
~~~

自定义纸张、边距和 CSS：

~~~powershell
.\Convert-MarkdownToPdf.ps1 "article.md" -PageSize Letter -Margin "0.7in 0.65in" -Css ".\print.css"
~~~

Python CLI 的完整参数：

~~~text
md2pdf INPUT [INPUT ...]
  [-o FILE | --output-dir DIR] [-r]
  [--toc | --no-toc] [--css FILE]
  [--page-size A4] [--margin "18mm 17mm 20mm"]
  [--strict-images] [--keep-html] [--force]
  [--json] [--fail-fast]
~~~

## Front matter 配置

~~~yaml
---
title: 报告标题
author: 作者
lang: zh-CN
pdf:
  page_size: A4
  margin: 18mm 16mm 20mm
  toc: true
  css:
    - print.css
---
~~~

命令行参数优先于 front matter。完整示例见 [examples/front-matter.md](examples/front-matter.md)。

## 图片处理规则

- 原 Markdown 和 Vault 不会被修改。
- 网络图片默认下载到系统临时目录，转换完成后自动删除。
- 使用 --no-cache-remote-images 可让浏览器直接加载，不落地缓存文件。
- 本地相对图片从 Markdown 所在目录解析。
- Obsidian 附件依次从笔记目录、Vault 根目录、Vault 文件名索引查找。
- 普通模式中图片失败会警告并继续；--strict-images 会立即判定失败。
- 需要登录、Cookie、Referer 或一次性 URL 的图片可能无法下载。

## 安全边界

默认使用 HTML 白名单，Markdown 中的 script、事件处理器等不会执行。只有可信文档确实需要原始 HTML 时，才使用 --unsafe-html。

以下动态内容不会自动执行或渲染：

- Dataview、Tasks 等 Obsidian 插件生成视图
- Mermaid、PlantUML、Canvas（应先导出为图片）
- 视频、音频和嵌入式 PDF

Obsidian 的“上传插件”应保持开启，确保附件 URL 在剪藏阶段有效；不必启用“下载图片”类插件，因为本工具能在转换时临时缓存远程图片。

## 与类似项目的区别

本项目不追求覆盖 Pandoc 的全部格式，也不绑定 VS Code/Obsidian。它专注于“本机已有浏览器 + Markdown/Obsidian + 批量 PDF”的低依赖工作流。详细对比和取舍见 [docs/COMPARISON.md](docs/COMPARISON.md)。

## 开发与测试

~~~bash
python -m pip install -e ".[test]"
python -m pytest
~~~

CI 在 Windows、macOS、Linux 的 Python 3.11/3.12 上运行单元测试。

## License

MIT
