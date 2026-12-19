"""Resolve independent task edits from the immutable parent graph, never by clock."""

from __future__ import annotations

import planning

TEXT = ("title", "description")
FIELDS = ("stage", "owner", *planning.DEFAULTS, *TEXT, "archive", "baseline", "adopted")
PATCH = frozenset(("priority", "due", "stage", "cc", *TEXT))


def value(state, key, records, first):
    if key == "archive":
        return state["kind"] == "archive"
    if key in TEXT:
        source = state.get(key + "_revision")
        if source:
            return records[source][key]
        return first["note" if key == "description" else "title"]
    return state.get(key, "")


def ancestors(ids, records):
    seen = set()
    stack = list(ids)
    while stack:
        key = stack.pop()
        if key not in seen:
            seen.add(key)
            stack.extend(records[key].get("parents", ()))
    return seen


def writers(ids, key, records, states, first):
    """Find the last writes, ignoring full snapshots carried by other edits."""
    found, seen = set(), set()
    stack = list(ids)
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        parents = records[node].get("parents", ())
        current = value(states[node], key, records, first)
        if not parents or any(
            value(states[p], key, records, first) != current for p in parents
        ):
            found.add(node)
        else:
            stack.extend(parents)
    # One writer can be an ancestor of a newer writer on another branch.
    older = ancestors(
        (p for w in found for p in records[w].get("parents", ())), records
    )
    return found - older


def reconcile(ids, records, states, first):
    """Return view copies. Preserve all head IDs for the next compare-and-set."""
    rows = [states[i].copy() for i in ids]
    if len(rows) == 1:
        return rows, []
    differences = [
        k
        for k in FIELDS
        if any(
            value(h, k, records, first) != value(rows[0], k, records, first)
            for h in rows[1:]
        )
    ]
    # A transfer can change editing rights. Archive, version decisions and
    # graph changes must not implicitly approve a competing workflow change.
    if any(
        records[row["id"]].get("decision") or records[row["id"]].get("submitted")
        for row in rows
    ):
        return rows, differences or ["stage"]
    if set(differences).intersection(("archive", "owner", "baseline", "adopted")):
        return rows, differences
    conflicts = []
    for key in differences:
        if (
            key in ("parent", "depends_on", "stage")
            and "stage" in differences
            and ("parent" in differences or "depends_on" in differences)
        ):
            conflicts.append(key)
            continue
        sources = writers(ids, key, records, states, first)
        source = states[min(sources)]
        chosen = value(source, key, records, first)
        if any(value(states[i], key, records, first) != chosen for i in sources):
            conflicts.append(key)
            continue
        for row in rows:
            if key in TEXT:
                ref = key + "_revision"
                if ref in source:
                    row[ref] = source[ref]
                else:
                    row.pop(ref, None)
            else:
                row[key] = chosen
    return rows, conflicts
