# Obsidian Markdown to PDF

一个面向 Windows 和 Obsidian 的 Markdown 转 PDF 工具。它使用 Python 预处理 Markdown，再通过 Microsoft Edge 或 Google Chrome 打印为排版稳定的 A4 PDF。

## 功能

- 支持标题、列表、引用、链接、表格和代码块
- 支持中文字体与 A4 打印样式
- 支持网络图片、相对路径图片
- 支持 Obsidian 图片语法 `![[image.png]]`
- 支持 Obsidian 高亮语法 `==highlight==`
- 自动使用文件名补充缺失的一级标题
- 网络图片仅缓存到系统临时目录，完成后自动清理
- 等待浏览器完成大文件写入，并验证 PDF 文件头与文件大小稳定
- 默认保护已有 PDF，必须使用 `-Force` 才会覆盖

## 环境要求

- Windows 10 或 Windows 11
- Python 3
- Microsoft Edge 或 Google Chrome

首次执行时，如果缺少 Python-Markdown，PowerShell 脚本会自动安装。

## 快速开始

```powershell
git clone https://github.com/destineylu/obsidian-markdown-to-pdf.git
cd obsidian-markdown-to-pdf

.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md"
```

默认在 Markdown 文件同目录生成同名 PDF。

如果 PowerShell 阻止脚本执行，可使用：

```powershell
powershell -ExecutionPolicy Bypass -File .\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md"
```

## 常用参数

覆盖已有 PDF：

```powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md" -Force
```

指定输出位置：

```powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md" "D:\Exports\article.pdf"
```

转换后自动打开：

```powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md" -Force -Open
```

指定浏览器：

```powershell
.\Convert-MarkdownToPdf.ps1 "D:\Notes\article.md" -Browser "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

## 输出和图片规则

- 原 Markdown 不会被修改。
- 网络图片会临时下载，以提高嵌入 PDF 的成功率；不会写入 Obsidian Vault。
- 本地相对路径图片从 Markdown 文件所在目录解析。
- Obsidian 图片会先从当前目录和 Vault 根目录查找，再按文件名搜索。
- 图片没有固定数量上限，实际容量取决于内存、磁盘、图片大小和浏览器能力。
- 下载失败或找不到的图片会在 PDF 中显示提示文字。

## 已知边界

以下内容不会自动执行或渲染：

- Dataview、Tasks 等插件生成的动态视图
- 未预渲染的 Mermaid 或 Canvas 内容
- 视频、音频和嵌入式 PDF
- 需要登录、Cookie 或防盗链授权的远程图片

这类内容应先导出为普通 Markdown 或图片，再进行转换。

## 文件说明

- `Convert-MarkdownToPdf.ps1`：PowerShell 入口、参数检查和依赖安装
- `md_to_pdf.py`：Obsidian 语法处理、图片缓存、HTML/CSS 生成和浏览器打印
- `requirements.txt`：Python 依赖

## License

MIT
