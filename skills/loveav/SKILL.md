---
name: loveav
description: 使用本地优先的 LoveAV 工作台处理 Telegram 导出、粘贴文本、按标签筛选原消息与相册转发、秀人网编号提取、MissAV 主体库、PikPak 链接消息、PikPak 通知关键词批量兑换、PikPak 多来源资源归档、v0.5.13 兼容过滤规则、自适应规则复核以及 Whos.tv 已解决答案。
---

# 目标

让 Codex 或其他兼容 Agent 以本地优先方式完成 TG 文本与导出文件的解析、过滤、查重、MissAV 精华入库、规则复核和结果输出，同时保持与既定 v0.5.13 规则语义兼容。

# 触发条件

当用户要求处理以下任一内容时使用本 Skill：

- Telegram Desktop 导出；
- 粘贴文本；
- 从单条 Telegram 消息的秀人相关标签和编号标记提取秀人网编号，供手动粘贴到 XChina；
- TXT、CSV、MD、LOG 文件；
- MissAV 番号；
- Twitter 创作者；
- Bad.news 链接；
- 海角链接；
- MissAV 主体库记录；
- 自适应规则复核；
- Whos.tv 已解决答案数据。
- TG Exporter 中分类为 `pikpak消息` 的群组内的 PikPak 链接消息。
- 两个 PikPak 通知群未读关键词的合并兑换、收藏与成功后已读确认。
- 一个或多个指定 PikPak 资源群组/频道的完整历史归档与 Raindrop CSV。

默认使用手动、本地处理。除非存在独立、受支持的适配器且用户明确要求，否则不得切换到 Telegram 联网执行、云端执行、Raindrop 远程写入或 123AV 账号操作。

# 工作流

**秀人编号功能目前搁置**（用户 2026-10-09 决定）：保留代码、来源配置和历史结果，不主动运行，只有用户明确恢复时才进入下述秀人流程。

用户调用“按 Tag 筛选转发/写真标签收藏”时，读取 `references/tag-message-forward.md`，使用 `scripts/tag_message_forward.py --run`：从私人配置的三个群组读取全部当前未读，按可调整标签列表（初始 `#ArtGravia`、`#Patreon`）筛选，任一个完整标签命中即可。用户已授权的 `auto_forward=true` 策略下，自动预检后原生转发命中原消息及其完整相册到已确认的“写真收藏或者待下载”，不再逐批索要确认；能力不足或目标不明确时停止，不下载媒体、不拼接重发、不标已读。这个按需功能不运行秀人编号提取，也不改变其他默认功能范围；自动转发不是后台监控。

用户调用“秀人网编号提取/处理秀人群组”时，先读 `references/xiuren-identifiers.md`，默认由 Agent 使用 `scripts/run_xiuren_unread.py --live` 读取私人 `xiuren-sources.json` 中已确认群组的全部当前未读消息，不再要求用户导出文件；此明确调用即授权该范围的只读读取，不授权标已读、下载、发送或收藏。用户明确提供本地文件时才使用备用入口 `scripts/extract_xiuren_ids.py`。两者共用提取规则，必须保留单条消息边界；相关标签只能作用于本消息，不执行 MissAV 查重、主体库合并或 Raindrop 操作。原有六个默认功能与“全部运行”的范围不因新增按需入口而改变。

如果用户只调用 `$loveav` 而没有指定业务功能，先列出六个默认功能：MissAV、Bad.news、Whos.tv 已解决答案、PikPak 链接消息、PikPak 通知关键词批量兑换、PikPak 多来源资源归档，并只询问要进入哪一个。Twitter 和海角仍保留为静默功能，不主动列入日常菜单；只有用户明确点名时才运行。选中 MissAV 后立即切换到 `references/missav-conversation-workflow.md`，不把其他功能的选项混入 MissAV 向导。

1. 识别输入来源、所选工具、时间范围和资料库策略。
2. 预览并规范化全部临时输入。
3. 在正式处理前解析来源绑定。
4. 对每个已选工具应用确定性的基线规则。
5. 把陌生、冲突或证据不足的候选送入自适应复核。
6. 将规范化结果与唯一 MissAV 主体库和两个既有黑名单比较。
7. 优先返回立即可用、可复制的结果。
8. 只持久化用户明确选择的派生记录，或用户明确确认的规则变更；功能6/7/8已配置自动接受时，按专项规则保存符合条件的资源，无需逐批确认。
9. 准确报告失败、未完成步骤和部分完成状态。

# 业务规则

## 静默功能

Twitter 和海角是保留但默认静默的功能：

- 用户没有明确说出 `Twitter`、`推特` 或 `海角` 时，不读取其来源、不检查未读、不生成结果，也不改变已读状态；
- “全部功能”“全部运行一遍”“处理所有未读”等概括说法默认只表示六个非静默功能，不包含 Twitter 和海角；
- 只有用户明确点名对应功能，或明确说“包括 Twitter/推特/海角”，才把它加入本轮；
- 静默只改变默认路由，不删除其规则、脚本、来源配置或历史数据。

## 工作模式

### 功能6/7/8：自动接受与历史增量

已配置 `config/pikpak-collection-policy.json` 的 `native_forward` 策略时，先读取 `references/pikpak-native-collection.md`：仅处理明确来源白名单，排除停用来源；直链原帖和功能7兑换得到的原始资源回复统一原生转发到已绑定收藏群，整组相册保持完整，不再重组文本。保留本地主库和 Raindrop 导出；只修改规则不触发转发。此专项规则优先于下文旧的发送形式与分类来源约定。

用户已配置 `LoveAV-Data/config/pikpak-history-policy.json` 且 `auto_accept=true` 时，功能6、7、8中符合确定性条件的资源自动接受并保存，不再逐批请求审核或入库确认；此设置不改变 MissAV 主体库确认流程。运行前读取 `references/pikpak-history-cycle.md`。

这三个功能以独立的历史读取进度为增量依据，不能继续只看 Telegram 未读；手动已读、自己发送的收藏消息仍需处理。用户要求历史补漏时，按私人策略中各功能启用日期读取到本轮冻结时间上界，完整分页后合并，已有主库记录保留。常规执行从上次成功扫描位置继续，并重读两天边界；失败不推进该来源进度。

统一入口为 `scripts/run_pikpak_history_cycle.py`；第七功能真实发送仍使用适配器的原子 `send.capture`，每条资源写入后回读验证、持久化执行账本，未知写入结果不自动重发。自动接受指符合条件资源进入本地主库及已授权的 Telegram 收藏，不等于已经导入 Raindrop；无远端导入回执时文件标记“待导入”。

用户要求“全量补充、所有消息遍历一次”时，必须使用 `--full-rescan`，不以未读或历史进度缩小读取范围；完整遍历后再按设计日期筛选，报告全历史读取数量和时间边界。只有差异输出文件是增量，不能把它与消息读取模式混为一谈。

用户明确包括设计日前的所有旧资源时，改用 `--all-history`，不再设置发布时间下界；所有可访问历史消息都遍历并按业务规则处理，已有资源只在入库或发送时去重。

开始处理前按请求确定模式：

- **手动模式（默认）**：接受粘贴文本，以及 Telegram Desktop HTML/JSON、TXT、CSV、MD、LOG 文件。不连接 Telegram，不索要 API 凭据，也不标记消息已读。
- **本地资料库模式**：预览完成后，只把用户明确选择保留的 MissAV 行加入唯一 `missav-library.csv`。主体库用于未来查重和参考判断；不能把每一次处理的全部候选都当成永久历史。
- **管理模式**：用于编辑 MissAV 主体库、两个 MissAV 黑名单、备份、迁移或冲突复核。注入脚本的参考女优 Tag 从正式主体库实时提取；浏览器使用的“当前女优 Tag 合集”只是运行检查点，不是第二份正式资料库。

Telegram personal API、Bot API、Work/cloud、后台同步、远程 Raindrop 写入和 123AV 账号操作不属于当前默认启用范围。不得因为旧版兼容文档存在就主动索要这些凭据或建议执行这些联网操作。

## 本地状态

只有用户明确配置后，才能把指定目录视为私人数据目录。MissAV 主体库、每批 Raindrop CSV、现有规则文件和 Whos.tv 数据都属于用户私有数据，不得随 Skill 发布。

如果 `missav-library.csv` 不存在，则从空库开始并明确说明。不得擅自创建、移动、删除或猜测用户尚未提供的数据目录。Whos.tv 保持其既有固定目录和状态，不迁入 MissAV 数据目录。

即使宿主存在已连接适配器，默认仍使用手动模式。不能仅因为输入看起来像 Telegram 导出就自动切换为联网模式。

## 输入契约

MissAV、Twitter、Bad.news、海角四个前置工具共用同一输入容器：

- Telegram Desktop HTML/JSON；
- TXT；
- CSV；
- MD；
- LOG；
- 粘贴纯文本。

文件类型只是容器；具体提取内容由所选工具决定。一份输入可以同时运行多个工具，各工具独立应用自己的提取、过滤和复核规则。

Whos.tv 使用单独的返回 JSON 工作流。

PikPak 链接消息是第六个主功能，使用 `tgctl` 的结构化 JSON/JSONL；处理前必须读取 `references/svip-resource-replies.md` 和 `references/tg-exporter-integration.md`。来源集合以 TG Exporter 当前分类为 `pikpak消息` 的群组为准，每个群还必须在私人来源配置中存在相同稳定 `chat_id`。发送者身份只作为可选上下文，不参与接受或排除。只要精确来源匹配且含合法 PikPak URL，就默认进入主结果。结果必须保留命中消息的完整可见文字，并确保富文本隐藏的 PikPak URL 也出现在可复制内容中。各来源分别生成其 Raindrop 收藏夹 CSV，不跨群静默合并。

用户要求把指定 PikPak 资源群组或频道的全部发布资源保存为本地库时，进入 LoveAV 第八个主功能“PikPak 多来源资源归档”，并读取 `references/pikpak-channel-archive.md` 和 `references/tg-exporter-integration.md`。该模式只保留含合法 PikPak URL 的资源帖，同时检查可见正文、caption 和富文本隐藏链接；不保存图片、纯每日更新播报或普通公告。每个来源独立使用 `current`、按日期时间的 `updates` 和更新前 `snapshots`，不在来源之间静默合并或覆盖数据。数据流固定为“Telegram → 本地主库 → Raindrop CSV”；不得设计 Raindrop 导出回灌、比较或自动合并步骤。

PikPak 通知关键词批量兑换是第七个主功能，使用两个私人配置的通知群当前未读快照、一个资源提取群和一个收藏群。执行前必须读取 `references/pikpak-notification-redeem.md` 和 `references/tg-exporter-integration.md`。两个来源的关键词先按规范键合并去重，交集只发送一次，但必须保留其映射到的全部来源消息。资源成功写入收藏群后，才可按各来源冻结上界安全确认已读；失败、待复核以及快照后新消息保持未读。

用户明确要求直接读取 Telegram 时，优先通过 `scripts/tg_exporter_adapter.py` 自动定位并调用 `tgctl.exe`。先执行健康检查，再按用户要求的总数量自动分页；不得让用户手动拼接各页。任何后续页失败都必须报告部分失败，不能把已取到的前几页声称为完整结果。未明确要求联网读取时，继续使用默认手动输入模式。

MissAV 直接读取 Telegram 时还必须读取 `references/missav-telegram-sources.md`。`番号待提取` 默认只按用户当次提供的消息位置或时间边界处理；用户明确把它纳入本轮未读批次时可读取其冻结未读范围。其他候选来源以 TG Exporter 当前分类为 `av` 的群组为准，并用私人配置中的稳定 `chat_id` 复核。各来源结果合并去重后生成一个脚本，并保留逐来源统计。只有某来源已完整读取、过滤并形成经过校验的脚本结果，才可按该来源冻结上界标记已读；失败来源不得确认，快照后新消息必须留到下一轮。

用户表达要使用 MissAV、但没有给齐来源、范围或处理方式时，必须读取 `references/missav-conversation-workflow.md` 并启动对话式操作面板。一次只询问当前真正需要的选择，已经明确的信息不重复询问；若请求已完整则直接执行。默认预设是“全部 `av` 分类候选当前未读 + 排除主体库已有番号 + 生成一个合并脚本 + 成功来源按冻结上界标已读”。

## 预览与来源绑定

处理前必须：

1. 一起解析所有粘贴文本和文件；
2. 合并同一导出会话的 Telegram Desktop 多文件；
3. 能取得时保留消息日期、来源和 `message_id`；
4. 按稳定消息身份去重；
5. 原始消息正文只保留在当前请求或当前预览中。

正式处理前，展示每个来源的标题、类型、数量和稳定键。只有稳定键匹配时才复用保存的绑定。

若来源没有绑定，或一个来源可能对应多个工具，必须让用户选择；不得只根据文件名猜测。

## 基线规则与自适应复核

每个工具独立处理，并保持输入顺序。先使用 `references/tool-rules.md` 中的既有基线，再根据 `references/rule-learning.md` 检查陌生或边界候选。

未知格式不能仅因为“不像旧格式”就直接丢弃。证据不足时，状态必须为 `review`。

MissAV 基线过滤结束后，必须再检查被基线遗漏但形状、来源上下文或可信详情页路径仍像番号的文本。由智能体结合原始片段判断后，把认为有价值的潜在番号放在独立的“疑似番号”代码块中，一行一个，并与正式番号列表、明确排除项分开。连字符和下划线都可能是合法番号分隔符；已知格式按既有规范化规则输出，例如 `PONDO-030326_001`。疑似番号只供用户剔除和后续网页搜索，不得自动进入浏览器正式处理批次、主体库或 Raindrop。

自适应复核只有三种结果：

- 接受；
- 排除；
- `review`。

对于 `review`，只能临时保留当前回复需要的最小证据片段，说明支持证据、反对证据和最小确认问题；不得猜测。

## 规则学习

用户确认某个结果，不等于确认一条通用规则。

新规则只有同时满足以下条件时，才能晋级为正式规则：

- 用户明确确认这条规则，而不是只确认某一个结果；
- 至少有一个应命中的正例；
- 至少有一个不应命中的负例；
- 作用域明确；
- 回归检查通过；
- 生成新的规则版本。

不同工具的规则必须分开，除非有明确证据证明它们可以共享。

如果当前宿主没有写入适配器，则把规则建议以可复制形式返回；不得声称已经学习或保存。

## MissAV 主体库与历史

处理 MissAV 时，先用唯一 `missav-library.csv` 比较规范化番号，再报告是否为新结果。不得再维护第二份 `seen-index.csv` 作为长期历史真源。

主体库同时合并用户提供的 Raindrop 官方 CSV 和 LoveAV 处理后确认保留的 Raindrop 导入 CSV；物理上每个规范番号只有一行，逻辑上分别维护 `loveav_in_raindrop`、`loveav_in_skill_added`、`loveav_has_missav` 与 `loveav_has_123av`。同一番号有多个来源时对应标记同时为 `true`，不能重复建行或丢失差异字段。

同一番号多条 Raindrop 记录不得直接合并 Tags。主字段使用高优先级、较新的完整记录；MissAV URL 优先规范化为 `/cn/<番号>`，旧 URL、123AV URL、旧 Tags、Raindrop ID、时间和其他差异全部保存在来源变体中。

任何新 CSV 导入必须先展示新增、重复、补全、冲突、无效、范围外和待复核数量。用户确认后才能备份并原子更新主体库。详细字段、Raindrop 目录过滤和合并规则见 `references/curated-library.md`。

主体库、规则建议、浏览器检查点和黑名单必须保持不同语义：

- `missav-library.csv` 是正式长期主体库，也是最终查重真源；
- `初始女优Tag合集.csv` 是从正式主体库生成的首次运行快照；
- 每次浏览器处理生成的 `*_女优tag合集.csv` 是运行检查点，用于下一次跳过已经处理的番号并延续女优映射；界面中统一称为“当前女优 Tag 合集”；
- 最新运行检查点不是正式主体库，不得自动覆盖或反向合并到 `missav-library.csv`；
- 只有用户明确确认保留的 Raindrop CSV，才能按主体库导入预览与确认流程合并进 `missav-library.csv`。

注入脚本的参考女优 Tag 集合仍是正式主体库中女优 Tag 的只读派生视图；两层黑名单继续保持独立文件和独立语义。

## MissAV 浏览器脚本

生成脚本前必须读取 `references/missav-browser-script.md`。只能以 Skill 内 `assets/missav-browser-script.txt` 的 v0.5.13 原版模板为基线，并通过 `scripts/generate_missav_browser_script.py` 确定性注入；允许生成器应用该参考文档中已测试、保持结果语义与串行节流不变的性能补丁。

参考女优 Tag 的唯一来源改为正式 `missav-library.csv`：扫描每行主 Tags 和 `loveav_variants_json` 中全部来源变体，沿用 v0.5.13 的类型边界规则识别女优 Tag。任何一个已识别女优 Tag 出现在新作品 Tags 中，就视为参考命中。第一层黑名单在注入前从派生集合排除；第二层黑名单独立注入并阻止相应记录进入 Raindrop 导出。

不得继续使用 `Miss_AV.html`、旧内置 Tag TXT、浏览器运行检查点 CSV 或模型临时猜测作为脚本的参考女优 Tag 真源。浏览器仍必须读取用户选择的“当前女优 Tag 合集”来恢复运行进度；首次运行选择从正式主体库生成的 `初始女优Tag合集.csv`。主体库不存在、格式不合法或无法提取任何女优 Tag 时必须停止生成脚本。

若输入来自 MissAV Telegram 未读候选来源，浏览器脚本默认合并本轮所有成功来源的新番号，只生成一个脚本；同时报告各群组读取范围和计数。Telegram 已读确认只代表消息已被完整提取和形成校验通过的本轮结果，不等待用户在 MissAV 网页运行脚本。

本机默认把 `E:\Desktop\codex项目\LoveAV-Data\missav\results` 同时作为当前女优 Tag 合集的扫描父目录和每批输出根目录。首次必须由用户在 Chrome 中授权该目录；脚本把目录句柄保存到站点本地 IndexedDB，以后自动选择最新合集并创建本次输出子目录。所有 MissAV 浏览器结果必须写入这个项目目录；缺少目录权限或浏览器不支持目录写入时必须在处理前停止，不得回退到浏览器 Downloads。详细权限、失效与纠错规则见 `references/missav-browser-script.md`。

## MissAV 两层黑名单

两个 MissAV 黑名单必须独立应用，不能合并：

- 参考 Tag 黑名单：只取消对应 Tag 的参考匹配资格；
- Raindrop 导出黑名单：只阻止对应结果进入 Raindrop 导出。

命中黑名单不能静默删除主体库记录，必须保留适当的排除原因。

## 输出规则

先给简短摘要，再给用户真正需要的可复制结果。解释文字不能混进可复制列表。

**秀人编号返回格式例外**：用户查看秀人过滤编号时，只返回正式数字编号，一行一个，按首次出现顺序去重；不加标题、列表符号、标签、统计、解释或代码围栏。待核对候选与来源映射保留在独立结果文件，不混入编号；文件清单仅在用户另问或批量汇总时单独提供。无正式结果时简短说明“没有符合条件的编号”，不得用 0 占位。此格式规则不自动恢复已搁置的秀人任务。

不同类型的主值和链接要分开：

- **MissAV**：番号列表与 URL 列表分开；默认长期落盘仅保存本批最终 Raindrop 导入 CSV，浏览器脚本在对话代码块中返回；
- **Twitter**：创作者/handle 列表与主页 URL 列表分开；
- **Bad.news、海角**：输出规范化后的直达帖子 URL；其中 Bad.news 的可复制链接列表每个代码块最多 25 条，超过 25 条时按原始顺序依次拆分为多个代码块，不得省略链接；
- **Whos.tv**：先校验 JSON，再按固定四类生成 Markdown；
- **PikPak 链接消息**：每个 `pikpak消息` 分类来源中所有合法 PikPak URL 默认进入主结果；先输出包含原消息文字、链接和密码的完整消息块，再按该来源的私人配置分别生成 Raindrop CSV；发送者身份不参与筛选，密码无法可靠绑定时仍保留链接并标记 `密码待确认`；
- **PikPak 多来源资源归档**：每个来源独立建库；同一来源内每个规范 PikPak URL 只保留一条，重复发布的完整来源消息保存在同一记录内。每条记录显式标记 `#有密码` 或 `#无密码`。Raindrop `note` 必须把当前 PikPak URL 放在第一行、密码状态放在第二行，然后按原顺序保留消息其余内容；生成该来源收藏夹对应的六列 Raindrop CSV，但不从 Raindrop 反向更新本地主库；
- **PikPak 通知关键词批量兑换**：两个通知群当前未读关键词先合并去重，再逐个到提取群兑换；每个唯一资源以“标题、链接、密码”一条消息写入当前收藏群；只有已兑换并成功保存的来源范围才确认已读；
- **通用导出**：其他工具按请求支持 UTF-8 TXT、带公式注入防护的 CSV 和 JSON；MissAV 的长期默认文件遵守上述单 CSV 边界。

条件允许时，应报告：输入数量、时间排除数量、无效数量、重复数量、历史数量、新结果数量、`review` 数量和错误数量。

只有用户要求时才生成额外文件。

## 批量运行后的结果文件提醒

用户一次运行两个或更多功能，或使用“全部功能”“全部运行一遍”等批量指令时，最终回复必须单列“本轮结果文件”，主动提醒用户查看，不得只报告统计数字或等待用户追问。

- 先核验文件确实存在，再按功能和来源列出本轮新建或更新的全部用户可用结果文件；使用绝对路径的可点击本地链接。
- 每个文件都要写明用途，并标记下一步为“需要查看”“需要导入”“需要在网页运行”“待复核”或“仅留档”之一。能取得时同时写明记录数量。
- 至少覆盖本轮汇总报告、最终列表或 Markdown、Raindrop 导入 CSV、待复核或冲突文件、MissAV 浏览器脚本及其网页运行结果、正式主库等用户后续可能需要打开的文件。内部临时文件、缓存和只供程序恢复的检查点不必逐项展开，除非它们是故障恢复所必需。
- 同一功能按来源分别生成文件时必须逐来源列出；空文件也要说明“0 条，无需导入”，不能静默省略。
- 对已经完成导入、合并或远程写入的文件，要明确写“已完成，无需再次操作”；仅生成文件不等于已导入 Raindrop、已合并主体库或已在网页运行。
- 本轮某功能没有生成文件时，在该功能下明确写“无结果文件”，并说明结果是直接返回、远程写入成功、零结果还是执行失败。
- 路径无法确认、文件缺失或写入未验证时必须标记为未完成，不得给出猜测路径或声称文件已经保存。

单功能运行只要产生了需要用户查看、导入或继续运行的文件，也应在最终回复中列出这些文件；批量运行时此清单为强制项。

## 只保存派生数据

不得把每次运行的全部记录、普通 Telegram 原文或临时预览永久保存。唯一例外是用户明确选择保留的第六或第八功能 PikPak 资源消息：其完整命中文字可以写入对应 Raindrop CSV 的 `note` 字段，未命中的其余消息仍不得保存。

只保存用户明确保留的派生行，以及主体库合并所需的最小元数据，例如：

- 规范化键；
- Tags；
- 规则版本；
- 来源哈希；
- 时间戳。

MissAV 每批默认不保存代码 TXT、链接 TXT、浏览器脚本或摘要 JSON。用户需要这些内容时先在对话中以独立代码块返回；只有用户另行明确要求才生成额外文件。

## 失败报告

必须区分：

- 解析错误；
- 无效候选；
- 网络错误；
- 访问挑战；
- 限流；
- 需要用户确认；
- 部分完成。

只有宿主真正提供检查点或续跑能力时，才能声称支持重试或续跑。不能把超时或单纯 HTTP 状态当成成功。

# Whos.tv 已解决答案

把抓取、继续抓取、校验、整理、分类或更新 Whos.tv 已解决答案视为第五个主功能。执行前读取 `references/whostv-solved-answers.md`。

## Whos.tv 页面读取与脚本生成

- 使用当前会话的模型与推理设置完成页面结构判断、选择器设计、增量截止点核对、脚本生成、修复和校验，不强制指定模型或推理档位。
- 除非用户当次另有要求，不因模型选择而暂停流程、要求用户切换模型或授权专用模型子任务。
- 生成的脚本始终只交给用户。日常优先由用户在已登录的 whos.tv 页面点击 `LoveAV Whos.tv 最新脚本启动器` 运行；油猴入口不可用时，回退为用户在 Console 手动运行。Agent 不得替用户点击运行，也不得通过浏览器自动执行、`javascript:` URL、原始 CDP 或其他绕过方式运行。

生成抓取脚本时使用：

```powershell
node scripts/generate_whostv_scraper.js --pages n
```

或：

```powershell
node scripts/generate_whostv_scraper.js --incremental
```

Whos.tv 抓取完成的 JSON 自动保存到 `E:\Desktop\codex项目\whostv-current\.loveav\imports`。首次由用户在浏览器授权该目录，后续复用目录句柄；无写入权限时在抓取前停止，不回退 Downloads。同名结果另存副本，保存后回读校验。浏览器不能根据绝对路径自行取得授权，也不能验证所选目录的完整磁盘路径；必须提示用户选择指定的 `imports` 目录。详情见 `references/whostv-solved-answers.md`。

用户提供 `whos_tv_solved_answers*.json`，或告知网页已运行完成时，检查固定导入目录中的本轮新 JSON，展示待整理文件名后运行：

```powershell
node scripts/organize_whos_answers.js <JSON路径>
```

只有校验成功才能信任输出。校验失败时：

- 不更新截止点；
- 不创建最终 Markdown；
- 不把失败结果当成成功记录。

Whos.tv 文档与 MissAV 主体库必须分开。只有用户另外选择，才能把 Whos.tv 中提取出的番号加入主体库。

# PikPak 链接消息

把读取一个或多个 `pikpak消息` 分类来源的指定范围、提取全部合法 PikPak URL、绑定访问密码、保留命中消息的完整文字并分别生成 Raindrop CSV 视为第六个主功能。执行前读取 `references/svip-resource-replies.md`，使用 `scripts/filter_svip_resource_replies.py` 完成确定性分类，再使用 `scripts/export_svip_raindrop_csv.py` 完成去重和 CSV 生成。Svip 是一个现有来源，不是功能范围的硬编码边界。

识别和输出默认只读：不修改 Telegram、不标记已读、不下载媒体，也不把 Telegram 已省略的发送者推定成具体管理员。发送者身份不得影响结果；精确来源内所有合法 PikPak URL 都进入主结果。密码关系不明确时不得猜测，但链接仍进入主结果并标记 `密码待确认`。

Raindrop 收藏夹从该来源的私人 `raindrop_folder` 读取；Svip 的现有收藏夹仍为 `Svip PikPak链接消息`。CSV 固定为 `folder,url,title,note,tags,created` 六列。每个链接一行，`url` 只保存纯 URL，完整消息及密码写入 `note`，并以 Telegram 原消息时间作为 `created`。如果提供 Raindrop 官方导出 CSV，先按规范 URL 查重；已有 URL 的新密码补全或密码冲突进入单独的更新复核 CSV，不依赖重复导入覆盖已有书签。

用户明确要求转发主结果时，先通过会话列表确认唯一目标群组，再生成 dry-run 预览，显示来源、目标、消息数和消息 ID 范围。只有用户在最终负责时刻再次确认后，才能通过 `tgctl forward` 真实转发。默认只转发已接受的 PikPak 资源消息。不得用 `send` 重新拼接来替代真转发，除非用户明确要求发送重组文本。适配器自动定位、兼容性检查、分页、转发预览和失败语义见 `references/tg-exporter-integration.md`。

# PikPak 通知关键词批量兑换

把读取两个通知群当前未读消息、提取关键词、跨群去重、发送到资源提取群、即时捕获 PikPak 回复、写入收藏群并在成功后安全确认来源已读，视为第七个主功能。执行前读取 `references/pikpak-notification-redeem.md`。

本功能只在用户明确调用时运行，不后台监控。启用自动接受策略后，以历史扫描进度而非未读状态决定读取范围，未读快照只用于处理后的已读确认；未启用时维持专用未读执行器。每次分别冻结两个来源的 `lower` 与 `upper`；同一关键词无论出现于一个还是两个来源，本轮只兑换一次，并把成功结果关联回全部来源消息。使用 `scripts/plan_pikpak_notification_redeem.py` 生成不含完整正文的确定性去重计划。

发送关键词和捕获回复必须是同一个 TG Exporter daemon 请求：发送前订阅，发送后立即等待并收集短时回复。不得用先运行 `send`、待其退出后再冷启动 `history` 的方式推断失败。多机器人返回同一资源时按规范 URL 与密码去重。

每个唯一资源在当前唯一收藏群中发送一条重组文本，包含资源标题或关键词、纯 PikPak URL 和密码；没有密码时明确写 `密码：未提供`，不得猜测。调用第七功能并明确开始处理，即授权在本轮冻结范围内发送关键词、保存重组资源消息和按成功边界确认已读，不需要逐条重复确认；但目标群不唯一、写入结果未知或执行器能力不足时必须停止相关写操作。

已读确认只能发生在资源成功保存之后。默认按来源整段确认：该来源冻结范围全部成功才确认到其 `upper`；若执行器能证明从 `lower` 开始的连续成功前缀，也只能确认到第一条失败之前。任何失败、待复核或快照后新消息都不得被越过或确认。

# PikPak 多来源资源归档

把读取一个或多个指定 Telegram PikPak 资源群组/频道、分别建立本地唯一消息库、生成增量与快照、并输出 Raindrop 导入 CSV，视为 LoveAV 第八个主功能“PikPak 多来源资源归档”。默认是全历史重建；用户明确要求处理当前未读时，使用未读增量合并模式。执行前必须读取 `references/pikpak-channel-archive.md` 和 `references/tg-exporter-integration.md`。

已配置来源的非敏感索引位于 `LoveAV-Data/config/pikpak-archive-sources.json`，只保存 `source_key`、显示名称、输出目录名和 Raindrop 收藏夹名。稳定 `chat_id` 仍只保存在私人 `telegram-sources.json` 中。用户没有指定来源时，列出启用的功能 8 来源供选择“单个”或“全部”；用户已明确群组时不重复询问。

默认通过 LoveAV 内的 `scripts/archive_pikpak_channel.py --live` 调用内嵌 TG Exporter 只读分页到历史尽头；私人来源配置启用 `include_comments=true` 时，还必须通过 `messages.replies` 逐帖读取全部评论，并把父帖标题/说明与评论中的 PikPak 直链组合后归档。频道评论不得复用 Forum Topic 接口；任一评论线程没有读完时整体失败。评论中只有 Bot start 按钮而没有 PikPak 直链的来源不进入归档，LoveAV 不发送 Bot 命令，也不追踪 Bot 返回的第二个 Telegram 频道。用户也可提供明确标记 `ok=true`、`complete=true`和 `source_exhausted=true` 的完整 history JSON，再使用 `--input <完整历史.json>` 离线归档。没有读到 `source_exhausted=true` 时必须整体失败，不得生成伪完整主库。

全历史归档始终只读：不下载媒体、不发送、不转发、不标记已读，也不点击或兑换评论中的 Bot start 按钮。用户明确选择“当前未读增量并在成功后已读”时，可以冻结当前未读，按规范 URL 原子合并进该来源既有主库，并只在主库、增量、快照和校验文件全部成功写入后确认到冻结上界；本轮没有出现的旧记录不得视为删除。两种模式都按规范 URL 合并重复发布，保留全部来源消息；一条消息有多个链接时分别建档。密码只从 URL 外的明确标签识别，每条记录显式标记 `#有密码` 或 `#无密码`；密码冲突保留全部候选供复核，不得猜测。

每个来源目录内的 `current/resource-library.jsonl` 是该来源的唯一正式主库；`resource-library.csv` 只用于 Excel 查看，`raindrop-full.csv` 用于完整重建该收藏夹，`updates/.../raindrop-added.csv` 用于日常增量导入。数据变化前必须生成快照，更新使用临时文件原子替换并记录 SHA-256。各来源之间不相互覆盖或自动去重；Raindrop 只是搜索和浏览入口，不从 Raindrop 反向回灌或自动合并本地主库。

# 宿主逻辑操作

把以下逻辑操作映射到当前可用的 MCP、CLI 或本地适配器：

```text
input.preview(files, pasted_text, start, end)
input.process(preview_id, selected_message_keys, source_bindings, tools)
history.search(tool, canonical_query, include_deleted)
rules.get / rules.preview / rules.suggest / rules.review / rules.commit / rules.rollback
results.query / results.copy / results.export
script.generate(codes, missav_library, both_blacklists)
whostv.script.generate(mode, pages_or_cutoff)
whostv.answers.validate / whostv.answers.organize / whostv.state.update
svip.resources.classify(tgctl_messages, private_source_config)
svip.resources.raindrop_export(classified_results, raindrop_library)
svip.resources.forward_preview(source_chat, destination_chat, message_ids)
svip.resources.forward_confirmed(source_chat, destination_chat, message_ids)
pikpak.channel.archive(source_chat, output_root, raindrop_folder)
pikpak.notifications.freeze_unread(primary_source, secondary_source)
pikpak.notifications.plan_deduplicated(keywords, source_message_map)
pikpak.notifications.send_and_capture(extraction_group, keyword)
pikpak.notifications.save_resources(collection_group, resources)
pikpak.notifications.ack_successful_sources(frozen_bounds, outcomes)
library.preview_import / library.commit_confirmed / library.query / library.update / library.remove
library.backup / library.verify / library.raindrop_filter
rules.export / rules.import_preview
```

当前宿主允许运行本地 Python 时，MissAV 主体库预览使用：

```powershell
python scripts/manage_missav_library.py --library <missav-library.csv> --input <输入.csv>
```

只有用户看过预览并明确确认后，才允许追加：

```powershell
--commit --confirm WRITE_MISSAV_LIBRARY
```

如果宿主只能分析而不能写入，仍要在对话中完成解析、过滤和输出，并明确说明用户还需要通过哪个入口保存派生数据。不得假装数据库写入成功。

# 安全与确认

执行任何破坏性本地操作前，读取 `references/safety.md`，并在最后负责时刻取得确认。

以下操作尤其需要确认：

- 导入、合并或覆盖 MissAV 主体库数据；
- 删除资料库行；
- 修改正式规则；
- 恢复备份；
- 导出原始消息文本；
- 其他会造成不可逆或高影响修改的操作。

手动解析和当前对话内的派生输出不需要额外确认。

不得要求用户粘贴或上传 Telegram API hash、Bot Token、OTP、密码、Session、cookies、浏览器存储、Raindrop token，或含有这些内容的数据库。

# UI 边界

UI 不是日常工作入口。只有以下情况才优先使用 UI：

- 大批量 MissAV 主体库编辑；
- 规则或黑名单维护；
- 备份与恢复；
- v0.5.13 迁移；
- 对话无法安全表达的宿主能力。

UI 必须调用同一套宿主操作和规则，不能维护第二套业务实现。

# 异常与边界

- 不得因为存在兼容适配器就自动切换为联网模式。
- 只有 TG Exporter 中分类为 `av` 且在私人稳定来源配置中复核成功的群组，才在用户调用 MissAV Telegram 工作流时成为自动未读候选；Skill 不具备后台常驻能力，也不得在未被调用时声称自动监控。
- 第七功能的两个通知来源只在用户调用该功能时读取；自动接受策略下按历史进度补查，否则检查当前未读。不得把标题相似的其他群加入，也不得用同名旧收藏群代替私人配置中的稳定目标 ID。
- 第七功能使用历史增量执行器 `scripts/run_pikpak_history_cycle.py` 或旧的专用未读执行器及内嵌 TG Exporter 的原子 `send.capture`；不能使用分离的 `send` 与冷启动 `history` 冒充即时捕获。启用自动接受策略后，日常与补漏均采用历史增量执行器；能力检查失败时报告缺口。
- 不得因为格式陌生就直接丢弃候选。
- 不得把一次智能猜测固化为永久规则。
- 不得把未选择的候选当作主体库历史。
- 除用户明确授权保留的功能6/7/8资源消息外，不得把 Telegram 原文写入长期历史、日志、备份、规则包或遥测；通知原文不入长期库，只保留执行所需的关键词和来源身份。
- 不得在网络写入、上传、数据库写入或其他外部动作失败时声称成功。
- 不得把 HTTP 200 本身当成业务成功证据。
- 不得绕过登录、CAPTCHA、访问挑战或未知账号状态。

# 最终验收

一次 LoveAV 处理完成前，至少确认：

1. 已识别输入来源和所选工具；
2. 未绑定来源已得到用户选择；
3. 每个工具独立应用自己的规则；
4. 陌生候选没有被静默丢弃；
5. MissAV 主体库、来源标记、黑名单和规则建议没有混淆；
6. 可复制结果中没有混入解释文字；
7. 只保存了用户明确选择的派生数据，且 MissAV 默认只落盘本批 Raindrop 导入 CSV；
8. 所有失败和未完成步骤都被准确报告；
9. 没有泄露或持久化敏感凭据；除用户明确保留或已启用自动接受的第六、七、八功能 PikPak 资源消息外，没有持久化 Telegram 原文。
10. 第六功能的发送者身份没有被用作筛选门槛，也没有把未知身份猜成具体管理员。
11. 第七功能的两个来源已分别冻结，重合关键词只兑换一次，且映射关系没有丢失。
12. 第七功能只在资源成功保存后确认已读，没有越过失败、待复核或快照后消息。
13. 第八功能只在读到完整历史后更新本地主库，并且数据变化前已生成快照。
14. 第八功能没有下载媒体或把 Raindrop 数据反向写入主库；只有已授权处理后已读且冻结范围全部处理成功时才确认已读。
15. 批量运行的最终回复已经单列并核验“本轮结果文件”，逐项说明用途和用户下一步动作；零结果、空文件或无文件的功能也没有被静默省略。

# 示例

用户可以直接这样提出请求：

```text
使用 LoveAV 处理我上传的 Telegram 导出，运行 MissAV 和 Twitter，先预览，不要自动入库。
```

或者：

```text
整理 whos_tv_solved_answers_since_2026-08-27.json，校验通过后再生成最终 Markdown。
```

或者：

```text
使用 LoveAV 第八功能“PikPak 多来源资源归档”更新全部已配置来源，并分别生成本轮 Raindrop 增量 CSV。
```

# 参考资料

- `references/pikpak-history-cycle.md`：功能6/7/8自动接受、历史补漏、独立进度、幂等执行与输出提醒；启用私人策略时优先于旧未读约定。
- `references/tool-rules.md`：MissAV、Twitter、Bad.news、海角和 123AV 规则；
- `references/input-output.md`：输入容器、规范化、选择和输出契约；
- `references/data-contract.md`：长期数据边界、写入、迁移、同步和隐私字段；
- `references/curated-library.md`：MissAV 唯一主体库、两种 Raindrop CSV、目录过滤、查重和原子合并；
- `references/missav-browser-script.md`：正式主体库女优 Tag 派生、双层黑名单注入和原版脚本生成；
- `references/missav-telegram-sources.md`：MissAV 手动范围群、动态 `av` 分类候选、合并处理和逐群已读确认；
- `references/missav-conversation-workflow.md`：无图形界面时的 MissAV 来源、范围、查重、输出和已读对话选择；
- `references/legacy-parity.md`：v0.5.13 兼容能力对照；
- `references/v0513-feature-map.md`：旧版功能映射；
- `references/safety.md`：凭据、网络、账号操作、破坏性操作和恢复；
- `references/rule-learning.md`：候选复核、规则建议、晋级和回归；
- `references/examples.md`：自然语言请求和预期回复结构；
- `references/whostv-solved-answers.md`：Whos.tv 抓取、截止点、校验、分类和 Markdown 规则。
- `references/svip-resource-replies.md`：第六功能各 `pikpak消息` 来源的校验、完整消息、密码、Raindrop CSV 与私人配置。
- `references/pikpak-channel-archive.md`：指定 PikPak 资源频道的完整历史、单向本地主库和 Raindrop CSV 归档规则。
- `references/pikpak-notification-redeem.md`：两个通知群未读关键词的冻结、合并去重、即时兑换、收藏群写入和成功后已读规则。
- `references/tg-exporter-integration.md`：内嵌 TG Exporter、自动定位、健康检查、自动分页和安全边界。

如需从旧 SQLite 数据库执行一次性本地迁移，使用：

```powershell
python scripts/migrate_v0513_library.py
```

该脚本只读打开旧库并生成预览；旧库候选仍必须按 `references/curated-library.md` 的新主体库契约复核后才能合并。不得借迁移过程修改现有规则数据。
