#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
command -v codex >/dev/null
command -v git >/dev/null
python3 -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ required"'
target="$HOME/.local/share/kapok-team"
python3 -B "$root/plugins/git-team-board/skills/team-board/scripts/updater.py" install "$@"
python3 - "$target" <<'PY'
from pathlib import Path
import sys,shlex
path=Path.home()/".local/bin/team-board"
path.parent.mkdir(parents=True,exist_ok=True)
if path.is_symlink() or (path.exists() and not path.read_text().startswith("#!/bin/sh\n# git-team-board\n")):
    raise SystemExit(f"保留现有的 {path}，请用插件内的 scripts/board.py")
entry=Path(sys.argv[1])/"plugins/git-team-board/skills/team-board/scripts/board.py"
path.write_text('#!/bin/sh\n# git-team-board\nexec python3 -B '+shlex.quote(str(entry))+' "$@"\n')
path.chmod(0o755)
print(path)
PY
