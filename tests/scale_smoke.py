"""Synthetic cold-read check for a large, disposable Git board."""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from test_board import SCRIPT


def run(tmp):
    os.environ["GIT_TEAM_BOARD_HOME"] = str(tmp)
    sys.path.insert(0, str(SCRIPT.parent))
    import board
    import member_index
    import settings
    import planning
    import storage

    if settings.HOME != tmp.resolve():
        raise RuntimeError("Scale test requires its own settings directory")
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
    archive_count = int(os.environ.get("ARCHIVE_COUNT", "5000"))
    legacy_count = int(os.environ.get("LEGACY_COUNT", "65"))
    for i in range(10000 + archive_count):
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
                id=f"{i + 10000 + archive_count:016x}",
                parents=[key],
                owner="",
                stage="待办",
                note="归档",
            )
            add(storage.event_path(archived), archived)
            history.append(archived)
        card = board.make_card(history, project)
        add(storage.card_path(card), card)
        if card["archived"]:
            link = planning.archive_link(card)
            if i < 10000 + legacy_count:
                # Pre-1.25 links contain just the dependency graph fields.
                for field in ("seq", "priority", "owner", "latest"):
                    del link[field]
            add(planning.archive_path(card["id"]), link)
    board.git("fast-import", "--quiet", data=bytes(stream))
    start = time.perf_counter()
    view = board.snapshot()
    duration = time.perf_counter() - start
    assert len(view["tasks"]) == 10000
    assert not any(t["archived"] or "history" in t for t in view["tasks"])
    start = time.perf_counter()
    board.edit(view["revision"], "note", dict(task=view["tasks"][0]["id"], note="更新"))
    elapsed = time.perf_counter() - start
    head = board.ref(board.LOCAL)
    member_reads = []
    read_events = member_index._events

    def count_new_events(git, paths, sizes):
        member_reads.extend(paths)
        yield from read_events(git, paths, sizes)

    with patch.object(member_index, "_events", count_new_events):
        # Only the new note and its author's initial registration should load.
        board.member_state(board.REPO, head)
        assert len(member_reads) == 2, len(member_reads)
        member_reads.clear()
        board.member_state.cache_clear()
        board.member_state(board.REPO, head)
        assert not member_reads
        print("Member history reads after append: 2, after local cache reload: 0")
    archive_reads = []
    values = storage.values

    def counted(git, paths):
        if paths and next(iter(paths)).startswith("archive/"):
            archive_reads.append(len(paths))
        yield from values(git, paths)

    def page(offset=0, **fields):
        return board.list_page(head, "archive-page", dict(offset=offset, **fields))

    with patch.object(storage, "values", counted):
        start = time.perf_counter()
        first = page()
        cold = time.perf_counter() - start
        assert first["total"] == first["matched"] == archive_count
        assert len(first["items"]) == 30 and first["more"]
        assert all(
            "heads" not in row and "resources" not in row for row in first["items"]
        )
        size = len(json.dumps(first, ensure_ascii=False).encode())
        assert size < 30000
        start = time.perf_counter()
        second = page(30)
        warm = time.perf_counter() - start
        assert sum(archive_reads) == max(0, 60 - (archive_count - legacy_count))
        assert not set(t["id"] for t in first["items"]) & set(
            t["id"] for t in second["items"]
        )
        last = page(archive_count + 100)
        assert len(last["items"]) == (archive_count % 30 or 30)
        assert not last["more"] and max(archive_reads, default=0) <= 30
        archived_id = last["items"][0]["id"]
        assert page(query="#" + archived_id)["matched"] == 1
        start = time.perf_counter()
        assert page(query="任务 10000")["matched"] == 1
        print(
            f"First archive search over {legacy_count} legacy rows: {time.perf_counter() - start:.3f}s"
        )
        assert page(facet="P2")["matched"] == archive_count
        assert (
            max(archive_reads, default=0) <= 300 and sum(archive_reads) == legacy_count
        )
        archive_reads.clear()
        detail = board.dispatch(
            "detail",
            {
                "task": archived_id,
                "revision": "old",
                "opening": True,
                "paged": True,
                "archives": True,
            },
        )
        assert detail["archivedCard"]["id"] == archived_id
        assert len(detail["board"]["tasks"]) == 10000 and archive_reads == [1]
        print(
            f"Archive page cold {cold:.4f}s, cached {warm:.6f}s, JSON {size} bytes. Bounded page, legacy search, stale detail passed."
        )
    assert len(board.snapshot(True)["tasks"]) == 10000 + archive_count
    print(
        f"Active 10000, archived {archive_count}. Cold summary {duration:.3f}s, append {elapsed:.3f}s"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
