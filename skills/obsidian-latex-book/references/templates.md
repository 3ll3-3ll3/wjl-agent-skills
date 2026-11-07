# 模板与编译

默认 ElegantBook。技能附带上游 v4.5 原始类文件，便于现有 TeX Live 环境复现；它不是声称最新版本。来源与 SHA-256 在 `assets/elegantbook/template-origin.json`，上游许可证说明在 `UPSTREAM-README.md`（LPPL 1.3c 或更高）。不要删除声明，不直接改上游 cls；自定义设置放模板/导言区。

官方参考：[GitHub](https://github.com/ElegantLaTeX/ElegantBook)、[CTAN](https://ctan.org/pkg/elegantbook)。升级模板时先查看官方版本兼容性，在项目副本编译验证后更新版本和哈希；不要因某台机器缺包直接升级全局 TeX Live。

`templates/elegantbook.tex` 是默认入口。脚本替换 `@@TITLE@@`、`@@AUTHOR@@`、`@@DATE@@`（自动转义）和 `@@CHAPTERS@@`（按 structure 输入文件）。模板保留 ElegantBook 的正文样式，封面、目录自动生成。默认中文字体使用 TeX Live 自带 Fandol，避免只在一台 Windows 上有效。已有项目如有自己的字体与设计优先沿用。

切换模板时复制一个新入口到 `templates/`，修改 `book.json.template` 和 `template_file`，必要时修改 `engine`（xelatex 或 lualatex）。入口仍须包含四个占位符。不要仅换 JSON 名字却仍加载原类；检查新模板实际 documentclass。书名与正文独立于排版模板。非 ElegantBook 模板使用专属定理环境时需明确映射；迁移前保留输出快照。

脚本职责限于项目初始化、变更清单、图片归档、编译与本地版本保存。Markdown 的语义整理由 Codex 按技能完成，不是脚本或正则伪装成 AI。脚本不调用任何外部 AI 服务，也不上传学生资料。

构建在独立 `build/<编号>/` 内生成 main.tex 和 PDF，cwd 为项目根；XeLaTeX/LuaLaTeX 连续运行三次以稳定目录与引用。若项目确实有参考文献，可设 `bibliography: "biber"`（默认 none），在首轮后运行 biber，再完成后两轮。复杂索引/glossary 工程需显式补充相应工具步骤，不声称已支持所有 LaTeX 构建系统。

使用 `-no-shell-escape -interaction=nonstopmode -halt-on-error -file-line-error`。不要为了笔记中陌生命令打开 shell-escape；这些参数也不是完整安全沙箱，不编译来源不明的任意 TeX。错误时保留构建日志，不覆盖 output。缺包/字体必须说明确切依赖；优先局部配置或合法的已安装字体，不能悄悄替换成不同模板。

发布前检查：最后一次 main.log 无 undefined references/citations、缺字、请求重跑引用提示；逐项查看 Overfull；渲染并视觉核对所有变更页。`publish --reviewed` 只记录 Codex 已做检查的事实，不能提前调用。发布时验证输入/源码与候选构建哈希一致，避免发布编译后被改过的内容。`output/book.pdf` 之外保留每次版本 PDF、源码包与 QA/构建记录。
