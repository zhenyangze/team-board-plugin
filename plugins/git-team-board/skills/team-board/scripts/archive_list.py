"""Read bounded archive pages without hydrating the archived task graph."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re

import planning
import storage

PAGE_SIZE = 30
COLUMNS = ("id", "project", "title", "owner", "priority", "archived", "stage", "latest")


@dataclass
class Archive:
    tree: str
    files: set[str]
    legacy: dict

    def load_missing(self, git, paths, links):
        # Older boards have no owner, priority or latest note in their links.
        # Keep only small summaries, never the decoded heads or task history.
        missing = [
            p
            for p in paths
            if p not in self.legacy and "latest" not in links.get(p, {})
        ]
        for start in range(0, len(missing), 300):
            # Size-check only the blobs we actually need. Keep path arguments
            # under platform limits even during a repository-wide search.
            chunk = missing[start : start + 300]
            sizes = {}
            files = storage.files(
                git,
                self.tree,
                *(p.removeprefix("archive/") for p in chunk),
                sizes=sizes,
            )
            # A page reads at most 30 cards. For broad legacy searches bound
            # memory by bytes, avoiding one Git process per 30 tiny blobs.
            batch = {}
            size = 0
            for path, oid in files.items():
                if batch and size + sizes[path] > 512 * 1024:
                    self._read(git, batch)
                    batch = {}
                    size = 0
                batch["archive/" + path] = oid
                size += sizes[path]
            self._read(git, batch)

    def _read(self, git, batch):
        for path, _, card in storage.values(git, batch):
            if storage.card_path(card) != path or not card["archived"]:
                raise ValueError("任务路径错误")
            self.legacy[path] = planning.archive_link(card)


@lru_cache(maxsize=1)
def _index(git, tree):
    # Listing names avoids opening every archived blob for its size.
    files = set()
    if tree:
        for path in git("ls-tree", "-r", "--name-only", tree).decode().splitlines():
            if not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}/[a-f0-9]{16}/tasks/[a-f0-9]{2}/[a-f0-9]{16}\.json",
                path,
            ):
                raise ValueError("任务路径错误")
            files.add("archive/" + path)
    return Archive(tree, files, {})


def index(git, head):
    tree = git("ls-tree", head, "--", "archive").split() if head else []
    return _index(git, tree[2].decode() if tree else "")


@dataclass
class Selection:
    archive: Archive
    links: dict
    paths: list[str]
    completed: int | None

    def page(self, git, offset: int) -> dict:
        matched = len(self.paths)
        # Restoring the last item on the last page can remove that page.
        offset = min(offset, max(0, (matched - 1) // PAGE_SIZE * PAGE_SIZE))
        selected = self.paths[offset : offset + PAGE_SIZE]
        self.archive.load_missing(git, selected, self.links)
        items = []
        for path in selected:
            row = self.archive.legacy.get(path) or self.links[path]
            items.append({k: row[k] for k in COLUMNS})
        return dict(
            items=items,
            total=len(self.archive.files),
            completed=self.completed,
            matched=matched,
            more=offset + len(items) < matched,
            offset=offset,
            size=PAGE_SIZE,
        )


def select(git, head, view, project, facet, query, me, my_name):
    archive = index(git, head)
    links = {storage.card_path(t): t for t in view["archived_links"]}
    projects = {p["id"]: p for p in view["projects"]}
    prefix = query[1:] if re.fullmatch(r"#[a-f0-9]{1,16}", query) else ""
    candidates = [
        path
        for path in archive.files
        if (not project or path.split("/")[2] == project)
        and (not prefix or path.rsplit("/", 1)[-1].startswith(prefix))
    ]

    def matches(path):
        card = archive.legacy.get(path) or links[path]
        if facet and not (
            facet == card["priority"]
            or (facet == "child" and card["parent"])
            or (facet == "blocked" and links.get(path, {}).get("blocked"))
        ):
            return False
        if not query or prefix:
            return True
        p = projects[card["project"]]
        email = card["owner"]
        name = (
            p["member_names"].get(email)
            or view["directory"].get(email)
            or p.get("participants", {}).get(email)
            or (my_name if email == me else "")
        )
        return (
            query
            in " ".join(
                (
                    "#" + card["id"],
                    card["title"],
                    card["latest"]["note"],
                    p["name"],
                    card["archived"],
                    email,
                    name,
                )
            ).lower()
        )

    if facet or (query and not prefix):
        archive.load_missing(git, candidates, links)
        candidates = [p for p in candidates if matches(p)]
    # Never change ordering as old summaries enter the cache.
    candidates.sort(
        key=lambda path: (path.split("/")[1], links.get(path, {}).get("seq", 0), path),
        reverse=True,
    )
    completed = (
        sum(t["completed"] for t in links.values())
        if len(links) == len(archive.files)
        else None
    )
    return Selection(archive, links, candidates, completed)
