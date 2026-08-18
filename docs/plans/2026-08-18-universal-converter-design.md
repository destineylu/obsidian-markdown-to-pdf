# 通用 Markdown 转 PDF v0.2 设计

## 目标

把原来的 Windows 单文件脚本升级为跨平台、可批量、适合 Obsidian 和普通 Markdown 的独立 CLI，同时保留零 Node/Pandoc/LaTeX 的低依赖路径。

## 方案取舍

候选路线包括 Pandoc、Puppeteer/Node、编辑器插件和 Python + 系统浏览器。最终选择最后一种：它能复用用户已经安装的浏览器，独立于编辑器，并允许在 Python 层解决 Vault 附件、远程图片和安全过滤问题。

## 数据流

1. 发现文件或目录中的 Markdown。
2. 解析 YAML front matter。
3. 转换 Obsidian 语法并解析附件。
4. 校验本地图片；并发缓存远程图片到临时目录。
5. Markdown 转 HTML，默认执行 HTML 白名单过滤。
6. 合并内置样式、front matter CSS 和命令行 CSS。
7. 调用本机 Chrome/Edge/Chromium 输出 PDF。
8. 轮询并校验 PDF 文件头和大小稳定。
9. 批量模式记录单文件错误并继续，最后返回非零退出码。

## 兼容与失败策略

- 单文件默认输出同目录同名 PDF，兼容旧用法。
- 默认不覆盖已有文件。
- 图片异常默认告警；严格模式中失败。
- 动态插件内容不执行，避免引入编辑器运行时。
- 原始 HTML 默认清理，可信输入可显式放开。
