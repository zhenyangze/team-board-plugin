# Git 团队看板

用 Codex、浏览器或命令行访问同一块看板。每个人在插件内选择管理仓库和专用分支。团队成员填相同的仓库和分支，用各自的名字和通知邮箱。无需在管理仓库里启动命令。

## 安装与首次使用

在已安装 Codex CLI、Git 和 Python 3.10+ 的 macOS 或 Linux 上，解压安装包后进入含 install.sh 的目录运行以下命令。

```sh
sh install.sh
~/.local/bin/team-board ui
```

安装器登记本机市场 kapok-team，安装 git-team-board，复制程序到 ~/.local/share/kapok-team，命令在 ~/.local/bin。如果 PATH 中没有此目录，可一直使用完整路径。Codex 新会话可选择「Git 团队看板」，输入「拉取看板，列出分给我的任务和未读消息」。浏览器由本机进程提供，关闭进程用 Ctrl+C。请勿转发含会话令牌的本机链接。

1. 在「仓库设置」填写不带密码或令牌的 HTTPS 或 SSH 地址、专用分支（默认 codex/team-board）、姓名和个人通知邮箱。认证通过本机 Git 凭据管理器或 SSH。插件不会更改当前代码项目的配置、索引、分支和文件。
2. 点击「拉取」。没有看板时创建第一个项目，按逗号设置阶段。首列接收新任务，末列计入完成率。进入项目创建任务，填写负责人邮箱或留空待认领。
3. 打开卡片，追加已完成事项、关键决定、文件或提交位置、验证结果和待办。选好新阶段或下一位负责人的邮箱再点「更新任务」。完成后仍可追加记录。
4. 更新会立即提交到本机的看板 Git 缓存。「刷新」读取本地状态，「推送」先拉取再发布此连接全部本地提交。第一次推送创建专用分支。其他人拉取后才能看到通知。未推送时切换设置，原记录留在原连接中，恢复原设置即可继续。
5. 「我的任务」按邮箱跨项目筛选。「收件箱」显示任务分配、交接提醒和定向消息，回执和个人归档随 Git 同步。邮箱仅作为成员标识，不发送邮件。消息、回执和历史对仓库读者均可见。请勿记录秘密。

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
team-board change TID --stage 验收 --owner qa@example.org --note "已完成开发，请复测"
team-board message --notify qa@example.org --note "请确认验收窗口"
team-board inbox --unread
team-board read MID
team-board file MID
team-board inbox --archived
team-board unfile MID
team-board archive TID --note "本期已交付"
team-board show --archived
team-board restore TID --note "需要补测"
team-board push
```

另有 `team-board serve` 只打印本机界面链接。各子命令支持 --help。数据命令输出 JSON，失败返回非零。个人设置在 ~/.config/git-team-board/settings.json，同目录存放按连接隔离的裸仓库。可用 GIT_TEAM_BOARD_HOME 指定独立配置目录。切换电脑前先推送。

## 存储、规模和并发

- Git 专用分支独立于代码历史。projects/项目ID 下保存项目定义和按编号前缀分目录的任务摘要。archive/年月/项目ID 下保存归档卡片，恢复沿用原 ID。history/前缀/对象ID/年月/事件ID.json 保存不可变记录。people/邮箱哈希/inbox 和 receipts 按月保存消息索引与个人回执。多个收件人复用 Git 对象。
- 普通列表读取活跃卡片摘要及本人的消息，搜索范围为任务编号、标题、项目和最新摘要。卡片每列分批显示 30 条，打开才读取单任务历史。任务归档移出活跃统计，消息归档只影响本人。首次拉取仍需下载分支历史，个人收件箱索引与活跃摘要的读取量会随数量增长。
- 提交用 Git 引用的旧值校验，常规写入只重建变动路径的目录树。并发同步按新增事件合并，只重算受影响的卡片。推送遇到远端抢先写入时最多尝试三次。失败先检查权限和网络，再拉取重试，不必重录内容。禁止强推或手工改写历史。
- 创建者和负责人可转交、变更阶段和归档；其他成员可追加上下文、认领空缺任务。并发状态不一致时卡片标记冲突，双方记录一起保留，其他任务照常同步。创建者或相关负责人核对后选择最终阶段和负责人，填写理由并确认合并。命令行用 change 同时提供 --stage 和 --owner。归档和更新冲突时先确认活跃状态，必要时再归档。
- 以上角色规则用于协作防误操作。Git 托管端决定仓库读写权限，客户端自填邮箱不能证明身份。请使用团队专用仓库和受保护的分支，避免硬删除、强推和绕开插件手工编辑文件。

## 开发验证

在源码的 codex-plugins 目录运行 `python3 -B tests/test_board.py -v` 和 `python3 -B tests/scale_smoke.py`。浏览器验证运行 `python3 -B tests/ui_smoke.py`，需要 Playwright 与 Chromium，可通过 BROWSER_BIN 指定浏览器程序。测试都使用临时 Git 仓库。
