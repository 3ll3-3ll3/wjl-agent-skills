---
name: obsidian-latex-book
description: 将 Obsidian 或网页编辑器导出的 Markdown、知识点提纲和图片整理成可持续更新的 LaTeX 教学书籍并编译 PDF；默认 ElegantBook，支持每项目更换模板。用于新建一本讲义、增补已有章节、把零散数学笔记扩成讲解、更新同一本 PDF。
---

# Obsidian → LaTeX 教学书籍

一个项目对应一本书，用户持续提供 Markdown、知识点名、公式和图片，Codex 负责理解、整理、校核、排版和编译。默认中文、ElegantBook、XeLaTeX。输入可来自 Obsidian，也可来自网页 Markdown 编辑器导出；此 Skill 不要求安装 Obsidian 插件，也不冒充一个自动监听网页的应用。

## 开始与续写

- 先找用户指定项目的 `book.json`、`structure.json`、`state.json` 和 `editorial.md`。续写沿用项目，不另建一本、不重置模板和章节标识。多个候选项目且无法判断时再问。
- 新建项目用 `python <本技能目录>/scripts/book.py init <项目目录> --title "书名"`。默认作者留空，不猜身份。标题未给时可据主题暂定。目录为空才初始化。
- 读取 [项目与更新约定](references/projects.md)。用户已有命名、章节规则优先；否则以知识主题组织章、知识点组织节，显示编号由 LaTeX 自动产生，稳定 ID 独立于编号和标题。
- 运行 `scan`，对照 `state.json` 找变更。默认只扫描项目 `notes/`；外部文件须在 `book.json.sources` 中逐个指定。不要递归读取整个私人 Vault。

## 从简记到成书

读取 [笔记转换与教学写作](references/authoring.md)，再处理正文。AI 的工作不是仅做 Markdown 语法替换：根据关键点组织定义、适用条件、必要推导、例题与常见误区，但不凭空补出用户没提供的学生表现、原题条件或图片文字。

1. 检查笔记、双链、嵌入图片和公式，打开图片实际查看。缺图、重名链接、无法辨识内容记入 `editorial.md`，不能默默丢弃。
2. 在 `structure.json` 登记稳定章节 ID、标题、源文件/标题或块 ID、TeX 路径。一个源笔记可对应多节，多源也可合成一节。新章节按现有顺序插入，未变章节不无故重写。
3. 编写或增量修改 `chapters/*.tex`。把 AI 补充的讲解、推导检查、未决事项和来源关联写入 `editorial.md`；正文可用“补充例题”等自然标识，不必到处显示内部处理信息。
4. 图片用 `asset` 导入 `assets/images/`，按内容哈希命名；原图不改动。原图更新后重新导入并更新 TeX 引用，不能只改输入哈希却继续使用旧副本。TeX 引用本地副本，图片与原笔记路径映射保留在 `assets/index.json`。不使用远程图像 URL 作为最终 PDF 依赖。
5. 用户手改的 TeX 视为有效编辑，更新前读取并合并。源笔记改名按哈希和标题映射追踪；源笔记删除只标记孤立章节，不自动删除成书内容。

## 模板、编译、交付

读取 [模板与编译](references/templates.md)。默认附带固定版本的原版 ElegantBook 类文件及上游声明；不静默升级全局 TeX Live。每本书在 `book.json` 中独立选择模板，内容尽量使用标准 LaTeX 结构以便迁移。

```text
python <技能>/scripts/book.py scan <项目>
python <技能>/scripts/book.py asset <项目> <图片文件>
python <技能>/scripts/book.py build <项目>
```

`build` 仅生成候选 PDF。查看日志中的错误、未定义引用、缺字和溢出；用 Poppler 渲染封面、目录及所有新增/变更页面检查图片清晰度、公式、换页、裁切和页眉。首次成书逐页查看。可使用可用的 PDF skill；没有该 skill 时仍须完成渲染核对。

修复后重编译并再看变更页；普通排版问题自主修复。最多三轮仍无进展时保留旧版、交付源码并说明具体阻碍，不无限重试或把旧 PDF 当作新成果。数学疑问能独立验证则先验证，不能确认则标记待确认，不伪称定稿。

视觉检查通过后执行 `publish <项目> --reviewed`，原子替换 `output/book.pdf`，保留带时间戳的版本、对应源码快照和构建记录。这里 publish 仅表示保存本地版本，不发送、不上传。构建失败不替换已有成书。

最终给出 PDF 和项目目录链接，简述新增/修改章节、补充讲解、尚待确认内容。用户说“继续更新这本书”时读取项目文件继续。除非用户明确要求，不开发网页应用、不修改 Obsidian 配置、不分发给学生。
