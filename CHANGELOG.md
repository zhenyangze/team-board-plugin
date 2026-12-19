# Changelog

[English guide](README.md) · [简体中文指南](README.zh-CN.md)

## 1.28.1 — 2026-12-19

- Recover missing team registrations from Git history and restore their original directory entries on the next write, including merges.
- Include project participants from active and archived work in Access, assignee and CC searches and the CLI. Preserve project aliases, role checks and strict assignment.
- Cache participant summaries locally and process new events incrementally.

## 1.28.0 — 2026-12-19

- Add optional project auto-archiving under Access and through the `auto-archive` CLI command. Keep existing projects off until an owner or administrator enables retention.
- Recheck permissions and completion against Git before each batch. Run daily while a board service is active, avoid duplicate notifications and restart retention after restoration.
- Reuse Git archive summaries across active edits and limit live dependency calculations to connected tasks.

## 1.27.0 — 2026-12-19

- Create a task with only a title. Choose a fix, a report or a custom goal now or before submission. Optional acceptance criteria include editable suggestions.
- Submit evidence through the UI, drag and drop, `submit`, `progress … review` or legacy `complete`. These actions leave the task open until the creator or an administrator reviews the current submission.
- Approve online or return with a reason. A stale decision cannot close a newer version. Count accepted work for the submitter and preserve the reviewer's identity in history.
- Existing tasks keep their state. Upgrade all writers to use the same checks.

## 1.26.0 — 2026-12-18

- Keep one assignee and select multiple CC recipients from the task form or details. Review the count on cards and identify copies in the inbox.
- Store the list in Git across handoffs, archive and restore. Deliver one copy per person for task updates and new comments, excluding the author.
- Use repeated `--cc` options with `create` or `change`. Use `change --clear-cc` to remove all recipients. Existing tasks start with an empty list.

## 1.25.0 — 2026-12-18

- Browse archived tasks in compact rows. Filter by project, priority, blocked status or subtask, search all pages, and jump to a page.
- Keep only 30 summaries in the browser. Reuse the filtered order and fetch individual archive cards for details and restoration.
- Read existing archives without migration. Cache compact summaries from older cards in bounded batches for search.

## 1.24.0 — 2026-12-18

- Check for new registrations when opening Access. Highlight new teammates and keep search, focus and pagination during sync.
- Show unlisted members and project members separately, with independent counts and role controls.
- Sync display name changes from Repository settings and the CLI. Preserve existing Git caches, credentials, project aliases and alert preferences. Warn about rejected registrations and competing names.

## 1.23.0 — 2026-12-18

- Merge independent changes to the same task across Git histories. Keep the original events and show conflicting fields in the CLI and browser.
- Preserve drafts when a teammate edits the same field. Review conflicting titles, descriptions, stages, priorities and dates separately.
- Publish a claim before recording local success, including a claim through **Start**. Retry competing pushes with a short randomized delay and recheck permissions on exclusive actions.
- Fetch the latest archive state before restoring a task from the CLI.

## 1.22.0 — 2026-12-17

- Drag editable cards between columns on a project board or in My tasks. Scroll at the edges, see the destination highlighted and find the moved card even in a long column.
- Add notes and attachments when submitting for review. Choose the exact stage when a personal column represents multiple project stages.
- Check permissions, dependencies and task versions against Git before publishing a move. Rejected drops leave no pending move to replay.
- Keep inbox alerts clear of Sync now and hide them while dragging a card.

## 1.21.1 — 2026-12-17

- Drop files or folders anywhere in the new task or subtask dialog. Add more files in batches, check the total size and remove individual files before creating the task.
- Preserve relative paths for prototypes, skip duplicate paths with a warning and keep existing attachments when a new batch exceeds the 20 MiB total.

## 1.21.0 — 2026-12-16

- Show new Git inbox messages in the board. Open a task, comment or direct message from a single banner, or open the inbox for a batch.
- Add device-specific quiet hours, category filters, optional count-only desktop alerts, sound and background checks. Use Inbox → Alert settings or `team-board alerts`.
- Deduplicate across windows on the same connection. Ignore historical messages on the first successful check and keep read receipts independent.

## 1.20.1 — 2026-12-16

- Show compact inbox rows with links to tasks, comments and full messages. Keep read and archive controls on each row.
- Split My tasks into Open, In progress, In review and Done. Share the project board density setting, keep independent scrolling and add stage shortcuts on narrow screens.

## 1.20.0 — 2026-12-16

- Make assignments and transfers effective immediately, including previous unanswered requests. Preserve stages, unread messages and historical receipts. Focus now uses `incoming` for work assigned by others in the first stage. The `waiting` filter has been removed.
- Edit task titles, descriptions and acceptance criteria from the web or CLI. Keep the original event, read historical edits and check competing updates before merging.
- `context TID --description` now exports the current description. Use `--original-description` to export the text recorded at creation.
- Format Markdown using the toolbar and optional live preview. Keep the same source for CLI workflows.
- Use a compact repository header across personal and project pages.

## 1.19.1 — 2026-12-16

- Keep the project tabs aligned when switching between the board, library, reports and member permissions, including on narrow screens.

## 1.19.0 — 2026-12-16

- Count Unicode characters and keep oversized drafts intact. Speed up multiline pastes, preserve indentation and offer reversible text attachments before submission.
- Keep task creation controls visible, bound code scrolling, and add local highlighting and copying of fenced code.
- Read notes via `--note-file` or `--note-stdin`, opt into `--note-as-attachment` for create and change, and export the original task description with `context TID --description`.

## 1.18.0 — 2026-12-15

- Mark only the unread messages in the loaded, filtered list. Keep the remaining messages unread, including when the first page contains a mix of read and unread messages.
- Page inbox and archived tasks in batches of 30. Search every result, reuse unchanged Git subtrees, compress large browser responses and update message receipts without refreshing the whole board.
- Keep personal navigation within reach, search and pin projects, and use a collapsible project picker on small screens. Preserve the reading position when loading more and load each My Tasks column independently.

## 1.17.0 — 2026-12-15

- Register each teammate's name and email in Git on connection. Search by name or email when assigning work, and confirm unfamiliar addresses in the browser.
- Let project owners restrict new assignments and claims to listed members with write access. Preserve existing assignments and keep the default open for existing projects.
- Add CLI member search, exact name resolution and project display names. Reject ambiguous matches and check current permissions before assigning.
- Open tasks consistently when a member joins during the initial sync.

## 1.16.1 — 2026-12-15

- Keep the close button in the upper-right corner of the task dialog across both panes, with a larger touch target on phones. Closing still checks for unsaved drafts.

## 1.16.0 — 2026-12-15

- Open tasks in a reading view with the description, attachment version and latest handoff. Show the next action based on project stages, assignment and permissions.
- Edit individual fields, attach files or transfer work on demand. Keep automatic field summaries in the activity log and retain drafts when a teammate changes the task.
- Keep actions visible on narrow screens and refresh the English and Chinese task screenshots.

## 1.15.0 — 2026-12-15

- Update or unlink a single task attachment in the browser or CLI. Reuse unchanged Git files, retain relative paths and preserve approval and adoption.
- Preview and download historical versions from the file menu. Resolve shared HTML files against the selected revision and include unchanged assets in every version of the ZIP.
- Check current roles and task heads before changing files. Reject stale edits, extension changes and identical replacements.

## 1.14.0 — 2026-12-15

- Open an HTML task attachment with its own version of styles, scripts, images and linked pages. Switch between phone, desktop and sidebar sizes. Standalone library HTML remains static.
- Browse visible Excel sheets in workbook order and PowerPoint slides in presentation order. Show tables and embedded images in Word and PowerPoint previews.
- Fit PDF pages to the sidebar. Use local Poppler when the browser has no PDF viewer. Original downloads and CLI preview output formats remain available.

## 1.13.0 — 2026-12-14

- Collapse long attachment lists and compare uploads by relative path. Download one version or all task files as a ZIP in the browser or CLI.
- Keep product approval and developer adoption separate. Highlight new uploads without silently changing the version in use. Include version IDs and exact ZIP commands in copied context.
- Preserve relative asset paths with Add folder or `--file-root`. Historical task uploads are grouped on read.

## 1.12.0 — 2026-12-14

- Browse typed file icons and folder counts in a compact library. Search across folders, filter by type, sort, jump to pages and return to prior results. Linked folder previews also page through 50 entries at a time.
- Copy an agent brief from the task card or details, or print it with `team-board context TID --prompt`. Saved excerpts include delivery evidence, visible comments and portable attachment references. A manual copy dialog handles blocked clipboard access.

## 1.11.0 — 2026-12-14

- Project boards open in Compact view. Switch to Standard for handoff summaries. The UI and `team-board density compact|standard` share a local preference across projects.
- Scroll and load cards independently by stage. Keep column headings visible and preserve reading position when switching density.
- Find tasks by assignee or short ID, including cards beyond the first 30 in each stage.

## 1.10.0 — 2026-12-14

- The skill includes task inputs selected by name or local path, even when they were never uploaded to the conversation. It retrieves shared copies by resource ID on other devices.
- Capture CLI task files before waiting for synchronization. Replace matching absolute input paths in titles and notes with filenames.
- Verify linked files with `context --verify-files` or during export. New uploads include SHA-256 checksums. Existing files retain Git object ID verification.

## 1.9.0 — 2026-12-14

- Create tasks and subtasks with original screenshots and files in one Git commit. The Codex skill now checks the returned attachments against the card before reporting success.
- Added a multi-file picker to the creation form and repeatable `--file` options to `create` and `change`. Repair existing cards with `change --expected` while preserving their assignment and workflow stage.

## 1.8.0 — 2026-12-14

- Added opt-in daily updates from the plugin's GitHub `main` branch, with manual controls in Repository settings and `team-board update`.
- Compare package contents even when the version stays the same. Skip unrelated commits, preserve local edits and check the staged CLI before switching versions.
- Keep board repositories and update settings separate. Preserve the running server's frontend during updates and restore previous plugin files on registration failure.

## 1.7.0 — 2026-12-14

- The Codex skill now maintains the assigned card during explicit board work, from starting development through review or verified completion. It handles subtasks individually and reports Git sync status.
- Added `progress` for starting work, recording milestones, reporting blockers, resuming work and requesting review with evidence. Routine notes preserve task versions. Review always leaves the task open.
- Added the current identity and suggested project stages to `context`. Ambiguous stage names keep the card in place. Online assignment checks and expected task versions guard against stale edits.

## 1.6.0 — 2026-12-14

- Added `complete`, `handoff`, and `context` for verified deliveries and cross-session task recovery.
- Grouped delivery notes, attachments, task changes, and notifications into one Git commit. Added version checks, file validation, and offline retry coverage.
- Added bilingual delivery forms and attachment previews in task history. Updated the Codex skill to collect task-specific evidence and authorized outputs.

## 1.5.1 — 2026-12-14

- Made English the default GitHub guide and retained the full [Simplified Chinese guide](README.zh-CN.md).
- Updated the plugin name shown in Codex and its descriptions in both manifests. The install ID remains `git-team-board@kapok-team`.
- Rewrote the Codex skill in English. It follows the user's language for replies and new content while preserving existing text and stored stage names.
- Clarified that `library --task` includes resources from visible comments. Board data and the CLI are unchanged.

## 1.5.0 — 2026-12-14

- Added nested subtask navigation and separate views for discussion, handoffs, resources, and activity.
- Added replies, mentions, reactions, attachments, version checks, and author-only edits and withdrawals.
- Kept drafts open during background updates and linked inbox notifications to individual comments.

## 1.4.0 — 2026-12-14

- Added Focus, assignment receipts, project-scoped inbox actions, and checks for tasks affected by archiving.

## 1.3.0 — 2026-12-14

- Added a preview sidebar for documents, isolated HTML, images, audio, and video, with original file downloads.

## 1.2.1 — 2026-12-14

- Added CLI queries for effective project roles and task-linked library items.

## 1.2.0 — 2026-12-14

- Added task links, priorities, deadlines, project libraries, roles, contributor reports, and English and Simplified Chinese interfaces.

## 1.1.0 — 2026-12-14

- Added synchronization on save and support for more Git remote formats.

## 1.0.1 — 2026-12-14

- Introduced Git-backed projects, task handoffs, and personal notifications for Codex.
