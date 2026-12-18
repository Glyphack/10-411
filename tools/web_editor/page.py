import asyncio
import json
import sys
import traceback
from pathlib import Path

from pyscript import document, when, window  # ty: ignore[import-not-found]
from pyscript.js_modules import graphviz  # ty: ignore[import-not-found]

package = Path.cwd() / "machinelearningcompiler"
package.mkdir(exist_ok=True)
for name, text in json.loads(document.getElementById("sources").textContent).items():
    (package / name).write_text(text)
sys.path.insert(0, str(Path.cwd()))

from machinelearningcompiler import analyze_program
from machinelearningcompiler.viz import to_dot

STORAGE_KEY = "10-411-web-editor"

editor = document.getElementById("editor")
errors = document.getElementById("errors")
graph = document.getElementById("graph")


def show_errors(lines: list[str]):
    errors.textContent = "\n".join(lines) if lines else "No errors"
    errors.classList.toggle("ok", not lines)


def update(renderer):
    text = editor.value
    window.localStorage.setItem(STORAGE_KEY, text)
    try:
        program = analyze_program(text)
        if not program:
            graph.classList.add("stale")
            return show_errors([str(program)])
        svg = renderer.renderSVGElement(to_dot(program.names))
    except Exception:  # noqa: BLE001
        graph.classList.add("stale")
        return show_errors([traceback.format_exc()])
    graph.classList.remove("stale")
    graph.replaceChildren(svg)
    show_errors([str(e) for e in program.diagnostics.errors])


async def start():
    renderer = await graphviz.instance()
    saved = window.localStorage.getItem(STORAGE_KEY)
    if isinstance(saved, str):
        editor.value = saved
    when("input", "#editor")(lambda event: update(renderer))
    update(renderer)


asyncio.ensure_future(start())
