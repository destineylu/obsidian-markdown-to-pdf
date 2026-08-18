# 与 GitHub 类似项目的对比

调研日期：2026-08-18。对比基于各项目公开 README 和仓库定位。

| 项目 | 技术路线 | 强项 | 对本项目的启发 | 不直接采用的原因 |
|---|---|---|---|---|
| [jgm/pandoc](https://github.com/jgm/pandoc) | 通用文档 AST + 多后端 | 输入输出格式最广，学术生态成熟 | 配置与内容分离、通用 CLI | PDF 通常还需 LaTeX/引擎；Obsidian 语法和附件解析需额外组合 |
| [simonhaenisch/md-to-pdf](https://github.com/simonhaenisch/md-to-pdf) | Marked + Puppeteer | 批量、watch、CSS、front matter、页眉页脚、程序 API | 批量输入、CSS、front matter、浏览器打印 | Node/Puppeteer 依赖较重，通常管理自己的 Chromium，不专注 Obsidian Vault |
| [yzane/vscode-markdown-pdf](https://github.com/yzane/vscode-markdown-pdf) | VS Code 扩展 + Chromium | PDF/HTML/PNG/JPEG、Mermaid、KaTeX、PlantUML | 安全过滤、浏览器自动发现、丰富扩展语法 | 绑定 VS Code，难作为独立批处理命令使用 |
| [l1xnan/obsidian-better-export-pdf](https://github.com/l1xnan/obsidian-better-export-pdf) | Obsidian 插件 | 预览、书签、内部链接、多文件/文件夹导出 | 目录、批量、元数据、内部链接 | 必须打开 Obsidian，不适合服务器或独立自动化 |
| 本项目 | Python + 本机 Chrome/Edge/Chromium | 低依赖、Obsidian 附件、远程图片临时缓存、跨平台批量 | 综合上述项目最通用的能力 | 暂不内置 Mermaid/PlantUML，也不是多格式转换器 |

## 设计结论

本项目选择“Python 预处理 + 本机浏览器打印”：

1. 不捆绑 Chromium，安装体积小，直接复用系统 Chrome/Edge/Chromium。
2. 不要求 Pandoc、LaTeX、Node.js 或正在运行的 Obsidian。
3. 在 Markdown 转 HTML 前解析 Obsidian 附件，适合 Vault 和网页剪藏文章。
4. 远程图片只缓存到临时目录，既提高 PDF 成功率，也不污染 Vault。
5. 默认过滤不可信 HTML，自动化处理剪藏内容时风险更可控。
6. 目录输入保留相对路径，批量转换可重复执行。

## 功能边界

第一阶段不内置 Mermaid、PlantUML、Dataview 和 Canvas 渲染。这些能力需要 JavaScript、Java 或 Obsidian 运行时，会明显扩大安装和安全边界。推荐在上游把动态内容导出为普通图片，再交给本工具。
