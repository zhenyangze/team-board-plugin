# Git Team Board

**English** · [简体中文](README.zh-CN.md) · [Changelog](CHANGELOG.md)

Manage projects, discuss tasks, and hand work to a teammate from Codex, a local browser, or the command line. Git stores the board on a dedicated branch. Everyone who connects to the same repository and branch shares the same tasks, files, and inbox history.

[Quick start](#quick-start) · [Updates](#plugin-updates) · [Task progress](#track-a-task-during-development) · [Handoffs](#deliver-work-and-resume-a-task) · [Discussion](#discussion-and-attachments) · [Reports](#project-reports)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/en/board-dark.png">
  <img src="docs/screenshots/en/board-light.png" alt="Atlas 2.4 release board with eight tasks in four stages, including priorities, owners and a blocked field test" width="100%">
</picture>

## Quick start

On macOS or Linux, install Codex CLI, Git, and Python 3.10 or later. Clone the plugin source and run the installer. If you downloaded the installer archive, start in the directory containing `install.sh` and run the last two commands.

```sh
git clone https://github.com/zhenyangze/team-board-plugin.git
cd team-board-plugin
sh install.sh --auto-update
~/.local/bin/team-board ui
```

1. Open **Repository settings**. Enter your team's board repository URL, the board branch (default `codex/team-board`), your name, and your notification email. Each teammate uses their own identity. The plugin keeps its own Git cache, so you can run it from any directory.
2. Open a project or create one. Enter stages separated by commas. New tasks start in the first column. The final column counts toward completion.
3. Create a task with a title and acceptance criteria. Find an assignee by name or email, or leave the task unassigned.
4. Open the card to read the description, check the current attachment version and see the latest handoff. Use **Add handoff** to share progress, files or next steps.
5. In a new Codex session, select **Git Team Board** and try “Show my tasks and unread messages. Which handoffs need my attention?”

The installer registers the local `kapok-team` marketplace, installs `git-team-board` under `~/.local/share/kapok-team`, and creates `~/.local/bin/team-board`. Use the full path if `~/.local/bin` is outside your `PATH`. Run `team-board serve` to print a local URL without opening a browser. Keep the URL private because it contains a session token. Press Ctrl+C to stop the server.

**Before inviting teammates**, check repository access. Anyone who can read the board branch can read all projects, messages, receipts, attachments, and history. Email addresses identify members and route in-board notifications. The plugin does not send email.

## Plugin updates

In **Repository settings → Plugin updates**, you can check for changes, install an available update, or toggle daily updates. Each teammate chooses independently. The quick start enables automatic updates with `--auto-update`. To keep an installation manual, use `sh install.sh --no-auto-update`. With no flag the installer preserves your preference and defaults to off for a new install.

**Upgrading from 1.7 or earlier?** Download the latest source or pull `main` in your plugin clone and run `sh install.sh --auto-update` once. From 1.8 onward you can manage updates without keeping a clone.

```sh
team-board update --status  # Local version, preference and last result
team-board update --check   # Compare with main without installing
team-board update           # Install the latest plugin now
team-board update --enable  # Turn on daily checks
team-board update --disable # Turn off daily checks
```

- When enabled, ordinary CLI or skill use, opening the UI, or a visible board's sync can start a background check once every 24 hours. No scheduled service runs while idle. Cached reads and `update --status` skip the network. Manual checks bypass the interval.
- Updates trust the latest code in `plugins/git-team-board` from `github.com/zhenyangze/team-board-plugin` on `main`, including changes with the same version number. Enable automatic installation only if you trust maintainers of this branch. A GitHub release tag is optional. Documentation-only commits outside the package skip reinstallation.
- The updater fetches into a temporary repository, checks the revision, manifests and package files, and tests CLI startup before reinstalling through Codex. It skips lower versions and stops on local edits to the managed plugin. A network or validation failure keeps installed files intact. A failed registration restores the previous files and attempts to register them again. Check `update --status` for the result.
- The updater leaves your source checkout, board repository, pending work, credentials and board settings alone. The CLI picks up changes on its next run. Restart the local board server and start a new Codex session to load the new UI and skill.

## Connect a board repository

The repository in **Repository settings** controls where board data goes. The plugin leaves your current code checkout, index, branch, and remotes alone. Choose a dedicated branch. The first successful push creates it if needed.

| Connection | Example |
| --- | --- |
| HTTPS, with or without a `.git` suffix | `https://cnb.cool/owner/group/repo` |
| HTTPS with a credential placeholder | `https://cnb:TOKEN@cnb.cool/owner/group/repo` |
| SSH | `git@github.com:org/repo.git` or `ssh://git@host:2222/org/repo` |
| SSH alias or IPv6 | `work:group/repo` or `git@[::1]:repo.git` |
| Local or mounted volume | `file:///srv/git/board.git`, `/Volumes/Team/board.git`, or `~/git/board.git` |
| Trusted networks only, without embedded credentials | `http://host:3000/team/repo` or `git://host/repo` |

Use your existing Git credentials or SSH setup. For an HTTPS URL containing a token, paste it into the settings form or use the hidden prompt below. Percent-encode special characters. Keep credentials out of shell arguments, chat, and task history.

```sh
team-board configure --url-stdin --name Lin --email lin@example.org
```

The plugin extracts embedded credentials and passes them over standard input to `git-credential-osxkeychain` on macOS or `git-credential-libsecret` on Linux. Install the appropriate helper first. Credentials are scoped by host, path, and username. The plugin keeps tokens out of its settings and board records. Push access depends on the transport, host, and account.

## Run a project from the CLI

Data commands return JSON. Run `team-board --help` or add `--help` to any subcommand. In the examples, replace `PID`, `TID`, `MID`, `CID`, and `RID` with the full project, task, message, comment, and resource IDs from earlier results. Use a repository you control in place of the example URL.

```sh
team-board configure --url https://example.org/team/board.git --name Lin --email lin@example.org
team-board pull
team-board project "Product launch" --stages Backlog Development Review Released
team-board show
team-board create PID "Improve search" --owner lin@example.org --note "Check time to first result"
team-board show --mine
team-board show --task TID
team-board change TID --stage Development --note "Reproduced the delay. Checking the index."
team-board note TID --note "Regression cases live in tests/search" --notify qa@example.org
team-board change TID --owner qa@example.org --note "Please retest the search fix"
team-board sync
```

Each board write commits locally and immediately tries to push all pending changes for that connection. Check `synced` in the response. If it is `false`, your work is saved locally. Check access and connectivity, then run `team-board sync` once. Repeating the original command could create a duplicate. An explicit sync exits with a nonzero status on failure.

`show` and `inbox` pull before reading. Add `--cached` for local data only. The visible page checks for changes about every five seconds and again on reconnect or when you return to the page. Failed checks retry after 10, 20, then 40 seconds. Click **Sync now** to retry sooner. Closing the page stops foreground polling. A running board service can still auto-archive tasks, and an enabled notification listener can still fetch messages. Sync before changing computers.

## Copy multiple teammates on a task

Keep one assignee. Expand **CC recipients** under the assignee when creating or editing a task. Search by name or email and select multiple people. Click again to remove someone. Cards show the count. Click **CC** in task details to edit the list directly. Viewers can receive copies. Strict projects allow only listed members as new recipients. CC leaves project permissions and My tasks unchanged.

```sh
team-board create PID "Improve search" --owner lin@example.org --cc qa@example.org --cc ux@example.org
team-board change TID --cc qa@example.org --cc ops@example.org
team-board change TID --clear-cc
```

Repeat `--cc` with a full email or unique exact name. On `change` this replaces the entire list. Omit it to keep the existing list. To add someone, check `task.cc` in `team-board context TID` and include the people who should continue receiving updates. Use `--notify` for a single notification.

Creation, updates, handoffs, new comments, transfers, archiving and restoration notify the current recipients through their Git inbox. Desktop alerts follow personal preferences. No external email is sent. Each event excludes the author and reaches each address once. Removing someone stops future copies and preserves their existing messages. Offline edits use the local list. Upgrade all writers to 1.26.0 or newer so older clients do not miss CC notifications.

## Edit a task and inspect previous versions

With write access, the task creator, assignee, project owner and admins can edit an active task. Restore archived tasks first. **Edit history** opens the activity log where creation and subsequent edits are expandable. Saving records a Git event and notifies the creator and affected assignees except the sender. Existing tasks need no migration. Upgrade all clients to 1.20.0 or later so they can read text revisions.

On creation, edits and handoffs, select text and apply headings, emphasis, lists, checklists, quotes, code blocks or tables. Toggle **Preview** for live formatting. Git stores Markdown. Checklist items are descriptive and do not change subtasks.

```sh
team-board context TID
team-board change TID --expected HEAD_ID --title "Checkout" --description-file spec.md
team-board context TID --description > current.md
team-board context TID --original-description > original.md
```

Use the ID in `task.heads[].id`. Supply only the fields to change. Choose `--description TEXT`, `--description-file PATH`, `--description-stdin` or `--clear-description`. Use `--note` for an optional change reason. Review stale edits before retrying. For conflicting offline changes, select and edit the desired version in the browser or repeat `--expected` for every head and supply the assignee, stage and all conflicting fields.

## Code and long descriptions

Task titles allow 120 characters and notes allow 30,000. Edit oversized drafts or select **Convert to attachment** when creating a task or adding a handoff. Immediately after a large paste, conversion keeps the surrounding description. After editing, conversion uses the whole note. You can undo before saving. Wrap code in triple backticks and optionally specify `js`, `ts`, `json` or `python` on the opening line. Code blocks scroll independently and include a copy button. HTML stays inert.

Replace `PID` and `TID` with project and task IDs. Each example runs independently.

```sh
team-board create PID "Checkout" --note-file spec.md
team-board comment TID --note-stdin < review.md
team-board create PID "Build log" --note-file build.log --note-as-attachment
team-board context TID --description > current.md
```

Choose one of `--note`, `--note-file PATH` or `--note-stdin`. Both file and stdin inputs preserve UTF-8 indentation and line breaks. `--note-file -` also reads stdin. In a terminal, press Ctrl+D on a new line to finish. Oversized notes fail before writing. On `create` and `change`, opt into `--note-as-attachment` to save the text as `task-description.txt` in the same commit. To keep the original filename, use `--file PATH` with a separate short note. Each file can be up to 20 MiB. `context TID --description` outputs the current description only. Use `download` for attachments. Check shared content for sensitive data before submission.

## Create tasks with screenshots and files

Attach the files in chat and tell Codex **“Assign the sidebar bug to Lin. Attach this screenshot and the test plan to the task.”** The skill uses the original task inputs and checks their resource IDs after creation. When creating a task or subtask, drop files or folders anywhere in the dialog or use **Task attachments** to browse. If your browser cannot drop folders, click **Add folder**. Files keep their paths relative to the selected folder. Duplicate paths are skipped. To replace a file, remove it with **×** and add the new version. If the total would exceed 20 MiB, the new batch is skipped. Files are uploaded when you create the task. Open **Linked resources** on the card to preview and download them.

```sh
team-board create PID "Fix sidebar height" --owner lin@example.org --file ./sidebar.png --file ./test-plan.pdf
team-board create PID "Verify narrow screens" --parent TID --file ./mobile.png --resource RID
team-board context TID
team-board change TID --expected HEAD_ID --note "Attach the missing screenshot" --file ./sidebar.png
```

Task creation, library uploads, resource links and notifications share a single Git commit. If a file fails validation, the operation creates no card. Each CLI file can be up to 20 MiB, and the browser accepts up to 20 MiB total. Repository readers can see the files and Git history. A task input does not count as a completed delivery.

Check `synced` and compare `attachments` and `files` in the result with the task's resources. To add missing files to an existing task, use one `--expected` per current `task.heads[].id` from `context`. Leave out `--resource` on `change` to retain existing links.

### Update a prototype and download ZIP files

Upload to the same task as usual. Each upload makes one batch with only those files. For HTML with relative assets, use **Add folder** to submit a complete, reviewed set. Exclude private content first.

**To replace one file**, open **Linked resources**, expand the latest batch and choose **··· → Upload new version** beside the file. Pick a file with the same extension and select **Save new version**. The new snapshot preserves the original relative path and reuses every other file. **Version history** previews and downloads each revision of the path. **Unlink** excludes the file from a new snapshot while preserving older versions and library originals. Removing the last file records an empty version.

The creator, assignee or project administrator can revise files on an open task. The board checks the current revision and permissions online before saving. Unchanged content and stale edits are rejected. Approval and adoption remain pinned.

For the CLI, run `team-board context TID` and find the batch ID and the file's resource ID under `batches[-1].files`. Use `team-board update-file TID RID --batch BATCH_ID --file ./edited.css` or `team-board unlink-file TID RID --batch BATCH_ID`. Both accept `--expected HEAD_ID` and `--note`. Refresh context before each write.

The task creator or an administrator can select **Approve**. The assignee can then select **Adopt**. Both actions are optional. A new upload leaves both choices in place. **Download ZIP** saves the displayed version, preferring the approved batch. **Versions** compares files with the previous upload. **Linked resources → Download all as ZIP** separates batches into V1, V2 and so on. Other linked files and visible comment attachments go under `linked/`. Linked library folders are not expanded. Legacy uploads retain only paths originally recorded.

```sh
team-board change TID --expected HEAD_ID --note "Confirm before paying" --file-root ./demo --file ./demo/index.html --file ./demo/css/main.css
team-board context TID
team-board baseline TID BATCH_ID --expected HEAD_ID
team-board adopt TID BATCH_ID --expected HEAD_ID
team-board bundle TID --batch baseline --output approved.zip
team-board bundle TID --output all.zip
```

Read context again before each write. Use `batches[].id` for BATCH_ID and repeat `--expected` for every current `task.heads[].id`. Use separate accounts for approval and adoption as appropriate. The ZIP selector also accepts a batch ID or `latest`. Choose a new output file. Click the HTML attachment to open the prototype. Choose Phone for a 390 px viewport, Desktop for the full window, or Fit to return to the sidebar.

### Use files from another computer

You can also say **“Assign the import issue to Lin and include `docs/order-spec.pdf` and `~/Downloads/sample.csv`.”** The skill resolves the inputs you identify, even if you did not drag them into chat. In a terminal, pass each file with `--file`. Text in a task description alone never triggers a file upload. Relative CLI paths start in the directory where you run the command.

The CLI takes a snapshot before waiting for the board lock or pulling Git changes. The snapshot belongs to the board after sync. Moving, editing or deleting the original has no effect on it. Changes to the original require another upload. When offline, sync the pending write from the original device before switching devices.

```sh
team-board create PID "Check order import" --file ./docs/order-spec.pdf --file "~/Downloads/sample.csv"
team-board context TID --verify-files
team-board context TID --with-files --output ./order-inputs
```

`--verify-files` reads the linked files from Git without writing local copies. Check `verified_files` for resource IDs and `resources` for sizes and SHA-256 values on new uploads. Older uploads use their Git object IDs for verification. `--with-files` verifies and restores the saved versions to a new directory. Use the returned paths. Resource ID prefixes distinguish files with the same name. Folder links are listed separately without recursively copying their contents.

## Focus and handoffs

**Focus** lists unfinished work across projects. Filter by project or by the reason a task needs attention. A task can count toward multiple filters and appears once in the list. **My tasks** shows all active cards assigned to you.

![Focus groups assignments in the first stage, deadlines and blocked work across projects](docs/screenshots/en/focus.png)

| Filter | What to check |
| --- | --- |
| `conflict` | Competing updates on a task you created, own, or administer |
| `incoming` | Unfinished work assigned to you by others that is still in the first stage |
| `overdue`, `today`, `soon` | Your deadlines by local date. The next three days start tomorrow |
| `blocked` | Your tasks with unmet prerequisites or inconsistent links |

```sh
team-board focus
team-board focus --project PID --filter incoming
team-board show --task TID
team-board claim UNASSIGNED_TID --note "I'll handle acceptance testing."
```

Use `claim` for unassigned work. Existing scripts can send an optional receipt with `accept TID --assignment HANDOFF_ID` using the current `handoff.id`. Receipts have no effect on ownership. Both commands check the current assignment online. Use `focus --cached` offline.

The primary action changes with your role, assignment and stage. You can claim unassigned work or start directly on a task assigned to you. Recognized stages offer **Start work** or **Approve work**. For custom workflows, click the stage to select a column. During review, choose **More → Request changes** to send work back with a reason.

Click the assignee, due date or priority to edit just that field. Use **Edit task** beside the description for the title, acceptance criteria, stage, assignment, dates, parent, dependencies and linked resources. **More** contains subtask creation and archiving. Automatic field summaries go to the activity log and leave the latest handoff visible.

When assigning work, search by name or email, check the address, then click a result or use the arrow keys and Enter. Confirm an unknown address with **Use this new email**. Viewers cannot receive new assignments. **Insert handoff outline** adds sections for results, checks, resources, open issues, and next steps. You can append notes even after completion.

Assignment and reassignment take effect immediately. Transfers preserve the current stage and inbox read status. Older requests also take effect without creating receipts. With the web UI closed, messages remain in the Git inbox. Use `team-board inbox --unread` to check them.

<details>
<summary>View an assigned task</summary>

![Assigned release task with due date and checklist](docs/screenshots/en/task-detail.png)

</details>

## Copy a task to an agent

Click the copy icon in the top right of a task card or **Copy context** in its details. Paste the text into an agent you trust. Review it before sharing outside your team. If the browser blocks clipboard access, it opens the selected text for manual copying.

The brief uses saved data from the local board, including the current description, status, owner, priority, due date, related tasks, recent updates, latest delivery evidence and visible comments. It lists resource names and IDs without embedding file contents. It excludes unsaved drafts and withdrawn comments. It flags abbreviated content and includes the command to retrieve the full task. Sync first if you need the newest remote changes.

```sh
team-board context TID --prompt
```

The CLI prints plain text in the selected language. Use `--cached` to read the local copy. Copying does not assign a task, change its status or send it to another service.

## Track a task during development

Tell Codex **“Implement board task TID. Attach the test report and leave it for QA.”** Replace `TID` with the task ID. With the skill active, asking Codex to work on a specific task includes keeping that card up to date. It checks ownership, dependencies, comments and existing evidence, records meaningful progress, and reports the resulting stage and Git sync status. Asking for a summary, planning work, or coding without identifying a board task leaves the board alone. You can also request local-only work.

`progress` checks the live assignment before writing. `start` claims an unassigned card and starts work in one commit. Only the assignee can post further progress. An ordinary milestone adds a note without replacing the task state. Track each subtask separately. A parent stays open while any child is unfinished.

```sh
team-board context TID
team-board progress TID start --note "Reproduce the search timeout"
team-board progress TID milestone --note "Reproduced on large catalogs and added a regression test"
team-board progress TID blocked --note "Staging is down. Waiting for a new test window."
team-board progress TID resume --note "Staging is back. Rerunning the tests."
team-board progress TID review --outcome fixed --changes "search.py uses the correct index" --summary "Search fix ready" --verification "Regression test passed" --file ./report.pdf --next-steps "QA to verify large catalogs"
```

- `context` returns `me` and suggested `workflow` columns. The CLI matches common English and Chinese stage names. Missing or ambiguous matches keep the current column and add a labeled record. Use an exact intermediate column such as `--stage "Peer check"` for a custom transition. A blocker record leaves dependencies intact.
- `progress TID review`, `submit` and legacy `complete` all request human acceptance and leave the task open with the same assignee. Codex stops at submission.
- For long-running work, pass `--expected HEAD_ID` for each current `task.heads[].id`. Reread the card after state changes. Check `synced` after every write. If a write is pending, use `team-board sync` instead of repeating it.

## From a short title to human acceptance

Create a task with just a title. Choose **Fix issues found**, **Report only** or **Custom** now or later. Optional acceptance criteria have editable local suggestions. Append a suggestion to keep your original text. Investigation can start immediately. The creator or a project administrator must confirm a goal before submission. Existing tasks keep their state.

1. Submit the result and verification. A fix needs changed files and edits or a commit reference. Record findings as progress if work remains. Include reproduction attempts when an issue cannot be reproduced.
2. The creator or a project administrator checks the evidence and criteria, then confirms acceptance online or requests changes with a reason. Accepting a report only acknowledges the report. Projects without a unique review stage show a pending review in the current column.
3. A decision applies only to the current submission. State edits such as changing the goal invalidate that submission. Reports credit accepted work to its submitter.

```sh
team-board create PID "Check translations" --owner lin@example.org
team-board context TID
team-board change TID --goal fix --criteria "Switch languages without untranslated dialog text"
# Assignee
team-board context TID
team-board submit TID --outcome fixed --changes "dialog.ts uses translation keys" --summary "Fixed dialog labels" --verification "Switched both ways between English and Chinese"
# Human reviewer — inspect the evidence, use task.review_id for REVIEW_ID and choose one
team-board context TID
team-board approve TID --expected REVIEW_ID --confirm
team-board reject TID --expected REVIEW_ID --note "Settings still has an untranslated label"
```

Use `--goal fix` with `--outcome fixed` or `not-reproduced`, `--goal report` with `report`, and custom goal text with `delivered`. Upgrade all writers to 1.27.0 or later. Plugin roles help prevent mistakes. Older clients and direct Git writes can bypass these checks.

## Deliver work and resume a task

Ask Codex to **“Complete board task TID, summarize the changes and checks, and attach the final report and screenshots I created for this task.”** The board skill reads the task first and assembles a handoff from the work it can verify. Give it the artifact paths or identify the outputs to share. The plugin has no background access to unrelated sessions. Closing a chat or finishing a local command does not publish files.

Select **Add handoff** and write a summary. Attach files or a folder. Expand **Delivery details** for verification, decisions, outstanding issues, next steps and commit IDs. To reassign the task, expand **Transfer to a teammate**, select the assignee and choose **Save handoff**.

To change the stage at the same time, click the stage at the top of the task, choose a column and add notes or files before saving. The recipient can review **Handoffs** and preview or download files from **Linked resources**. If a version was approved, a new upload appears for review and the approved version stays in place.

![Completed search task with a decision, verification results, next steps, commit ID and test results CSV](docs/screenshots/en/delivery.png)

```sh
team-board context TID
team-board submit TID --outcome fixed --summary "Search shipped" --context ./handoff.md --verification "32 checks passed" --file ./report.pdf --file ./results.csv --code-repo ./source --commit abc1234
team-board handoff OTHER_TID --to qa@example.org --summary "Ready for QA" --next-steps "Verify mobile layout" --resource RID
team-board context TID --with-files --output ./delivery-copy
```

- `submit` requests review and retains the assignee. `handoff` transfers ownership immediately while keeping the current stage. Both keep existing links and append repeated `--resource` and `--file` entries. Use `--decisions` and `--next-steps` as needed. Record `--remaining` on progress or handoffs. Each text field accepts up to 30,000 characters. `--context` reads UTF-8 text into the record. Use `--file` to attach the original.
- A single local Git commit contains the state, delivery record, uploaded files and notification entries. Failed validation leaves the previous board revision intact. Pending delivery requires `team-board sync`. Check `synced` before relying on remote availability. To guard a long-running task, pass `--expected HEAD_ID` for each `task.heads[].id` from the context you reviewed. Otherwise the CLI checks its cached task heads against newly pulled changes.
- `--commit` accepts repeated hexadecimal references. Without `--code-repo` they are recorded as supplied. With an explicit source worktree the CLI resolves the commits (default HEAD) and records the local repository name, current branch, and up to 100 changed file paths. It leaves source files and remotes alone. Review path names before sharing.
- `context` returns task details, relationships, history, current comments, and resource metadata. Match `last_delivery_id` to a history entry for its `delivery` fields. Add `--cached` for an offline read. `--with-files` downloads current links, delivery attachments and visible comment files to a fresh directory, prefixing names with resource IDs. An optional `--output` path must be new. Linked folders are listed without copying their contents.
- Select only shareable outputs. The browser accepts 20 MiB total per update. The CLI accepts 20 MiB per file. Delivery checks block common key files, temporary files, and some credential patterns. Review each artifact yourself, especially binary files. Everyone with repository read access can see the contents and history.

## Inbox and archives

With more than six projects, type a project name in the sidebar and press Enter to open the first match. Star projects to pin them on this device for the current connection. The five most recently opened projects in this session follow the pinned ones. On narrow screens, expand **Team projects** to switch projects.

### New message alerts

Open **Inbox → Alert settings**. Only in-app banners are on by default. Click a single banner to open the relevant task, comment or direct message. A batch opens the inbox. Banners wait until the editor closes. Opening an alert preserves the unread state. The first successful check skips existing messages. Windows and the listener share a cursor on this device for this connection.

- Desktop alerts show counts only. With the page visible, enabled in-app banners take precedence. Hidden tabs may be suspended by the browser. Use **Test desktop alert** to check permissions. Sound is optional.
- Background checks enable desktop alerts and start a separate local process. It pulls about every 30 seconds after the page closes and never pushes changes. Disable it or switch connections to stop it. No login service is installed. After reboot, sync the UI or run `team-board alerts --background on` to resume. Check `running` in the CLI output.
- Quiet hours use local time at each check and can span midnight. Filters and quiet hours preserve all messages. Preferences and the cursor stay outside shared Git history. Turn off desktop alerts separately if desired.
- Desktop delivery depends on the OS session and permissions. The adapters use macOS system tools, Linux `notify-send` and `canberra-gtk-play`, or `powershell.exe` from WSL on Windows.

```sh
team-board alerts
team-board alerts --background on
team-board alerts --quiet 22:00-08:00 --types direct mention assignment
team-board alerts --test
team-board alerts --quiet off --types direct mention assignment comment update
team-board alerts --background off --desktop off --sound off
```

### Auto-archive completed tasks

Open the project's **Access → Auto-archive → Edit**. The project owner or an administrator can select 3, 7, 15 or 30 days after completion. The default is off. This Git setting applies to previously completed tasks too. Older cards without a completion time use the last non-discussion update. Keep administrators' device clocks synchronized.

- Only completed tasks without blockers, conflicts or pending review qualify. Restoring a completed task restarts its timer. Manual archiving remains available from **More** in task details.
- While an owner or admin runs `team-board ui` or `team-board serve`, the service checks daily with staggered start times, even after the browser closes. The notification watcher alone does not run archive checks.
- Each batch handles up to 50 tasks. The service continues with additional batches if needed. It checks current permissions, policy and task state online before each batch. It skips offline repositories and pending local changes. A rejected push triggers a fresh check. Failed writes are never queued for replay. Each automatic archive appears in task history without individual notifications.

```sh
team-board auto-archive PID             # Check policy and eligible count
team-board auto-archive PID --days 7    # Set the shared project policy
team-board auto-archive PID --preview   # Inspect the next batch
team-board auto-archive PID --run       # Apply the current policy once
team-board auto-archive PID --days 0    # Disable without restoring past archives
```

### View and restore archived tasks

Select **Archive** in the sidebar and open a task to restore it with a reason. The active board excludes archived cards. The local service caches summaries by Git subtree and includes only connected archived tasks in the live dependency graph.

**Archive** groups tasks by month, newest months first. Each page replaces the previous 30 rows. Type a page number and press Enter to jump directly. Filter by project, priority, blocked status or subtask. Search all pages by title, ID, assignee, project or latest summary. Select a row for details or use its copy button for context.

<details>
<summary>View archive pagination</summary>

![Compact archived task list with project filter and page navigation](docs/screenshots/en/archive.png)

</details>

New archives store compact summaries in Git under `links/`. The browser reads a page of summaries, then fetches the selected task and history on demand. Older archives need no migration. The first text or priority search may read older cards in bounded batches to cache missing summaries in memory. Changing the archive tree or restarting the server clears that cache. The CLI retains full output for `show --archived`.

### Message list

Inbox lists load 30 entries at a time. Search includes entries beyond the loaded page. Select a notification title to open its task or comment. Select the message preview to read the full text. The dot marks unread messages.

**My tasks** shares the project board's Compact or Standard setting. Each column loads and scrolls independently. The first stage maps to Open, recognized review stages to In review, and other intermediate stages to In progress. Done uses the project completion rules. The card keeps the project and original stage. On narrow screens, select a stage above the cards to jump to its column.

<details>
<summary>View My tasks across projects</summary>

![My tasks in four columns](docs/screenshots/en/mine.png)

</details>

Search **Inbox** by project, sender, title, task ID, or summary. **Mark visible as read** affects only the loaded, filtered messages. The CLI can mark up to 10,000 unarchived messages for a project in one call. Standalone messages have no project. Read receipts and personal archive choices sync through Git.

<details>
<summary>View the team inbox</summary>

![Inbox with task notifications, mentions and links back to comments](docs/screenshots/en/inbox.png)

</details>

```sh
team-board message --notify qa@example.org --note "Please confirm the review window."
team-board inbox --unread
team-board inbox --project PID --unread
team-board read MID
team-board read all --project PID
team-board file MID
team-board inbox --archived
team-board unfile MID
team-board archive TID --note "Delivered this release"
team-board show --archived
team-board restore TID --note "Additional testing requested"
```

Archiving a message affects only your inbox. Archiving a task removes it from active counts. You can still open it from old messages. Restoring preserves its ID. Before archiving an unfinished prerequisite or subtask, review the tasks that depend on it. Complete it or correct the links first. To leave those tasks blocked deliberately, confirm in the UI or run `team-board archive TID --allow-blocking --note "Deferred"`.

## Move a task between stages

On a project board or in **My tasks**, drag an editable card to another column. Hold near an edge to scroll. Press Esc to cancel. You can still click a card to edit its stage. The assignee stays the same.

Dropping on a review stage opens the result and verification form with optional attachments. Dropping on the last stage requires a reviewer to confirm a pending submission. To request changes, drag the card back and give a reason. If several stages map to **In progress**, choose the exact one. If a stage is unavailable, the board explains why.

Dragging requires a connection. The board checks the latest task version and updates the column after Git accepts the move. A rejected move is never queued for retry. If the connection drops during publication, sync to confirm the result before trying again.

## Browse a large project

Project boards open in **Compact** by default. Use **Compact** or **Standard** beside the project title. Compact cards show the title, priority, owner, short ID and due date. Warnings, subtask progress and discussion or resource counts stay visible. Hover over a title for a preview or choose Standard to compare handoff summaries across cards.

Each stage scrolls independently. **Load more** adds up to 30 cards to that stage. The stage total and search include matches beyond the displayed cards. Try a short ID such as `#1b9773` or an assignee's email. Switching density keeps your filters and place in each column.

The preference applies to all projects in your local profile. It never creates a Git commit or changes a teammate's view. You can also run `team-board density standard` or `team-board density compact`. An open board picks up the change on its next sync.

## Subtasks and dependencies

Open a card and select **Subtasks**. Expand a branch and choose **+ Subtask** on the relevant parent. Each child has its own assignee, stage, dates, dependencies, discussion, and handoff history. A parent shows progress across its immediate children. Project progress counts each active card once, including parents and children. On narrow screens, switch between **Task details** and **Discussion & subtasks**.

![Offline maps task tree with separate assignees and completion counts for each branch](docs/screenshots/en/subtasks.png)

- Choose `P0` (urgent), `P1` (high), `P2` (normal, default), or `P3` (low). Within a priority, cards sort by deadline and then recent activity. An unfinished task becomes overdue the day after its local due date.
- You can claim blocked work. Unfinished prerequisites prevent a task from leaving the first column. Finish all direct children before completing a parent. Reopening a prerequisite can remove a downstream task from completion counts while preserving its stage.
- Search for parents, prerequisites, and resources by name or ID within the same project. The board checks parent and prerequisite links together for cycles. If concurrent changes introduce a cycle, review the flagged links and correct the mistaken relationship.
- Omitted fields keep their values. Repeating `--depends-on` or `--resource` supplies the full replacement list. Inspect existing links before changing them.

```sh
team-board tree TID
team-board create PID "Mobile review" --parent TID --priority P1 --owner lin@example.org
team-board create PID "Integration test" --parent PARENT_ID --due 2027-01-15 --priority P1 --depends-on TASK_ID --resource FILE_ID
team-board change TID --priority P0 --due 2027-01-10 --note "Move testing forward"
team-board change TID --clear-parent --clear-dependencies --clear-resources --clear-due --note "Track separately"
team-board show --parent PARENT_ID
team-board show --blocked
team-board show --overdue --mine
team-board show --priority P0
```

## Discussion and attachments

In **Discussion**, reply to a comment, choose **@ Member**, or type a full address such as `@lin@example.org`. Press Cmd+Enter or Ctrl+Enter to post. Comments support bold text, lists, quotes, inline code, and fenced code blocks. HTML appears as text. The latest 60 entries load first. You can load earlier comments on demand.

Attach one local file up to 20 MiB and link existing project resources. The file and comment share one Git commit. Duplicate upload names get an ID prefix. Select an attachment to preview or download it. New comments arrive while you edit, preserving both comment and handoff drafts on the page. The page asks before discarding unsaved work.

![Trail search discussion with a mention, a quoted reply, a reaction and linked field notes](docs/screenshots/en/discussion.png)

```sh
team-board comments TID
team-board comment TID --note "Please check the scope, @lin@example.org" --file ./checklist.md
team-board comment TID --reply-to CID --note "Reviewed" --resource RID
team-board edit-comment TID CID --version VERSION --note "Also verified the narrow layout"
team-board react TID CID 👍
team-board react TID CID 👍 --remove
team-board withdraw TID CID --version VERSION
```

- **Notifications** go to the creator, assignee, reply recipient, and mentioned members, excluding the sender. Edits notify newly mentioned people only. Reactions and withdrawals send no notifications. Select a comment notification title in the inbox to locate the current entry.
- **Handoffs** preserve formal progress updates. Discussion does not replace the latest handoff summary. **Activity** records who did what and when.
- **Editing and withdrawal** are author-only. Run `comments TID` before each change and use the current `version` for `VERSION` to detect intervening edits. Viewers and archived tasks have read-only discussions. Withdrawal hides the text and attachment links from the thread. Git history retains the original content, and files remain in the library.

Upgrade all clients to 1.5.0 or later to keep comments separate from handoffs. Older clients may display discussion events as ordinary notes. Existing tasks need no migration.

## Project roles

Saving repository settings attempts to register your display name and email in Git and may create the configured board branch. Repository readers can see these details. Profiles are stored separately by email under `directory/people/`. Registration grants no additional permissions.

Opening **Access** checks for updates immediately. A visible board normally checks every five seconds. New registrations received while the board is open get a badge. Find new teammates under **Unlisted members** and use **Add to project** as the project owner to assign a role. Search both groups by name or email. Each group initially shows 30 people.

**Past participant** identifies unlisted people from this project's task history, including archived tasks, previous assignees, CCs, discussions, mentions and uploads. Direct messages alone do not add a person. Rows are deduplicated by email. Project aliases take precedence over registered names, then historical author names. Search by alias, registered name or email. Strict assignment still requires explicit membership.

Missing profile entries after a merge are recovered from Git history on read. The next normal commit restores the missing directory files using their original Git objects. Reading the list does not create a commit or notify anyone. The first read builds a local participant index. Subsequent reads process added history only. The index contains no task bodies, attachments or role assignments.

Saving a new display name for the same repository, branch and email updates the Git directory while keeping your cache, alert preferences and project aliases. A new device or a concurrent rename preserves the existing team name. If you see a warning in Repository settings, check the name, sync status and Git write access before saving again.

The `profile` field from `team-board configure` reports `registered`, `updated` or `unchanged` on success. Review the team name for `different`, sync local work for `pending`, or check the connection and Git write access for `failed`. Verify with `team-board members PID --search EMAIL`.

The email that creates a project becomes its owner. Project roles help prevent accidental changes. They apply within that project. Personal inboxes, direct messages, and the ability to create other projects are independent.

<details>
<summary>View project access settings</summary>

![Project access settings showing individual roles and the default for unlisted members](docs/screenshots/en/members.png)

</details>

| Role | Project actions |
| --- | --- |
| Owner | Set roles and defaults, manage all tasks and resources |
| `admin` | Manage all tasks and add resources |
| `member` | Create and claim tasks, manage tasks they created or own, contribute notes and comments, and add resources |
| `viewer` | Read tasks and reports, preview files, and download originals |

```sh
team-board members PID --search Lin
team-board role PID lin@example.org member --name Lin
team-board assignment-mode PID strict
team-board create PID "Check the sign-in page" --owner Lin
team-board assignment-mode PID open
team-board roles PID
team-board roles PID --email lin@example.org
team-board role PID '*' viewer
team-board role PID lin@example.org admin
team-board role PID qa@example.org member
team-board role PID lin@example.org inherit
```

`roles` shows the owner, default, overrides, and effective `role` for the requested email or your own. Only the project owner can use `role`. Quote `'*'` to prevent shell expansion. The default starts as `member` and can be changed to `viewer`. Use `inherit` to clear an individual override.

**Normal mode** is the default. Choose from team profiles, project members and existing assignees. Viewers cannot receive new assignments. The CLI treats an explicit email address as confirmation. If unlisted members default to viewer, a new address needs a project role first.

**Strict mode** is enabled by the owner under **Access → Assignment mode**. Only the owner and explicitly listed admins and members can receive or claim tasks. Existing assignments stay unchanged. Use **Add to project** to list a teammate, or set a role and an optional project display name for an email address.

Use a full email or a unique exact name with `create --owner`, `change --owner` or `handoff --to`. Project display names take precedence. Search accepts partial names, but assigning by an ambiguous name requires an email.

Assignments, transfers, role changes and policy updates require an online check. Folder creation and uploads can use cached permissions offline. The plugin relies on self-configured email addresses. Older clients, offline clients, and direct Git writes can bypass these checks. Use repository permissions and separate repositories for confidential projects.

## Project library

Folders appear first with gold icons and direct child counts. Files show a format icon, extension and size. Click a name to open a folder or preview a file. Search the current folder or **Entire project** by name, ID or uploader. Filter by type or sort by name, newest or largest. Select a result's path to open its folder, then use **Back** to return to the previous results.

The library and linked-folder preview render 50 rows per page. Enter a page number to jump. Browser filtering uses a local index of all resource metadata. Git fetches still transfer file blobs, so large repositories can take longer to sync.

Create nested folders, upload files up to 20 MiB each, and link files or folders to tasks. Each item has a stable ID. Linked folders include files added later. The library keeps existing files, so choose distinct names within a folder. CLI downloads refuse to overwrite an existing file.

<details>
<summary>Browse the project library</summary>

![Project folders, a release checklist, field notes and search test results](docs/screenshots/en/library.png)

</details>

```sh
team-board mkdir PID "Design"
team-board upload PID ./spec.pdf --folder FOLDER_ID
team-board library PID
team-board library PID --folder FOLDER_ID
team-board library PID --task TID
team-board change TID --resource FILE_ID --resource FOLDER_ID --note "Link design materials"
team-board preview FILE_ID
team-board download FILE_ID --output ./spec-copy.pdf
team-board change TID --clear-resources --note "Remove task links and retain the files"
```

Use the returned `id` values for `FOLDER_ID` and `FILE_ID`. The `--folder` filter lists immediate children. The `--task` filter includes direct links and resources referenced by visible comments. Library, role, preview, and download queries accept `--cached`.

### Preview and download

Choose **Preview** in **Library** or select a linked item on a task. The right sidebar lets you browse folders and download originals. Press Esc to return to the draft. Viewers have the same preview and download options.

![Release checklist in the HTML preview sidebar with source and download controls](docs/screenshots/en/preview.png)

| Format | Preview |
| --- | --- |
| HTML, HTM | Sandboxed task prototypes support relative links to stylesheets, scripts, images, fonts and other pages in the same upload. Standalone library uploads remain static. Both offer source view |
| MP4, M4V, WebM, MOV, OGV | Browser video player with playback and seeking |
| MP3, WAV, M4A, AAC, OGG, Opus, FLAC, WebA | Browser audio controls |
| PNG, JPEG, WebP, GIF, AVIF, BMP, PDF | Image or browser PDF viewer. Browsers without a viewer can use local Poppler for one page at a time |
| Markdown, text, code, JSON, logs | Basic Markdown formatting or plain text |
| CSV, TSV, XLSX | Up to 150 rows and 32 columns. Switch visible worksheets in workbook order. XLSX shows cached values or formula text when no result is stored |
| DOCX, PPTX | Text, tables and embedded images. Word headings and manual page separators. One slide at a time for PowerPoint. Complex layouts, animations and some charts are omitted |

Previews run locally. Only open interactive prototypes you trust. Use relative paths. Remote scripts and images, API calls and form submissions are restricted. Reopen the attachment to renew a preview after 30 minutes. Source and text views show up to 128 KiB. Each Office request reads up to 4 MiB of XML and 3 MiB of embedded images. Download older DOC, PPT and XLS files to view them. Audio and video load the full file on demand. Codec and PDF support depend on the browser.

`team-board preview FILE_ID` returns text, HTML source, or table data as JSON. Check `truncated` for partial results. Images, PDFs, and media can return `kind=unsupported` in the CLI. Open them in the UI or download the original.

## Project reports

Open **Report** for all dates, the last seven days, or a custom range. Export the results to CSV or run the following commands.

![Release report with assigned work, completed and blocked tasks, and activity by contributor](docs/screenshots/en/report.png)

```sh
team-board report PID --since 2026-12-01 --until 2026-12-31
team-board report PID --csv > team-report.csv
```

**Current workload** groups active cards by assignee, including subtasks and a separate unassigned row. **Activity** groups events by author, including archived history. Date filters apply only to activity and include both endpoints in local time.

Updates include stage, assignment, and attribute changes. Reassigning work from one person to another counts as a handoff. The report counts standalone notes and explicit manual receipts (`accepted`) separately. The `comments` column counts posts and replies, including later withdrawals. Edits, reactions, and withdrawals add no extra comments. Each person receives completion credit once per task in the selected period. Active days count distinct dates with activity. These figures describe recorded actions and cannot establish hours worked or individual performance.

## Language

Choose English, Simplified Chinese, or the system setting in the top-right menu. The preference is local to each user.

```sh
team-board language en
team-board language zh-CN
team-board language auto
team-board --lang en create --help
```

Codex follows your language for replies, new tasks, and handoffs unless you request another language. Switching the interface leaves existing content unchanged. Command names and JSON keys stay the same. For `change --stage`, use the exact stage value returned by `team-board show`, even when a built-in label appears translated in the UI.

## Storage and concurrent edits

Local settings live in `~/.config/git-team-board/settings.json`. Each connection has a separate bare repository under the same directory. Set `GIT_TEAM_BOARD_HOME` to isolate another profile.

| Board branch path | Contents |
| --- | --- |
| `projects/<project-id>/` | Project definitions and active task summaries grouped by ID prefix |
| `archive/<year-month>/<project-id>/` | Archived cards with their original IDs |
| `history/<prefix>/<object-id>/<year-month>/<event-id>.json` | Append-only events |
| `people/<email-hash>/` | Monthly inbox and receipt indexes |

The board reads active summaries and your inbox. Each column displays 30 cards at a time. Search covers task ID, title, assignee, project, and latest summary. Opening a card loads its history. The browser fetches file contents on demand. The initial Git fetch still includes branch history and file blobs. Large histories, inbox indexes, and active card counts affect sync and load times.

Writes check the previous Git reference and rebuild changed paths. After a competing push, sync waits for a short randomized interval and tries up to three times in total. Avoid force pushes and manual history rewrites.

Two people can change a task's priority and stage independently. The browser submits changed fields only. If someone has already changed the same field, your unsaved draft stays open. When separate histories meet, the board checks the parent events for each field and keeps independent edits. An approved version, assignment, archive or dependency change may require extra review. Upgrade all clients to 1.23.0 or later for consistent behavior. Existing conflicts remain available for review.

**Review conflict** lets you choose and edit conflicting titles, descriptions, stages, priorities or due dates separately. Other changes stay in place. The sync indicator shows how many active cards still need review. In the CLI, check `task.conflict_fields` in `context`. Explicit `--expected` values still require an exact match. Repeat the option for every current head, even after automatic merging.

The first claim accepted by Git wins. A rejected claim never enters the offline retry queue. If a push result is uncertain, sync and check the current assignee before trying again.

If a card shows competing states, both histories remain available and other tasks keep syncing. A project owner, admin, task creator, or assignee can review the alternatives and save a resolution. With `change`, supply both `--stage` and `--owner`, any conflicting planning fields, and a note explaining the decision. Resolve an archive conflict on the active task first, then archive again if needed.

## Development checks

Run tests from the plugin repository root. They use disposable Git repositories.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B tests/scale_smoke.py
python3 -B tests/ui_smoke.py
python3 -B tests/task_detail_smoke.py
python3 -B tests/directory_smoke.py
python3 -B tests/profile_smoke.py
python3 -B tests/density_smoke.py
python3 -B tests/library_smoke.py
python3 -B tests/preview_smoke.py
python3 -B tests/office_smoke.py
python3 -B tests/revision_smoke.py
python3 -B tests/collaboration_smoke.py
python3 -B tests/prototype_smoke.py
python3 -B tests/discussion_smoke.py
python3 -B tests/update_smoke.py
```

The update smoke test uses Codex CLI with a disposable home and a local Git remote. Browser tests require Playwright and Chromium. Set `BROWSER_BIN` to select a browser executable. The Office and attachment revision tests use openpyxl, python-docx, python-pptx and PyMuPDF to create fixtures. Use Chrome or Chromium with Poppler for PDF testing. The preview test also needs FFmpeg to generate media samples. The collaboration and discussion tests cover handoffs, inbox navigation, drafts, concurrent updates, permissions, and narrow layouts.

To refresh the screenshots with fictional projects in temporary repositories, run `python3 -B scripts/generate-screenshots.py`. Add `--lang en` or `--lang zh-CN` for one language. The script uses the same Playwright and Chromium setup as the browser tests.
