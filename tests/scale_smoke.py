"""Synthetic cold-read check for a large, disposable Git board."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from test_board import SCRIPT


def run(tmp):
    os.environ["GIT_TEAM_BOARD_HOME"] = str(tmp)
    sys.path.insert(0, str(SCRIPT.parent))
    import board
    import settings
    import storage

    settings.save(
        dict(url=str(tmp), name="Demo", email="demo@example.org", branch="demo")
    )
    board.connect()
    stream = bytearray(
        b"commit refs/team-board/local\ncommitter Demo <demo@example.org> 1797219685 +0000\ndata 4\nseed\n"
    )

    def add(path, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        stream.extend(
            f"M 100644 inline {path}\ndata {len(data)}\n".encode() + data + b"\n"
        )

    meta = dict(
        version=1, author="Demo", by=board.identity(), at="2026-12-14T01:01:01+00:00"
    )
    project = dict(
        **meta,
        kind="project",
        seq=1,
        id="f" * 16,
        name="产品",
        stages=list(board.STAGES),
    )
    add(storage.projection(project)[0], project)
    add(storage.event_path(project), project)
    add("board-format.json", {"format": "git-team-board", "version": 1})
    for i in range(15000):
        key = f"{i % 256:02x}{i:014x}"
        event = dict(
            **meta,
            kind="create",
            seq=i + 2,
            project=project["id"],
            id=key,
            title=f"任务 {i}",
            note="背景与验收记录" * 100,
            owner="",
            stage="待办",
        )
        add(storage.event_path(event), event)
        history = [event]
        if i >= 10000:
            archived = dict(
                **meta,
                kind="archive",
                seq=i + 3,
                task=key,
                id=f"{i + 15000:016x}",
                parents=[key],
                owner="",
                stage="待办",
                note="归档",
            )
            add(storage.event_path(archived), archived)
            history.append(archived)
        card = board.make_card(history, project)
        add(storage.card_path(card), card)
    board.git("fast-import", "--quiet", data=bytes(stream))
    start = time.perf_counter()
    view = board.snapshot()
    duration = time.perf_counter() - start
    assert len(view["tasks"]) == 10000
    assert not any(t["archived"] or "history" in t for t in view["tasks"])
    start = time.perf_counter()
    board.edit(view["revision"], "note", dict(task=view["tasks"][0]["id"], note="更新"))
    elapsed = time.perf_counter() - start
    assert len(board.snapshot(True)["tasks"]) == 15000
    print(
        f"Active 10000, archived 5000. Cold summary {duration:.3f}s, append {elapsed:.3f}s"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
