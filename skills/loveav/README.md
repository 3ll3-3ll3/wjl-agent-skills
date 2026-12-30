# LoveAV

这是面向桌面 Codex 及其他兼容 AI 工具的本地优先可复用 Skill。Skill 是产品主体；本目录默认不保存 Telegram 原文、数据库、Token、Session 或浏览器资料。

## 唯一源码仓库

本 Skill 的 GitHub 主源码仓库是 [`3ll3-3ll3/wjl-agent-skills`](https://github.com/3ll3-3ll3/wjl-agent-skills)。`loveav/` 是其中的 Skill 目录；后续版本以该 monorepo 为准，不再使用旧的独立 `loveav` 仓库作为发布真源。

## 使用

1. 将整个 `loveav` 文件夹作为 Skill 安装或上传。
2. 在对话中使用 `$loveav`，上传 Telegram Desktop 的 HTML/JSON、TXT/CSV/MD/LOG，或直接粘贴文本。
3. 说明要运行的工具、时间范围、是否排除 MissAV 主体库已有记录和需要的输出。默认只做本地或对话内解析，不连接 Telegram。
4. 预览完成后，只确认你要长期保留的 MissAV 结果；它们合并进唯一 `missav-library.csv`，未选择的候选不会进入主体库。

Twitter 和海角默认静默。没有明确点名时，即使说“全部功能”或“全部未读”，LoveAV 也不会读取、处理或标记这两个功能的消息；明确说“运行推特”或“包括海角”时仍可正常使用。

如果只说“我要使用 MissAV”，LoveAV 会启动简短的对话式操作面板，依次询问消息来源、仅在需要时询问范围，再选择标准处理、全量重查或只预览。也可以直接说“按默认设置处理 MissAV 日常未读”，跳过向导并使用全部 `av` 分类候选的当前未读、主体库查重和合并脚本预设。

## 语言规范

本 Skill 的说明文档统一使用简体中文，包括 `SKILL.md`、`README.md` 和 `references/`。

只有工具名、命令、路径、参数、代码、字段名、URL、文件名以及其他必须保持原样的技术标识保留英文。除此之外，不再维护英文段落、英文标题或英文 README 副本。

## v0.5.13 初始化

如需从 v0.5.13 旧库初始化，可运行 `scripts/migrate_v0513_library.py`。它只读打开旧 SQLite，生成可复核的番号、Tag 和非敏感 Raindrop 元数据候选；候选还要按 `references/curated-library.md` 的唯一主体库契约预览后才能合并，迁移不会修改现有规则数据。

## 包含的 v0.5.13 能力

- MissAV、Twitter、Bad.news、海角四个基线过滤器，并对未知格式提供可疑项复核和确认后学习。
- MissAV 番号规范化、详情链接、原版浏览器脚本、从正式主体库实时派生的参考女优 Tag、两层黑名单和三目录 Raindrop CSV 导出。
- 四个前置工具统一接受 Telegram Desktop HTML/JSON、TXT、CSV、MD、LOG、多文件和粘贴文本；支持时间筛选、选择、查重和历史语义。
- 单一 MissAV 主体库、Raindrop 官方/脚本 CSV 合并查重、规则包、TXT/CSV/JSON 输出，以及 v0.5.13 业务数据迁移契约。
- Whos.tv 已解决答案：增量或指定页抓取脚本、油猴一键启动器、动态截止点、JSON 校验、四类 Markdown 和脚本归档。
- PikPak 链接消息：已配置原帖收藏策略时按明确白名单读取，停用来源排除；合法资源自动入库并将原帖及完整相册收藏到已绑定目标，发送者身份不参与筛选。未配置该策略时兼容 `pikpak消息` 分类来源。
- PikPak 通知关键词批量兑换：两个通知来源关键词合并去重，同一请求内发送并即时捕获回复；原帖收藏策略下转发机器人原始资源回复，不重组文本，不因原帖删除或转发失败而降级发送。
- PikPak 多来源资源归档：各来源独立建立本地主库、增量、快照和 Raindrop 导入 CSV。自动接受策略下日常按历史扫描进度增量，明确要求所有历史时完整遍历，不受已读状态限制。原帖收藏只覆盖授权白名单，收藏群本身只归档，不能循环转发。
- 写真标签收藏：按可调整的完整标签筛选已配置来源的未读原消息，保留完整相册，回读验证并用账本防重；不下载、不标已读，不纳入日常六功能的默认批次。
- 秀人编号提取：严格按单条消息标签与编号语义识别，歧义单独待核对，正式输出只有数字、一行一个；目前搁置，不主动运行。
- 123AV 的番号解析、页面证据和导出规则；收藏/关注等账号操作不启用。
- Telegram Desktop 文件解析、消息规范化和时间筛选；用户明确要求时，可通过内嵌 TG Exporter 助手访问个人账号的会话历史与搜索。MissAV 自动候选取 TG Exporter 中全部 `av` 分类来源，并默认加入 `番号待提取` 按发布时间的增量（含已读，保留该群已读状态）；各来源合并生成脚本，并在能力可用且用户授权时分别确认本轮冻结范围已读。Skill 不在后台自动巡检。

详细规则位于 `references/`。自适应规则学习见 `references/rule-learning.md`，MissAV 主体库与 Raindrop CSV 契约见 `references/curated-library.md`。

生成 MissAV 浏览器脚本时，注入脚本的参考女优 Tag 不再读取 `Miss_AV.html` 或独立 Tag 库，而是扫描正式 `missav-library.csv` 的主 Tags 与全部来源变体。浏览器首次运行选择从正式库生成的 `初始女优Tag合集.csv`，以后选择上次生成的最新 `*_女优tag合集.csv` 作为“当前女优 Tag 合集”；这些合集只用于恢复处理进度和女优映射，不是正式主体库，也不会自动写回主体库。确定性生成器、命令和双层黑名单规则见 `references/missav-browser-script.md`。

浏览器启动面板默认使用 `E:\Desktop\codex项目\LoveAV-Data\missav\results`。首次在 Chrome 中授权这一目录后，后续运行会自动找到其中最新的女优 Tag 合集，并在同一目录下新建 `YYYYMMDD_HHmm_missav_import` 本批输出子目录，不再要求每次重复选择 CSV 和输出路径。缺少目录写权限时脚本会停止并要求重新授权，不会再把结果退回浏览器 Downloads。

Whos.tv 日常运行可安装 `tampermonkey-scripts` 仓库中的 `LoveAV Whos.tv 最新脚本启动器`。首次分别授权 `E:\Desktop\codex项目\whostv-current\脚本归档\generated` 和 `E:\Desktop\codex项目\whostv-current\.loveav\imports`，之后由用户点击运行最新脚本，完整 JSON 自动保存并核验到 imports；同名文件另存副本，权限失效时提示重新授权。运行完成后告诉 LoveAV“整理最新 Whos.tv JSON”即可，无需搬运下载文件。只有整理校验成功才更新截止点。

## 长期数据设计

- Whos.tv 保持既有固定目录、状态与 Markdown 流程，不移动。
- MissAV 只维护一个 `missav-library.csv` 主体库，并用行级标记记录“来自 Raindrop”和“来自 Skill 新增”。
- 每批 MissAV 结果默认只保存可导入 Raindrop 的 CSV；番号、链接和浏览器脚本在对话中返回，不额外落盘。
- 功能6/7/8启用自动接受后维护本地主库与独立扫描进度，不再只看未读。功能6主库位于 `pikpak-messages/<source_key>/current`；功能7维护兑换资源库和执行账本；功能8各群独立归档。已有库不因本轮缺失而删除。
- 原帖收藏账本位于 `pikpak-collection/forward-ledger.json`，与本地主库、扫描进度及 Raindrop 导入状态分别管理。转发成功必须有目标回读证据；导出 CSV 不等于已导入 Raindrop。
- PikPak 多来源资源归档对每个来源读取全部可访问历史，只保存含 PikPak URL 的资源帖；每个来源独立使用固定 `current` 主库、按日期时间保存的 `updates` 增量和更新前 `snapshots`，并单向生成 Raindrop CSV，不下载图片，也不支持 Raindrop 导出回灌本地主库。
- 主体库、批次 CSV 和私人备份可由用户自行使用 Google Drive 同步，但不得提交 GitHub。

主体库导入默认只预览：

```powershell
python scripts/manage_missav_library.py --library <missav-library.csv> --input <Raindrop或脚本结果.csv>
```

确认预览后才可使用 `--commit --confirm WRITE_MISSAV_LIBRARY`。脚本会先备份现有主体库，再执行原子替换；不会生成摘要 JSON 文件。

Skill 决定流程、规则和输出；完整 TG Exporter 源码作为本地读取助手内嵌在 `tools/tg-exporter/`，LoveAV 通过 `scripts/tg_exporter_adapter.py` 自动定位 `tgctl.exe`、检查兼容性并完成多页读取。它不是第二套业务规则，也不是云端执行器。

直接读取 Telegram 前先在 TG Exporter GUI 登录。之后可以让 LoveAV 自动读取，例如：

```text
用 LoveAV 读取 Svip 最近 1000 条，提取全部 PikPak 链接消息，并生成 Raindrop 导入 CSV。
```

第七功能可以这样调用：

```text
用 LoveAV 按配置增量处理两个 PikPak 通知群：交集关键词只兑换一次，将机器人原始资源回复转发到已绑定收藏群，保存成功后按已授权范围确认已读。
```

它与 Svip 功能不同：Svip 直接提取已有链接；第七功能先从通知中取得关键词，再到资源群兑换链接。完整冻结、去重、即时捕获和已读语义见 `references/pikpak-notification-redeem.md`。

第八功能可以这样调用：

```text
用 LoveAV 第八功能“PikPak 多来源资源归档”更新全部已配置来源，并分别生成本轮 Raindrop 增量 CSV。
```

第八功能为每个来源分别维护本地 `resource-library.jsonl` 真源，Raindrop 只用于搜索和浏览。非敏感来源索引位于 `LoveAV-Data/config/pikpak-archive-sources.json`。具体收录、密码、快照、增量和完整历史验收规则见 `references/pikpak-channel-archive.md`。

第八功能只归档消息正文、caption、富文本或公开 URL 按钮中已经存在的 PikPak 直链。只有 Bot start 按钮而没有 PikPak 直链的来源会被跳过；LoveAV 不发送 Bot 命令，也不追踪 Bot 返回的第二个 Telegram 频道。

已授权的批量 Telegram 工作使用 `scripts/run_confirmed_unread_cycle.py`；启用自动接受策略后，功能6/7/8由它路由到 `run_pikpak_history_cycle.py`，不能再重复运行旧的未读执行器。MissAV、Bad.news 保持未读范围；功能6/7/8按独立历史进度读取，未读快照只用于已授权的处理后已读。海角只有明确点名才运行；Twitter 和 Whos.tv 网站流程不属于该执行器。批次报告保存在私人数据目录，不含无关聊天原文。

如果要单独检查适配器：

```powershell
python scripts/tg_exporter_adapter.py health
python scripts/tg_exporter_adapter.py history --chat <ref> --total-limit 1000
```

适配器普通读取不保存原始消息，不发送、不下载媒体。业务执行的授权以专项规则和私人策略为准；原帖收藏策略下必须先检查实际在线 capability、目标身份和原生预览，再转发并回读核验。没有该策略时，原消息转发仍需另行确认。MissAV 候选来源按 `references/missav-telegram-sources.md` 处理。

## 版本与边界

规则基线：Windows `missav-manager` v0.5.13（稳定提交 `4e2aad0`）。默认手动解析不联网；已配置且用户明确调用的 Telegram 工作流可使用内嵌适配器。123AV 账号操作与 Raindrop 远程写入不因本地导出或 Telegram 授权而自动启用。

当前八个主功能是：MissAV、Twitter、Bad.news、海角、Whos.tv 已解决答案、PikPak 链接消息、PikPak 通知关键词批量兑换、PikPak 多来源资源归档。

PikPak 链接消息消费 `tgctl` 结构化数据，提取合法 URL、绑定密码、按来源归档及生成六列 Raindrop CSV；发送者身份不影响筛选。来源白名单、排除、原帖收藏与授权优先级见 `references/pikpak-native-collection.md`。

PikPak 通知关键词批量兑换是独立的第七个主功能。日常使用统一历史执行器完成关键词去重、同请求发送即时捕获、原帖收藏与回读核验。已配置自动接受和原帖收藏策略时，调用即按限定授权执行，不重复要求逐批确认；旧 `run_pikpak_notification_redeem.py` 入口不能在原帖策略下重组文本发送。写入结果未知时停止且不确认来源已读。

PikPak 多来源资源归档是第八个主功能。它的脚本、规则、测试和运行入口全部位于 LoveAV 内，每个来源单独建库，以后可继续向私人来源索引追加新群组。
