# Git 团队看板

[English](README.md) · **简体中文** · [更新日志](CHANGELOG.md)

用 Codex、浏览器或命令行访问同一块看板。每个人在插件内选择管理仓库和专用分支。团队成员填相同的仓库和分支，用各自的名字和通知邮箱。无需在管理仓库里启动命令。

[快速安装](#安装与首次使用) · [插件更新](#插件更新) · [开发进度](#开发时同步任务进度) · [任务交付](#任务交付与接手) · [任务讨论](#在任务内拆分与讨论) · [项目报表](#项目报表)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/zh-CN/board-dark.png">
  <img src="docs/screenshots/zh-CN/board-light.png" alt="星图 2.4 发布看板，四个阶段展示八项任务的负责人、优先级及阻塞状态" width="100%">
</picture>

## 安装与首次使用

在已安装 Codex CLI、Git 和 Python 3.10+ 的 macOS 或 Linux 上，克隆插件仓库后运行以下命令。如果已解压安装包，从含 `install.sh` 的目录开始执行最后两行。

```sh
git clone https://github.com/zhenyangze/team-board-plugin.git
cd team-board-plugin
sh install.sh --auto-update
~/.local/bin/team-board ui
```

安装器登记本机市场 kapok-team，安装 git-team-board，复制程序到 ~/.local/share/kapok-team，命令在 ~/.local/bin。如果 PATH 中没有此目录，可一直使用完整路径。Codex 新会话可选择「Git Team Board」，输入「拉取看板，列出分给我的任务和未读消息」。浏览器由本机进程提供，关闭进程用 Ctrl+C。请勿转发含会话令牌的本机链接。

1. 在「仓库设置」填写项目管理仓库地址、专用分支（默认 codex/team-board）、姓名和个人通知邮箱。认证通过本机 Git 凭据管理器或 SSH。插件不会更改当前代码项目的配置、索引、分支和文件。
2. 打开看板后自动拉取。没有看板时创建第一个项目，按逗号设置阶段。首列接收新任务，末列计入完成率。进入项目创建任务，按姓名或邮箱选择负责人，也可留空待认领。
3. 打开卡片，先看任务描述、附件版本和最新交接。按底部按钮认领或更新进度。需要交接时，点「追加交接」写下结果和下一步，按需附上文件或指定接手人。
4. 保存、转交、发送消息、标记已读和归档都会立即提交并推送到专用分支。首次保存自动建分支，升级前该连接的待推送记录一起同步。前台页面约每 5 秒检查一次，重新切回或联网时立即检查。通常会再加上网络延迟。编辑中的内容会保留，结束后刷新。失败时本地记录继续保留，前台自动按 10、20、40 秒的间隔重试，可点「立即同步」。关闭页面后，主动开启的后台监听仍可拉取消息。已启用自动归档的项目在看板服务运行时仍可执行归档。重开页面或运行 team-board sync 即可补传。
5. 「我的任务」按邮箱跨项目筛选。「收件箱」显示任务分配、交接提醒和定向消息，回执和个人归档随 Git 同步。邮箱仅作为成员标识，不发送邮件。消息、回执和历史对仓库读者均可见。请勿记录秘密。

## 插件更新

在 **仓库设置 → 插件更新** 中可检查更新、安装新代码、开启或关闭每天自动更新。每位成员独立设置。上面的安装示例使用 `--auto-update` 开启自动更新。希望手动控制版本时，运行 `sh install.sh --no-auto-update`。不传参数会沿用原有设置，首次安装默认关闭。

**从 1.7 或更早版本升级** 时，先下载最新源码，或在插件源码仓库拉取 `main`，再执行一次 `sh install.sh --auto-update`。从 1.8 开始，自动更新无需保留源码目录。

```sh
team-board update --status  # 本机版本、开关及上次结果
team-board update --check   # 只比对 GitHub 最新代码
team-board update           # 立即安装最新插件
team-board update --enable  # 开启每天自动更新
team-board update --disable # 关闭自动更新
```

- 开启后，使用命令行或 Skill、打开网页看板、前台看板同步时，最多每 24 小时触发一次后台检查。闲置时没有常驻更新服务。缓存读取和 `update --status` 不触发网络检查，手动检查不受间隔限制。
- 更新源固定为 `github.com/zhenyangze/team-board-plugin` 的 `main` 分支，安装范围为 `plugins/git-team-board`。即使版本号相同，插件内容有变化也会更新，无需发布 Release。请仅在信任该分支维护者时开启。只修改插件目录外的 README 或截图会跳过重装。
- 更新器在临时仓库中拉取代码，核对提交、插件清单和文件，并在安装前测试命令行能否启动。远端版本较低或本机安装目录有修改时停止更新。网络或校验失败会保留旧版。Codex 注册失败时会恢复旧文件并尝试重新注册。可通过 `update --status` 查看结果。
- 插件更新不会改动当前代码仓库、团队看板仓库、待同步记录、凭据和看板设置。命令行下次调用即使用新版。请重启本地看板服务并新建 Codex 会话，加载新版网页和 Skill。

## 每天从「工作台」开始

工作台跨项目汇总你需要跟进的未完成任务。可以按项目或原因筛选，点任务打开详情和交接记录。每张卡只列一次，同一任务可以同时出现在多个筛选计数中。「我的任务」仍保留所有分给你的活跃卡片。

![工作台汇总跨项目的待开始任务、临期和受阻任务](docs/screenshots/zh-CN/focus.png)

| 筛选 | 关注内容 |
| --- | --- |
| 并发冲突 conflict | 你创建、负责或管理的任务出现了不同的状态，需要核对后合并 |
| 待开始 incoming | 别人分给你、仍在项目第一阶段的未完成任务 |
| 已逾期 overdue、今天到期 today、未来三天到期 soon | 按本机日历日统计你负责的任务，未来三天从明天算起 |
| 受阻 blocked | 你负责的任务仍有未完成的前置任务或异常依赖，列表显示等待项 |

任务详情底部的主按钮随任务状态和权限变化。没有负责人的任务可以直接认领，分给你的任务可以直接处理。支持自动识别的阶段会显示「开始处理」或「完成验收」。项目使用其他阶段名时，点阶段标签即可从项目已有的列中选择。验收未通过时，在「更多」里选择「退回修改」并填写原因。

点顶部的负责人、截止日期或优先级可单独修改。在「任务描述」旁点击「编辑任务」，可一起修改标题、背景与验收标准、进度、负责人、优先级、截止日期、父任务、前置任务和关联资料。归档在「更多」里。只修改字段时可以不写说明，自动生成的变更摘要会留在操作日志，详情里仍能看到上一条交接。

创建、改派或转交时，在「负责人」里搜索姓名或邮箱，核对邮箱后点选，也可用方向键和回车选择。普通模式下，未登记的地址需点「使用新邮箱」确认。只读成员无法被新指定为负责人。「插入交接提纲」会在原文后追加完成情况、验证结果、相关资料、待解决问题和下一步。退出编辑前会提示放弃未保存内容，未提交的表单不会写入 Git。

指定负责人、改派或转交后，新负责人可以直接处理任务，无需确认。转交本身不会改变任务阶段或把消息标为已读。旧版待接手的任务同样生效，不会补写回执。未打开网页时，新消息仍会保存在 Git 收件箱。可运行 `team-board inbox --unread` 查看。

<details>
<summary>查看已分配的任务详情</summary>

![已分配任务中的负责人、截止日期和检查清单](docs/screenshots/zh-CN/task-detail.png)

</details>

```sh
team-board focus
team-board focus --project PID --filter incoming
team-board show --task TID
team-board claim UNASSIGNED_TID --note "我负责验收"
team-board inbox --project PID --unread
team-board read all --project PID
```

`claim` 用于认领未分配的任务。旧脚本仍可用 `accept TID --assignment HANDOFF_ID` 发送手动回执，交接编号取自 `handoff.id`。回执不影响任务归属。两条命令都需要联网核对最新负责人。离线可用 `focus --cached` 查看本地记录。

超过 6 个项目时，侧栏会显示「搜索项目」。输入项目名后按回车打开第一项。点星标可置顶，偏好保存在本机，按仓库连接隔离。最近访问的 5 个项目在当前页面会话中排在置顶项目之后。窄屏下点「团队项目」展开列表。

### 新消息提醒

打开 **收件箱 → 提醒设置**。默认只开站内提醒。点单条提醒可打开任务、定位评论或查看定向消息，多条合并后点开收件箱。编辑时延后展示，打开提醒不会自动标为已读。首次成功检查以现有消息为起点。同一设备、同一连接的窗口和监听进程共用去重记录。

- **系统通知**只显示数量。网页可见且站内提醒开启时，优先显示站内提醒。网页隐藏后可用系统通知，浏览器可能暂停后台标签页。点「测试系统通知」检查权限。提示音可单独开关。
- **后台监听**同时开启系统通知。网页关闭后，本机独立进程约每 30 秒拉取一次，不会推送改动。关闭监听或切换连接后停止。没有设置开机自启。重启电脑后，打开看板完成同步或再次运行 `team-board alerts --background on` 即可恢复。CLI 输出的 `running` 表示监听进程是否在运行。
- **免打扰时段**按本机检查时间计算，可跨午夜。静音和筛选只影响提醒，消息仍在收件箱。设置和去重记录不会写入团队 Git。关闭后台监听后如需同时关闭系统通知，请一并取消勾选。
- macOS 使用系统通知工具。Linux 桌面使用 `notify-send`，声音使用 `canberra-gtk-play`。Windows 通过 WSL 的 `powershell.exe` 调用桌面通知。能否显示或发声取决于桌面会话和系统设置。

```sh
team-board alerts
team-board alerts --background on
team-board alerts --quiet 22:00-08:00 --types direct mention assignment
team-board alerts --test
team-board alerts --quiet off --types direct mention assignment comment update
team-board alerts --background off --desktop off --sound off
```

### 已完成任务自动归档

进入项目的「成员与权限 → 自动归档 → 修改」。默认关闭。项目创建者或管理员可选择完成后保留 3、7、15 或 30 天。设置通过 Git 共享，也适用于已完成的旧任务。想先试用时，建议从 7 天开始。旧版本没有完成时间的卡片使用最近一次非讨论更新的时间。请让管理员的设备保持时间同步。

- 只处理已完成、无冲突、无阻塞且不在待验收状态的任务。恢复已完成任务后重新计时。手动归档仍在「任务详情 → 更多」里。
- 创建者或管理员运行 `team-board ui` 或 `team-board serve` 时，服务随机错开检查时间，每天检查一次。可以关闭网页。只有后台消息监听或所有管理员都已退出服务时，不会执行定时归档。
- 每批最多 50 条，积压任务分批继续。每批重新拉取并核对权限、规则和任务状态。离线或本地有待推送记录时跳过。推送冲突时重新读取，失败的归档不会排队重放。自动归档在任务历史中留痕，不逐条发通知。

```sh
team-board auto-archive PID             # 查看当前设置及符合条件的数量
team-board auto-archive PID --days 7    # 设置整个项目
team-board auto-archive PID --preview   # 只预览下一批
team-board auto-archive PID --run       # 立即按当前规则执行一批
team-board auto-archive PID --days 0    # 关闭，不影响已归档任务
```

### 查看与恢复

从左侧「归档任务」打开任务详情，点击「恢复任务」并填写原因。日常看板不返回归档卡片。服务按 Git 目录版本缓存精简摘要，只将与活跃任务关联的历史任务纳入日常依赖计算。

「归档任务」按归档月份从新到旧排列，每页 30 条，翻页会替换当前列表。可直接输入页码并按回车，也可按项目、优先级、受阻状态或子任务筛选。搜索覆盖所有页的标题、编号、负责人、项目与最新摘要。点一行打开详情，右侧图标可复制上下文。

<details>
<summary>查看归档任务分页界面</summary>

![归档任务的项目筛选、任务列表和页码跳转](docs/screenshots/zh-CN/archive.png)

</details>

新归档通过 Git 的 `links/` 保存精简摘要，打开页面时读取目录索引，点击任务后读取对应卡片和历史。无需迁移旧归档。首次按文本或优先级搜索旧数据时，插件会分批读取缺少摘要的卡片并在内存中缓存摘要。归档目录变更或重启服务后会重新建立缓存。命令行 `show --archived` 保留完整输出。

### 消息列表

收件箱每次加载 30 条，搜索覆盖尚未加载的记录。点击通知标题进入任务或定位评论，点摘要阅读消息全文。圆点表示未读。

「我的任务」与项目看板共用紧凑或标准视图，各列独立加载和滚动。项目首列归入「待处理」，能识别的验收阶段归入「待验收」，其他中间阶段归入「进行中」，「已完成」沿用项目完成规则。卡片保留项目名和原阶段。窄屏上点击卡片上方的阶段名可直接跳到对应列。

<details>
<summary>查看跨项目的个人看板</summary>

![我的任务分为待处理、进行中、待验收和已完成](docs/screenshots/zh-CN/mine.png)

</details>

收件箱支持按项目、发件人、标题、任务编号和摘要筛选，已归档任务也能从旧消息打开。界面「本页标为已读」只处理当前筛选已加载的消息。命令行 `read all --project PID` 处理该项目未归档消息，单次最多 10,000 条。独立消息不归属项目。

<details>
<summary>查看收件箱与通知</summary>

![收件箱中的任务通知、成员提及和评论定位入口](docs/screenshots/zh-CN/inbox.png)

</details>

归档未完成的前置任务或子任务前，会列出仍在等待它的任务。建议先完成或解除依赖。如果确定要保留阻塞，可在界面再次确认，或执行 `team-board archive TID --allow-blocking --note "暂缓"`。归档不会把等待项变为已完成。

## 复制任务给 Agent

点任务卡片右上角的复制图标，或在任务详情里点「复制上下文」，再粘贴给可信的 Agent。向团队外部分享前请先检查内容。如果浏览器不允许自动复制，会弹出已选中的文本，供手动复制。

复制以本机看板已保存的内容为准。包括当前描述、状态、负责人、优先级、截止日期、关联任务、最近进展、最新交付证据和可见评论。附件列出名称和资料编号，不嵌入文件内容。草稿、已撤回评论不参与复制。长内容会标明节选，附有读取完整任务的命令。需要最新远端信息时可先点「立即同步」。

```sh
team-board context TID --prompt
```

命令行按所选语言输出纯文本。加 `--cached` 仅读本机副本。复制不会认领任务、修改进度或自动发送给其他服务。

## 开发时同步任务进度

可以直接告诉 Codex **「开发看板任务 TID，附上测试报告，完成后等我验收。」** 把 `TID` 换成任务编号。启用 Skill 后，明确要求执行某个看板任务，就包含了维护该卡片进度的授权。Codex 会核对负责人、依赖、评论和已有交付记录，按实际进展更新卡片，最后报告所处阶段和 Git 同步结果。仅查询、制定计划或没有关联看板任务的普通开发，不会触发这些写入。也可以明确要求「只在本地处理」。

`progress` 写入前会联网核对负责人。对未分配的任务，`start` 会在一次提交中认领并开始工作。后续进度只有当前负责人能提交。普通里程碑只追加备注，保留任务状态版本。子任务分别更新，全部完成后才能关闭父任务。

```sh
team-board context TID
team-board progress TID start --note "复现搜索超时"
team-board progress TID milestone --note "已在大目录复现，补了回归测试"
team-board progress TID blocked --note "测试环境不可用，等待恢复后复测"
team-board progress TID resume --note "环境已恢复，开始复测"
team-board progress TID review --outcome fixed --changes "search.py 修正索引查询" --summary "搜索修复待验收" --verification "回归测试通过" --file ./report.pdf --next-steps "请用大目录验收"
```

- `context` 返回当前身份 `me` 和建议阶段 `workflow`。命令会匹配常见中英文阶段名。没有匹配列或匹配到多列时，保留当前列并追加带标签的记录。已明确自定义流程时，可用 `--stage "同事复核"` 指定项目已有的中间列。记录阻塞不会修改任务依赖。
- `progress TID review`、`submit` 和兼容命令 `complete` 都会提交验收，保留负责人和未完成状态。Codex 送审后等待人工确认。
- 长任务建议为每个当前 `task.heads[].id` 传入一次 `--expected HEAD_ID`，状态变化后重新读取。每次写入都要检查 `synced`。已保存但尚未推送时，运行 `team-board sync`，避免重复提交。

## 从一句话到人工验收

只写「检查翻译问题」也可以创建任务。可以当场点「发现问题就修复」「只交检查报告」或「自己写」。展开「补充验收标准」可以查看本地建议，点击「追加到原文」后仍能编辑。未选目标可以先排查，送审前请创建者或项目管理员确认。旧任务保留原状态。

1. 负责人打开「提交验收」，填写实际结果和验证记录。修复任务需写清改了哪些文件或提供提交编号。只查到问题时用「更新进度」。未复现时附复现步骤，交给人核对。
2. 创建者或项目管理员核对本次交付和验收标准，勾选确认后才计为完成。需要返工时用「更多 → 退回修改」并写明原因。验收报告只表示收下报告。项目没有唯一的验收列时，任务留在原列并标记待验收。
3. 验收绑定本次提交。改目标等任务状态变更会使原送审失效。重新提交后，旧确认也无法通过。报表将已通过的工作计给提交人。

```sh
team-board create PID "检查翻译问题" --owner lin@example.org
team-board context TID
team-board change TID --goal fix --criteria "切换语言后弹窗不再漏译"
# 负责人读取最新任务并提交
team-board context TID
team-board submit TID --outcome fixed --changes "dialog.ts 改用翻译键" --summary "已修复弹窗漏译" --verification "中英文双向切换通过"
# 验收人查看交付内容，用 task.review_id 替换 REVIEW_ID，以下二选一
team-board context TID
team-board approve TID --expected REVIEW_ID --confirm
team-board reject TID --expected REVIEW_ID --note "设置页还有一处漏译"
```

`--goal fix` 对应 `--outcome fixed` 或 `not-reproduced`，`--goal report` 对应 `report`，自定义文字目标对应 `delivered`。仍有遗留问题时先记录进度。通过和退回均需联网。请所有写入端升级到 1.27.0 或更高版本。插件角色用于防误操作，旧客户端或直接写 Git 仍可能绕过检查。

## 任务交付与接手

可以直接告诉 Codex「完成看板任务 TID，总结改动和验证结果，把这次任务生成的验收报告和截图一起交付」。技能会先读取任务，再根据实际工作整理交接内容，附上授权分享的产物。请说明要交付的文件或路径。关闭聊天、完成普通本地命令不会触发上传，插件不会后台读取其他会话。

点「追加交接」，写好说明，用「添加附件」或「附加文件夹」选择文件。按需展开「交付详情」填写决策、验证结果、遗留问题、下一步和提交编号。如果需要转交，展开「指定接手人」并选择成员，再点「保存交接」。完成后仍可追加记录。

要同时更新阶段，点顶部阶段标签，选择新阶段后填写进展、附上文件并保存。接手人可在「交接记录」回看，在「关联资料」预览或下载。已有定稿时，新上传的版本会提示待核对，定稿保持不变。

![搜索优化交付记录，包含关键决策、验证结果、下一步、提交编号和测试附件](docs/screenshots/zh-CN/delivery.png)

```sh
team-board context TID
team-board submit TID --outcome fixed --summary "搜索优化已上线" --context ./handoff.md --verification "32 项检查通过" --file ./report.pdf --file ./results.csv --code-repo ./source --commit abc1234
team-board handoff OTHER_TID --to qa@example.org --summary "等待验收" --next-steps "复查移动端布局" --resource RID
team-board context TID --with-files --output ./delivery-copy
```

- `submit` 提交验收并保留负责人。`handoff` 保留当前阶段、立即改派给新负责人。两者都会保留已有资料，可重复使用 `--resource` 和 `--file` 追加。可选字段包括 `--decisions` 和 `--next-steps`。在进度或交接时用 `--remaining` 记录遗留问题。每个文字字段最多 30000 字符。`--context` 读取 UTF-8 说明正文，要保留文件原件请使用 `--file`。
- 任务状态、交付记录、附件和通知索引在一次 Git 提交中保存。校验失败时看板版本保持不变。检查 `synced`，离线待传时只需运行 `team-board sync`。长任务可为最近核对过的每个 `task.heads[].id` 传入 `--expected HEAD_ID`，避免覆盖中途改派。默认会比较本地缓存和最新拉取的任务版本。
- `--commit` 可重复传入十六进制提交编号。未指定代码仓库时只记录编号。传入 `--code-repo` 指定代码仓库根目录后，命令会核对提交，默认读取 HEAD，同时记录仓库目录名、当前分支和最多 100 个变更路径。不会修改代码仓库或上传其源文件。交付前请检查路径是否适合共享。
- `context` 汇总任务详情、关联任务、历史、当前评论和资料清单。用 `last_delivery_id` 匹配历史中的交付记录，`delivery` 保存详细信息。加 `--cached` 可离线读取。`--with-files` 将当前关联文件、历史交付附件和有效评论附件下载到新目录，文件名前加资料编号。`--output` 指定的目录必须尚不存在。关联文件夹只列出入口，不递归下载。
- 网页单次合计最多 20 MiB，CLI 单文件最多 20 MiB。交付时会拦截常见密钥文件、临时文件和部分凭据格式。请自行复核每份文件，特别是二进制文件。仓库读者可以查看全部交付内容和历史。

## 仓库地址与认证

| 接入方式 | 示例 |
| --- | --- |
| HTTPS | `https://cnb.cool/owner/group/repo`，也可带 .git 后缀 |
| HTTPS 内嵌凭据 | `https://cnb:TOKEN@cnb.cool/owner/group/repo` |
| SSH | `git@github.com:org/repo.git`、`ssh://git@host:2222/org/repo` |
| SSH 别名与 IPv6 | `work:group/repo`、`git@[::1]:repo.git`，别名由本机 SSH 配置解析 |
| 本地或挂载卷 | `file:///srv/git/board.git`、`/Volumes/Team/board.git`、`~/git/board.git` |
| 其他传输 | `http://host:3000/team/repo`、`git://host/repo`，仅用于可信网络，不允许内嵌凭据 |

仓库设置可直接粘贴带用户名和令牌的 HTTPS 链接。命令行可用 `team-board configure --url-stdin --name Lin --email lin@example.org` 在提示后隐藏输入，避免令牌进入命令历史或参数。特殊字符需 URL 编码。插件将用户名和令牌从地址拆出，令牌经标准输入交给 macOS 的 git-credential-osxkeychain 或 Linux 的 git-credential-libsecret，身份按主机、路径及用户名配置。需安装对应助手。配置文件和看板数据均不保存令牌。其他地址使用已有 Git 凭据或 SSH。最终能否推送取决于协议、托管端和账号权限。

## 常用命令

```sh
team-board configure --url https://example.org/team/board.git --name Lin --email lin@example.org
team-board pull
team-board project "产品发布" --stages 待办 开发 验收 上线
team-board show
# 用输出的完整 ID 替换 PID、TID 和 MID
team-board create PID "搜索优化" --owner lin@example.org --note "验收首屏响应"
team-board show --mine
team-board show --task TID
team-board change TID --stage 开发 --note "已复现，正在检查索引"
team-board note TID --note "回归样例在 tests/search" --notify qa@example.org
team-board change TID --owner qa@example.org --note "请协助复测"
team-board message --notify qa@example.org --note "请确认验收窗口"
team-board inbox --unread
team-board read MID
team-board file MID
team-board inbox --archived
team-board unfile MID
team-board archive TID --note "本期已交付"
team-board show --archived
team-board restore TID --note "需要补测"
team-board sync   # 手动补传或立即检查更新
```

另有 `team-board serve` 只打印本机界面链接。各子命令支持 --help。数据命令输出 JSON。show 和 inbox 默认先拉取，可用 --cached 仅读缓存。写入后检查 synced，false 表示已保存但远端未确认，重试 sync 即可，勿重复创建。显式 sync 失败返回非零。个人设置在 ~/.config/git-team-board/settings.json，同目录存放按连接隔离的裸仓库。可用 GIT_TEAM_BOARD_HOME 指定独立配置目录。切换电脑前先推送。

## 多人抄送

每个任务保留一名负责人。新建或编辑任务时，展开负责人下方的「抄送人」，搜索姓名或邮箱并勾选多人。再次点击可移除。任务卡显示抄送人数，详情页点「抄送」可直接调整名单。只读成员也能接收抄送，严格模式下只能新增已列名的项目成员。抄送不会改变项目权限或增加「我的任务」计数。

```sh
team-board create PID "搜索优化" --owner lin@example.org --cc qa@example.org --cc ux@example.org
team-board change TID --cc qa@example.org --cc ops@example.org
team-board change TID --clear-cc
```

每个 `--cc` 接受一个完整邮箱或唯一的完整姓名。`change` 传入的是完整新名单，省略时保留原名单。追加成员前用 `team-board context TID` 查看 `task.cc`，保留需要继续抄送的人。`--notify` 只通知一次。

创建任务、更新进度、追加交接、发表评论、转交、归档和恢复会通知当前抄送人。每次操作按邮箱去重，跳过操作人。消息进入 Git 看板收件箱，桌面提醒沿用个人设置，不会发外部邮件。移除后不再自动抄送，既有消息保留。离线操作使用本地版本的名单。请让团队成员都升级到 1.26.0 或更高版本，旧客户端写入的动态可能漏发抄送。

## 修改任务及查看历史

任务创建者、负责人、项目创建者和管理员可编辑有写权限的任务。归档任务要先恢复。保存会提交到 Git 并通知创建者和相关负责人，操作人除外。点「修改记录」可在操作日志里展开建单内容和历次改动。旧任务无需迁移。团队成员请升级至 1.20.0 或更高版本，旧版无法识别修订后的文本。

新建任务、编辑描述和追加交接时，选中文字即可应用小标题、粗体、斜体、删除线、列表、清单、引用、代码块和表格。点「预览」可边写边看排版。正文以 Markdown 保存，清单只用于描述，不改变子任务状态。

```sh
team-board context TID
team-board change TID --expected HEAD_ID --title "优化结算页" --description-file spec.md
team-board context TID --description > current.md
team-board context TID --original-description > original.md
```

`HEAD_ID` 取自 `task.heads[].id`。只传需要修改的字段。可用 `--description TEXT`、`--description-file PATH`、`--description-stdin` 或 `--clear-description`。`--note` 是可选修改说明。任务已被他人修改时，先核对最新内容再保存。离线编辑形成冲突时，网页点「核对冲突」选择要保留的版本再编辑。命令行合并需为每个状态传入一次 `--expected`，并指定负责人、阶段及所有冲突字段。

## 粘贴代码与长文本

标题最多 120 个字符，正文最多 30,000 个字符。超限时可继续编辑。新建任务或追加交接时，可点「转为附件」，确认后再保存。刚粘贴的大段内容会单独转成文本附件，原有说明保留。继续编辑后再转换则使用整段正文。保存前可撤销。代码块用三反引号包围，首行可标注 `js`、`ts`、`json` 或 `python`。展开后可滚动、复制，HTML 按文本显示。

命令行将 `PID` 和 `TID` 换成项目和任务编号。以下示例分别演示从文件建单、从标准输入评论、长日志转附件和导出当前描述。

```sh
team-board create PID "Checkout" --note-file spec.md
team-board comment TID --note-stdin < review.md
team-board create PID "Build log" --note-file build.log --note-as-attachment
team-board context TID --description > current.md
```

`--note`、`--note-file PATH`、`--note-stdin` 三选一。文件和管道使用 UTF-8，保留缩进与换行。`--note-file -` 等同于 `--note-stdin`，交互输入时在新行按 Ctrl+D 结束。超限时命令失败，仓库不会写入部分内容。`create` 和 `change` 可以显式加 `--note-as-attachment`，将全文作为 `task-description.txt` 与任务一次提交。需要原文件名时用 `--file PATH` 并另写简短说明。单文件上限 20 MiB。`context TID --description` 只输出当前描述，附件另用 `download` 下载。提交前请检查正文和附件中是否含有敏感信息。

## 创建任务时附上图片和文件

在会话里粘贴截图、添加文件，然后告诉 Codex **「把侧栏高度问题分配给小林，把截图和测试计划附到任务中。」** Skill 会在建单时上传原件，随后核对关联资料编号。

网页新建任务或子任务时，可将文件或文件夹拖到弹窗任意位置，也可以在「任务附件」中点选。浏览器不支持拖入文件夹时，请点击「附加文件夹」。系统保留文件夹内的相对路径，自动跳过同路径文件。要替换文件，先点「×」移除再添加。附件合计超过 20 MiB 时，仅跳过本次添加的这批文件。点击「创建任务」后才会上传。在卡片的「关联资料」中可预览和下载。

```sh
team-board create PID "修复侧栏高度" --owner lin@example.org --file ./侧栏.png --file ./测试计划.pdf
team-board create PID "验证窄屏布局" --parent TID --file ./窄屏.png --resource RID
team-board context TID
team-board change TID --expected HEAD_ID --note "补充缺失截图" --file ./侧栏.png
```

任务、资料库文件、关联关系与通知在一次 Git 提交中保存。任一文件校验失败时不会创建半成品任务。命令行单文件上限 20 MiB，网页一次合计上限 20 MiB。仓库读者可查看附件和历史。建单附件不会计入任务交付。

创建后检查 `synced`、`attachments` 和 `files`，再与任务的关联资料核对。给已有任务补附件时，从 `context` 读取每个 `task.heads[].id`，分别传入 `--expected`。使用 `change` 时省略 `--resource` 可保留已有链接。

### 多次更新原型和下载 ZIP

照常给同一任务追加文件，每次上传自动分成一版。HTML 引用了 CSS、图片或脚本时，用「附加文件夹」一次选好完整原型，先排除私密文件。常规上传只包含本次选择的文件。

**只改一个文件时**，打开「关联资料」，展开最新版本，点文件右侧「··· → 上传新版本」。选择相同扩展名的文件并点「保存新版本」。例如只更新 `css/theme.css`，其他 19 个文件会沿用原件。即使新文件名不同，原型中的路径也会保留。

- 同一菜单的「历史版本」可按原路径查看各版的文件，支持预览和下载。「移除关联」会在新版本中移除此文件，保留历史版本和资料库原件。移除最后一个文件会记录空版本。
- 创建者、负责人和项目管理员可更新进行中的任务附件。保存前会联网核对最新版本和权限。内容未变化或任务已被他人更新时不会写入。已定稿及已采用的版本继续保留。
- 命令行先执行 `team-board context TID`，从 `batches[-1]` 读取版本编号和目标文件的 `files[].id`。更新使用 `team-board update-file TID RID --batch BATCH_ID --file ./新版.css`，移除使用 `team-board unlink-file TID RID --batch BATCH_ID`。每次写入后重新读取版本。两条命令均支持 `--expected HEAD_ID` 和 `--note`。
- 任务创建者或项目管理员可点「设为定稿」。负责人点「确认采用」，记录实际用于开发的版本。这两步可选，普通附件照常上传下载。
- 「下载 ZIP」下载面板标出的版本。有定稿时优先显示定稿。新上传不会自动切换开发版本。点击「查看版本」展开任一版，按文件查看新增、已修改、未变和本次未附。
- 「关联资料 → 全部下载 ZIP」将各版分别存入 V1、V2 等目录，其他关联文件和可见评论附件放在 `linked/`。仅关联的资料库文件夹不会递归下载。旧上传按已有记录分组，无法找回当时没有保存的子目录。

```sh
team-board change TID --expected HEAD_ID --note "确认后付款" --file-root ./demo --file ./demo/index.html --file ./demo/css/main.css
team-board context TID
team-board baseline TID BATCH_ID --expected HEAD_ID
team-board adopt TID BATCH_ID --expected HEAD_ID
team-board bundle TID --batch baseline --output approved.zip
team-board bundle TID --output all.zip
```

每次写入前读取最新上下文，用 `batches[].id` 替换 BATCH_ID，为每个 `task.heads[].id` 传一次 `--expected`。定稿和采用由各自的账号操作。`--batch` 也可指定版本编号或 `latest`。输出路径必须尚不存在。在任务附件里点 HTML 即可预览原型。选择「手机」查看 390 像素宽的布局，选择「桌面」展开到整个窗口。回到「自适应」可恢复侧栏。

### 换电脑后找回任务文件

无需把本机文件拖进会话。可以直接说 **「把订单导入问题分配给小林，附上项目里的 `docs/订单规范.pdf` 和 `~/Downloads/样例.csv`。」** Skill 会定位你指定的任务资料。命令行使用 `--file` 逐个指定文件，相对路径按当前命令执行目录解析。仅把路径写在描述里不会自动读取或上传。

命令行会在等待看板锁和拉取 Git 之前保存文件副本。同步成功后，即使原件被移动、改写或删除，队友仍能从看板取回建单时的版本。后续修改需要另外上传。若建单时离线，请在换机前从原设备执行 `team-board sync`，确认推送成功。

```sh
team-board create PID "核对订单导入" --file ./docs/订单规范.pdf --file "~/Downloads/样例.csv"
team-board context TID --verify-files
team-board context TID --with-files --output ./订单资料
```

`--verify-files` 从 Git 校验文件，不导出本地副本。`verified_files` 列出已校验的资料编号，`resources` 包含文件大小和新上传文件的 SHA-256。旧附件按 Git 对象编号校验。`--with-files` 会校验并恢复到新目录，按返回的实际路径使用文件。文件名前的资料编号用于区分同名文件。关联文件夹仅列出入口，不递归下载。

## 在任务内拆分与讨论

打开任务卡片，在「子任务」里展开层级，点击每一层的「＋ 子任务」继续拆分。子任务有独立负责人、阶段、优先级、截止日期、依赖和讨论。进度按直接子任务计算。父任务必须等子任务都完成后才能标记完成。窄屏可点「讨论与子任务」切换视图。

在「讨论」中点击「回复」引用原评论，输入 @ 加完整邮箱（例如 `@lin@example.org`），或从「@ 成员」选择。按 ⌘/Ctrl + Enter 发表。支持粗体、列表、引用、行内代码和代码块，HTML 作为文本显示。每次可附一个不超过 20 MiB 的本地文件及关联项目内资料。文件与评论在同一个 Git 提交中保存，同名文件自动添加编号。点击附件在侧栏预览或下载。打开任务时会继续拉取新讨论，保留尚未提交的两份草稿。草稿只在当前页面中，关闭时会提示确认。

![路线搜索筛选任务中的成员提及、引用回复、表情回应和实地测试记录](docs/screenshots/zh-CN/discussion.png)

创建者、负责人、回复对象及被提及的成员会收到看板通知，自己除外。编辑只通知新提及的人，表情和撤回不发通知。在收件箱点评论通知标题可定位当前内容。评论不会替换卡片上的最新交接摘要。正式交接使用「追加交接」，在「交接记录」中回看。操作日志保留操作人、时间和操作类型。

仅评论作者可编辑和撤回，项目只读成员与归档任务不能发表、编辑或回应。撤回后正文及关联附件从讨论展示中隐藏，原始内容仍在 Git 历史里，上传的文件仍在项目资料库里。建议团队一起升级到 1.5.0 或更新版本，旧客户端可能把讨论事件当作普通追加记录显示。升级无需迁移原有任务。

```sh
team-board tree TID
team-board create PID "移动端验收" --parent TID --priority P1 --owner lin@example.org
team-board comments TID
team-board comment TID --note "请 @lin@example.org 核对验收范围" --file ./checklist.md
team-board comment TID --reply-to CID --note "已核对" --resource RID
team-board edit-comment TID CID --version VERSION --note "已补充窄屏验证"
team-board react TID CID 👍
team-board react TID CID 👍 --remove
team-board withdraw TID CID --version VERSION
team-board library PID --task TID
```

PID、TID、CID、RID 分别是项目、任务、评论和资料的完整编号。每次编辑或撤回前重新运行 `comments TID` 获取该条评论最新的 `version` 作为 VERSION，避免覆盖另一台设备的修改。多个文件或文件夹可重复使用 `--resource`。资料查询包括任务关联和未撤回评论引用的资料。任务详情只显示当前评论，普通列表只读取评论数量。讨论按最近 60 条展示，可加载更早记录。

## 拖动任务切换阶段

在项目看板或「我的任务」中，用鼠标将有编辑权限的卡片拖到另一列。停在边缘可自动滚动，按 Esc 可取消。拖动会保留原负责人，也可以继续点击卡片修改进度。

拖到「待验收」时填写交付结果与验证记录，可附文件。拖到「已完成」也需有权验收的人确认本次提交。从验收列退回修改时需填写原因。如果「我的任务」的「进行中」对应多个项目阶段，松手后可选择具体阶段。无法移入的列会提示原因。

拖动需要联网。看板会核对任务最新版本，Git 接受提交后才会更新卡片位置。被拒绝的移动不会排队重试。若推送途中断线，请先同步确认结果。

## 浏览上百条任务

项目看板默认使用**紧凑**视图。点击项目标题右侧的「紧凑 / 标准」即可切换。紧凑卡片显示标题、优先级、负责人、短编号和截止日期，也会保留受阻、冲突、子任务进度、讨论和资料数量等信息。鼠标悬停在标题上可预览最新摘要。需要对照多条交接记录时，切到「标准」。

各阶段独立滚动，点「加载更多」只在当前列追加最多 30 张卡片。列头计数和搜索都包含尚未展开的任务，可以直接搜短编号（如 `#1b9773`）或负责人邮箱。切换密度时会保留筛选条件和各列的阅读位置。

所有项目共用本机偏好，切换时不会生成 Git 提交，也不影响队友。命令行可用 `team-board density standard` 或 `team-board density compact`，已打开的页面在下次同步时生效。

## 任务计划与交接

在项目的「看板」页点击卡片，再点「更多 → 添加子任务」。父任务、前置任务、关联资料均可按名称或编号搜索。添加子任务会保留各自独立的负责人和交接历史，父任务显示直接子任务的完成进度。项目完成率按活跃卡片计算，父任务和子任务各占一项。所有关联均在同一项目内。

![离线地图的多级子任务树，展示各层负责人和完成进度](docs/screenshots/zh-CN/subtasks.png)

- 优先级从 P0 紧急、P1 高、P2 普通到 P3 低，默认 P2。同级先看截止日期，再按最近更新排序。截止日期为本地日历日，次日未完成标记逾期。
- 可以先认领受阻任务。前置任务未完成时不得移出首列，直接子任务未全部完成不能标记父任务完成。支持多级子任务。父任务等待子任务，当前任务等待前置任务，两种关系共同检查循环。并发离线修改形成的环会标记「关系异常」，可移除一条关系修复。上游重新打开后，原完成阶段保留，未满足条件的卡片不计入完成数。
- 多次指定 --depends-on 或 --resource 可设置多个关联。变更时传入完整目标列表。省略某属性会保留原值。日期、关系和优先级的冲突也会显示在卡片上。

```sh
team-board create PID "接口联调" --parent PARENT_ID --due 2027-01-15 --priority P1 --depends-on TASK_ID --resource FILE_ID
team-board change TID --priority P0 --due 2027-01-10 --note "提前联调"
team-board change TID --clear-parent --clear-dependencies --clear-resources --clear-due --note "拆分为独立任务"
team-board show --parent PARENT_ID
team-board show --blocked
team-board show --overdue --mine
team-board show --priority P0
```

## 成员与权限

首次保存仓库设置时，插件会尝试把显示名和通知邮箱登记到所选 Git 分支，可能创建该分支。仓库读者均可看到这些信息。每个邮箱的登记记录独立存放在 `directory/people/` 下。登记不会授予项目角色，也不会向邮箱发信。

打开「成员与权限」会立即检查更新。看板在前台时，正常情况下每 5 秒检查一次。新登记的同事会出现在「未列名成员」中，项目创建者可点「加入项目」设置角色。页面打开期间收到的新登记会显示提示和「新登记」标记。两组成员都能按姓名或邮箱搜索，每组先显示 30 人。

「历史参与者」来自本项目的任务创建、负责人变更、抄送、讨论、提及和资料上传等记录，包含归档任务。只在个人消息里出现的地址不会加入项目目录。按邮箱去重，优先显示项目昵称，其次是团队登记名和历史署名。可以搜索昵称、团队登记名或邮箱。历史参与不会授予项目角色，严格模式下仍须由创建者列名才能分配。

旧客户端合并时若遗漏登记索引，新版会从 Git 历史恢复显示，下一次正常提交时补回缺少的索引文件。查看名单不会提交或发送通知。首次读取会建立本机成员索引，后续只处理新增历史。索引不含任务正文、附件或角色授权，可由 Git 重建。

在同一仓库、分支和邮箱下改名后保存，会更新团队显示名，保留本机 Git 缓存、通知偏好和项目内昵称。新设备第一次连接或其他设备刚改过名时，会保留团队已有的显示名。若仓库设置出现感叹号，请核对显示名、同步状态和 Git 写权限，确认后重新保存。

`team-board configure` 返回的 `profile` 为 `registered`、`updated` 或 `unchanged` 表示登记、改名或核对成功。`different` 表示保留了团队显示名，`pending` 表示需先同步本地改动，`failed` 表示登记未同步。可用 `team-board members PID --search 邮箱` 核对。

创建项目的邮箱是项目创建者。打开「成员与权限」设置角色。未列名成员默认按普通成员处理，可改成只读。角色配置只控制插件的项目操作，个人收件箱、定向消息和新建其他项目独立处理。

- **普通模式**（默认）允许选择团队目录、项目已列名成员和本项目历史参与者。只读成员不可被新指定。未列名成员默认只读时也不能使用新邮箱。CLI 直接传入完整邮箱即表示确认该地址。
- **严格模式**由创建者在「成员与权限 → 任务分配模式 → 修改」开启。只有项目创建者、已列名的管理员和成员可接收或认领任务。现有负责人不变。点「加入项目」选择角色，或用「设置成员」添加邮箱和项目内显示名。
- CLI 的 `create --owner`、`change --owner`、`handoff --to` 接受完整邮箱或唯一的完整姓名。项目内显示名优先。重名时请核对并使用邮箱。搜索可用部分姓名，分配时不会猜测。

<details>
<summary>查看成员与权限设置</summary>

![项目成员角色和未列名成员的默认权限](docs/screenshots/zh-CN/members.png)

</details>

| 角色 | 项目操作 |
| --- | --- |
| 创建者 | 设置成员和默认角色，管理项目内所有任务和资料 |
| 管理员 admin | 管理所有任务，新增资料 |
| 成员 member | 创建任务、认领、管理自己创建或负责的任务、追加记录、新增资料 |
| 只读 viewer | 查看和下载资料，查询任务和报表 |

```sh
team-board members PID --search 小林
team-board role PID lin@example.org member --name 小林
team-board assignment-mode PID strict
team-board create PID "检查登录页" --owner 小林
team-board assignment-mode PID open
team-board roles PID
team-board roles PID --email lin@example.org
team-board role PID '*' viewer
team-board role PID lin@example.org admin
team-board role PID qa@example.org member
team-board role PID lin@example.org inherit
```

`roles` 查询项目创建者、默认角色和单独授权的成员，返回的 `role` 是查询邮箱的实际角色，默认查自己。`role` 修改权限，仅限创建者。请给 `'*'` 加引号，避免被命令行展开为文件名。默认角色可设为 member 或 viewer。个人可设为 admin、member 或 viewer，inherit 清除个人覆盖。

角色使用插件配置邮箱，适合防误操作。分配或转交任务、修改角色和分配模式时会联网核对。离线创建文件夹和上传资料时可沿用已缓存权限。旧版客户端、离线客户端、自行填写其他人的邮箱或直接写 Git 都可能绕开限制。请全员升级。仓库读者能读取所有项目和历史，保密项目请分仓。

## 项目资料库

黄色文件夹置顶，显示直属内容数量。文件显示格式图标、扩展名和大小。点名称进入文件夹或预览文件。搜索范围可选「当前目录」或「整个项目」，支持按名称、编号或上传者搜索，按类型过滤，按名称、添加时间或大小排序。点击跨目录搜索结果下方的路径可进入所在目录，点「返回」恢复原筛选和页码。

资料库和关联文件夹侧栏每页最多渲染 50 条，输入页码可直接跳转。浏览器对全部资料的元数据建立本地索引，翻页不用重新拉取 Git。

支持多级文件夹、二进制上传和下载。单文件上限 20 MiB。文件内容使用 Git blob，目录和文件有固定 ID。任务可以同时关联文件和文件夹，打开文件夹时可以看到后续新增的资料。资料清单与文件内容分离，浏览任务不会把文件内容传给浏览器。Git 同步仍会下载分支历史中的文件，请控制体积。资料采用追加方式，同目录不要重名。下载命令拒绝覆盖已有文件。

<details>
<summary>查看项目资料库</summary>

![资料库中的文件夹、发布检查清单、实地测试记录和搜索测试结果](docs/screenshots/zh-CN/library.png)

</details>

```sh
team-board mkdir PID "设计"
team-board upload PID ./spec.pdf --folder FOLDER_ID
team-board library PID
team-board library PID --folder FOLDER_ID
team-board library PID --task TID
team-board change TID --resource FILE_ID --resource FOLDER_ID --note "补充设计文档"
team-board preview FILE_ID
team-board download FILE_ID --output ./spec-copy.pdf
team-board change TID --clear-resources --note "解除关联，资料仍保留"
```

创建文件夹和上传文件后用返回的 `id` 代替 FOLDER_ID 和 FILE_ID。`--task` 列出任务直接关联的资料以及未撤回评论中引用的文件和文件夹，用 `--folder` 查看文件夹下一层。查询资料、下载、查角色时可加 `--cached` 仅读本机缓存。

### 右侧预览与下载

在「资料库」点「预览」，或在任务详情中点已关联的文件或文件夹。右侧栏内可逐级浏览文件夹、返回上级、下载原件。关闭侧栏或按 Esc 回到任务，保留未提交的交接草稿。只读成员同样能预览及下载。

![右侧栏预览发布检查清单，可切换 HTML 源码或下载原件](docs/screenshots/zh-CN/preview.png)

| 文件 | 预览方式 |
| --- | --- |
| HTML、HTM | 任务原型在隔离环境中运行，支持同一版的相对路径、样式、脚本、图片、字体和页面跳转。独立上传到资料库的 HTML 仅静态显示。均可切换源码 |
| MP4、M4V、WebM、MOV、OGV | 浏览器播放器，手动播放、暂停和拖动进度 |
| MP3、WAV、M4A、AAC、OGG、Opus、FLAC、WebA | 浏览器音频控件 |
| PNG、JPEG、WebP、GIF、AVIF、BMP、PDF | 图片或浏览器内置 PDF 阅读器。没有内置阅读器时可使用本机 Poppler 逐页查看 |
| Markdown、文本、代码、JSON、日志 | 简单 Markdown 排版或纯文本，HTML 以外的代码按原文展示 |
| CSV、TSV、XLSX | 表格最多 150 行 × 32 列，XLSX 按原顺序切换可见工作表，读取已存值，无缓存结果时显示公式 |
| DOCX、PPTX | 显示文字、表格和嵌入图片。Word 显示标题和手动分页分隔线，PPT 逐页查看。省略复杂排版、动画及部分图表 |

预览在本机处理。请只打开信任的交互原型。请使用相对路径，外部脚本、远程图片、接口请求和表单提交受限。交互链接 30 分钟后过期，重新点附件即可刷新。源码和文本最多显示开头 128 KiB。每次 Office 预览最多解析 4 MiB 相关 XML 和 3 MiB 嵌入图片。旧版 DOC、PPT、XLS 请下载原文件。浏览器支持的音视频编码和 PDF 能力各有不同，无法预览时可下载原件。音视频按需读取整个文件，仍受单文件 20 MiB 限制。

命令行 `team-board preview FILE_ID [--cached]` 返回文本、HTML 源码或表格 JSON，`truncated` 表示截断。图片、PDF、音视频等需要图形界面的格式会返回 `kind=unsupported`，可用 `download` 保存。

## 项目报表

期间活动中的「评论」按发表次数统计，含回复和后来撤回的评论。编辑、表情与撤回不会重复计数。CSV 字段为 `comments`。手动回执单独计数，直接转交不会生成回执。CSV 对应字段为 `accepted`。

「报表」提供两张按邮箱汇总的表，可选全部日期、近 7 天或自定义区间，支持 CSV 导出。当前工作量按当前负责人统计，含子任务，排除归档。未分配任务单列。日期仅筛选期间活动，起止日期按本地时区、含首尾两天。期间活动按操作记录的作者统计，包含归档任务。更新包含阶段、分配和属性调整，转交计入原有负责人改派给另一人的操作，追加记录只计独立追加的交接。完成任务统计进入最后阶段的操作，同一人在所选期间反复完成同一任务只计一次。活跃天数按有任务操作的自然日去重。报表反映任务记录，不代表工时或绩效。

![项目报表展示成员当前工作量、完成数、受阻任务和期间活动](docs/screenshots/zh-CN/report.png)

```sh
team-board report PID --since 2026-12-01 --until 2026-12-31
team-board report PID --csv > team-report.csv
```

## 界面和命令语言

右上角切换简体中文、English 或跟随系统。偏好只写入本机，不改变仓库连接、提交或团队输入。命令行可用 `team-board language en`、`team-board language zh-CN`、`team-board language auto`。单次覆盖用 `team-board --lang en create --help`。命令名和 JSON 字段固定，执行 `change --stage` 时，请使用 `team-board show` 返回的项目阶段原名。界面切换语言不会翻译任务、评论或交接原文。Codex 默认使用你提问的语言回复、撰写新任务与交接内容，也可按要求使用其他语言。

## 存储、规模和并发

- Git 专用分支独立于代码历史。projects/项目ID 下保存项目定义和按编号前缀分目录的任务摘要。archive/年月/项目ID 下保存归档卡片，恢复沿用原 ID。history/前缀/对象ID/年月/事件ID.json 保存不可变记录。people/邮箱哈希/inbox 和 receipts 按月保存消息索引与个人回执。多个收件人复用 Git 对象。
- 普通列表读取活跃卡片摘要及本人的消息，搜索范围为任务编号、标题、负责人、项目和最新摘要。卡片每列分批显示 30 条，打开才读取单任务历史。任务归档移出活跃统计，消息归档只影响本人。首次拉取仍需下载分支历史，个人收件箱索引与活跃摘要的读取量会随数量增长。
- 提交用 Git 引用的旧值校验，常规写入只重建变动路径的目录树。并发同步按新增事件合并，只重算受影响的卡片。推送遇到远端抢先写入时最多尝试三次。失败先检查权限和网络，再拉取重试，不必重录内容。禁止强推或手工改写历史。
- 产品调整优先级、研发推进阶段时，两项改动可以同时保留。网页只提交改动字段。如果同一字段已被别人修改，保存会提示核对并保留当前草稿。离线分支汇合时，插件会按字段追溯修改来源，保留各自的历史记录。
- 如有不同版本，顶部会显示待核对的任务数量。点开任务的「核对冲突」，可逐项选择标题、描述、阶段、优先级或截止日期，再编辑最终值和填写合并说明。负责人、归档、定稿或依赖关系等变动可能需要额外核对。归档与更新发生冲突时，先确认活跃任务的状态，必要时再归档。
- 命令行用 `context` 查看 `task.conflict_fields`。使用 `change` 合并时指定 `--stage`、`--owner`、冲突字段和说明。显式传入的 `--expected` 会严格校验，按当前每个 `task.heads[].id` 各传一次，自动合并后也可能有多个编号。
- 同时认领时，以 Git 首次接受的认领为准。失败的认领不会排队补写。若推送途中断线，先同步核对当前负责人。多人同时推送时，插件会等待一小段随机时间再试。建议成员统一升级到 1.23.0 或更高版本。已有冲突仍需核对。
- 以上角色规则用于协作防误操作。Git 托管端决定仓库读写权限，客户端自填邮箱不能证明身份。请使用团队专用仓库和受保护的分支，避免硬删除、强推和绕开插件手工编辑文件。

## 开发验证

在插件仓库根目录运行 `python3 -B -m unittest discover -s tests -v` 和 `python3 -B tests/scale_smoke.py`。浏览器验证运行 `python3 -B tests/ui_smoke.py`、`python3 -B tests/density_smoke.py` 和 `python3 -B tests/library_smoke.py`，需要 Playwright 与 Chromium，可通过 BROWSER_BIN 指定浏览器程序。测试都使用临时 Git 仓库。
Office 侧栏测试运行 `python3 -B tests/office_smoke.py`，样例生成需要 openpyxl、python-docx、python-pptx 和 PyMuPDF。使用 Chrome 或带 Poppler 的 Chromium 进行 PDF 测试。

侧栏预览测试运行 `python3 -B tests/preview_smoke.py`。测试额外需要 FFmpeg 生成音视频样本，安装和使用插件无需 FFmpeg。
成员登记与改名的双账号测试运行 `python3 -B tests/profile_smoke.py`。成员目录测试运行 `python3 -B tests/directory_smoke.py`，覆盖重名、严格模式、新邮箱确认、只读限制和键盘操作。

跨项目协作测试运行 `python3 -B tests/collaboration_smoke.py`，覆盖交接、已读范围、草稿、归档回查与窄屏布局。

单文件更新测试运行 `python3 -B tests/revision_smoke.py`，使用 Office 测试的依赖，检查逐版预览、ZIP 下载及移除关联。

原型交接测试运行 `python3 -B tests/prototype_smoke.py`，覆盖连续上传、版本定稿、研发采用、文件夹路径和 ZIP 下载。

任务详情测试运行 `python3 -B tests/task_detail_smoke.py`，覆盖认领、字段编辑、附件定稿、退回与重新验收、直接改派、并发编辑和窄屏暗色布局。

讨论与子任务测试运行 `python3 -B tests/discussion_smoke.py`，验证跨成员实时刷新、收件箱定位、评论编辑与撤回、草稿保护、子任务折叠、权限和移动端。

运行 `python3 -B scripts/generate-screenshots.py` 可在临时 Git 仓库中用虚构项目重新生成两套截图。加 `--lang en` 或 `--lang zh-CN` 可只更新一种语言。脚本沿用浏览器测试的 Playwright 和 Chromium 环境。

自动更新测试运行 `python3 -B tests/update_smoke.py`，使用独立临时用户目录、本地 Git 仓库和 Codex CLI 验证网页升级与后台更新。
