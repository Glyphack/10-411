import shutil
import subprocess
import tempfile
import webbrowser
from pathlib import Path

from machinelearningcompiler.uop import AnyUop


def to_dot(names: dict[str, AnyUop]) -> str:
    order, seen = [], set()

    def walk(u):
        if id(u) in seen:
            return
        seen.add(id(u))
        for s in u.src:
            walk(s)
        order.append(u)

    for u in names.values():
        walk(u)

    num = {id(u): i for i, u in enumerate(order)}

    out = [
        "digraph uops {",
        "  rankdir=BT;",
        '  node [shape=box, fontname="monospace"];',
    ]
    for i, u in enumerate(order):
        text = str(u.kind) if u.arg in (None, {}) else f"{u.kind}\\n{u.arg!r}"
        text = text.replace('"', "'")
        out.append(f'  n{i} [label="{text}"];')
        for pos, s in enumerate(u.src):
            out.append(f'  n{num[id(s)]} -> n{i} [label="{pos}"];')
    out.append("}")
    return "\n".join(out)


def show(
    names: dict[str, AnyUop], path: str | None = None, open_viewer: bool = True
) -> Path:
    if shutil.which("dot") is None:
        raise RuntimeError("Graphviz is not installed: the `dot` command was not found")
    if path is None:
        path = tempfile.mkstemp(prefix="uops_", suffix=".svg")[1]
    out = Path(path)
    subprocess.run(
        ["dot", "-Tsvg", "-o", str(out)],
        input=to_dot(names),
        text=True,
        check=True,
    )
    if open_viewer:
        webbrowser.open(out.resolve().as_uri())
    return out
