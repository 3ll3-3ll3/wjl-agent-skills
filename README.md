# WJL Agent Skills

这是我的 Codex / Agent Skills 统一仓库，采用“单仓多 Skill”的方式管理：一个仓库下放置多个相对独立的 Skill，每个 Skill 保留自己的 `SKILL.md`、脚本、参考资料、资源、测试和局部文档。

## 仓库结构

```text
wjl-agent-skills/
├── skills/
│   ├── content-creation/
│   │   ├── humanizer-zh/
│   │   ├── content-research-writer/
│   │   ├── hot-topics/
│   │   ├── content-calendar-sms/
│   │   └── social-media-generator/
│   ├── loveav/
│   ├── obsidian-latex-book/
│   ├── grad-application-filler/
│   ├── university-form-ppt-skill/
│   ├── baoyan-advisor-outreach/
│   └── wechat-tutoring-filter/
├── AGENTS.md
└── README.md
```

`skills/` 下既可以直接放独立 Skill，也可以先按主题建立分类目录；`skills/content-creation/` 专门收纳自媒体与内容创作相关 Skill。

`skills/loveav/tools/tg-exporter/` 是 LoveAV 的完整本地 Telegram 助手源码。从内嵌 v0.3.3 起，它随 LoveAV 在本仓库维护和构建；原独立 TG Exporter 仓库及其历史 Tag/Release 保持不变。

## 管理约定

- 新的个人 Skill 默认添加到 `skills/<skill-name>/`；同一主题形成多个 Skill 时，可统一归入 `skills/<category>/<skill-name>/`，不再为每个 Skill 单独创建仓库。
- 每个 Skill 必须保留自己的 `SKILL.md`，并把只属于该 Skill 的脚本、参考资料、资源、测试和文档放在其目录内。
- 只有两个或更多 Skill 确实复用同一套实现时，才考虑抽取到 `shared/`。
- 不提交运行时私有数据、凭据、令牌、会话、浏览器资料、本地数据库、Telegram 导出或用户生成记录；若某个 Skill 经用户明确要求版本化维护非秘密、结构化业务状态，则只能保存最小必要字段，且不得包含认证信息、完整私人正文或原始附件。
- 某个 Skill 只有在确实需要独立发布、问题跟踪、分发或单独维护生命周期时，才考虑重新拆成独立仓库。

## 语言规范

本仓库以后统一采用 **简体中文主体**。

所有 `SKILL.md`、`README.md`、`AGENTS.md`、`references/`、`docs/` 等说明文档，标题、章节、工作流、业务规则、异常处理、禁止事项、验收标准和示例说明都使用中文。

只有以下机器或代码相关内容保留原始英文：

- Skill 名、工具名、函数名、变量名；
- 文件名、路径、命令和参数；
- JSON/API 字段、固定配置键、URL；
- 代码、正则、占位符；
- Codex、GitHub、Telegram、Google Drive、PPTX、JSON、CSV 等产品或技术名称。

不再维护英文版 README，也不再采用“英文骨架 + 中文规则”的写法。除必要技术标识外，正文全部写中文。

## 第三方上游 Skills

以下 Skill 来自公开第三方仓库。为保持上游行为与后续同步能力，主体文件按上游原样镜像；每个目录中的 `UPSTREAM.md` 记录来源、固定 commit 与许可证信息。

- `skills/content-creation/humanizer-zh`：中文文本去模板化、去空话与自然化润色。
- `skills/content-creation/content-research-writer`：研究、引用、提纲、Hook 与协作式写作。
- `skills/content-creation/hot-topics`：聚合微博、知乎、百度、抖音、今日头条、B站等中文平台热点。
- `skills/content-creation/content-calendar-sms`：周/月社媒内容日历与发布节奏规划。
- `skills/content-creation/social-media-generator`：面向 Twitter/X、Instagram、LinkedIn、Facebook 的平台化内容生成。
- `skills/geo-sleuth`：图像地理定位与拍摄时间推断，完整镜像 Oldcircle 的上游 Skill，含地区数据库、分析脚本和测试。

## 当前 Skills

- [`skills/geo-sleuth`](skills/geo-sleuth/SKILL.md)：照片地理位置推断、线索验证、区域候选排序与时间判断；第三方原样镜像。

- [`skills/obsidian-latex-book`](skills/obsidian-latex-book/SKILL.md)：将 Obsidian / Markdown、图片与知识点整理为 LaTeX 教学书籍；默认 ElegantBook，支持独立项目、增量更新、模板切换和 PDF 历史版本。

- `skills/loveav`
- `skills/grad-application-filler`
- `skills/university-form-ppt-skill`
- `skills/baoyan-advisor-outreach`
- [`skills/wechat-tutoring-filter`](skills/wechat-tutoring-filter/SKILL.md)：本地微信家教筛选、发送人及历史更新复核、姑苏区地址核实与天赐庄距离排序。

本仓库是这些 Skills 的主要源码真源。以后新增 Skill 也默认直接进入本仓库。
