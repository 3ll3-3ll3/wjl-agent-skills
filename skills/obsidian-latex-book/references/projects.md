# 项目与更新约定

默认项目目录由用户指定；未指定时在当前工作目录的 `books/<主题短名>/` 创建。一个目录对应一本书，项目可以独立复制，不依赖技能目录中的运行时文件。

```text
book.json                  书名、作者、模板、编译引擎、外部源文件清单
structure.json             有序的章节清单及来源映射
notes/                     项目内的 Markdown 原始输入
assets/images/             按哈希命名的图片副本
assets/index.json           图片原路径、哈希、导入路径
chapters/                  Codex 整理后的 LaTeX 正文，允许手工修改
templates/                 每项目的排版入口模板
elegantbook.cls             固定的 ElegantBook 类文件
template-origin.json       上游版本、链接、哈希
editorial.md               来源、AI 补充、数学核对、未决事项
state.json                 上次正式输出时的输入/源码哈希
build/<构建编号>/           候选 PDF、日志、构建清单
output/book.pdf            最近核验通过的 PDF
output/versions/           历史 PDF 及对应源码 zip
```

`book.json.sources` 是额外 Markdown 文件的路径列表，绝对路径或相对项目根目录均可；`notes/` 内的 `.md` 自动包含。`vault_root` 可选，用于解析 Obsidian 附件与双链，不表示授权扫描或上传整个仓库。新项目默认 `template: elegantbook`、`template_file: templates/elegantbook.tex`、`engine: xelatex`。

`structure.json` 是数组，每项形如：
```json
{
  "id": "ch-limits",
  "title": "极限与连续",
  "file": "chapters/ch-limits.tex",
  "sources": [{"path": "notes/极限.md", "anchor": "#夹逼准则"}],
  "sections": [{"id": "sec-squeeze", "title": "夹逼准则"}]
}
```
数组顺序就是书中顺序。`file` 必须在项目内，扩展名为 `.tex`。章节文件包含自己的 `\chapter` 与 `\section`。`id` 使用 ASCII 小写短名（如 `ch-limits`、`sec-squeeze`），写入 `\label{sec:squeeze}`，标题重命名不改标签。不要把 `1.2.3` 写死到标题或文件标识；可把教材节号作为来源字段保存。

首次只有一个知识点时先用一章一节，后续按主题扩充。并非所有节都必须凑齐“定义/证明/例题/易错点”；按材料需要选择。临时课堂记录可放“补充记录”章，材料稳定后再调整展示顺序。

每次更新先比较 `scan` 的 added/changed/removed。`scan.json` 包含标题与原始链接列表，仅为检查清单，不是完整 Markdown AST。代码围栏、复杂嵌入、正文链接语义由 Codex 复核。只有 `publish` 才更新 `state.json`，未完成构建不会把变更误记成已处理。

同时保存内容与编译快照：正式输出的 zip 包含实际使用的章节、模板、类文件、图片、项目配置及可取得的原始 Markdown。外部源笔记以副本保存到快照的 `source-notes/`，路径映射另存。不要在 zip 中收录整个 Vault、学生作业目录或凭据。若要分享，先检查笔记和图片中是否有不应分享的学生个人信息；本地制作并不等于授权分享。
