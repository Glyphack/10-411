from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum, auto
from pathlib import Path
from typing import cast

import mistletoe
import mistletoe.block_token
import mistletoe.span_token
import pytest

from machinelearningcompiler import analyze_program
from machinelearningcompiler.analyzer import evaluate, infer_type
from machinelearningcompiler.uop import Assert

CONTEXT_LINES = 2


class ChangeKind(StrEnum):
    ADD = auto()
    CHANGE = auto()
    REMOVE = auto()


@dataclass
class Change:
    kind: ChangeKind
    path: Path
    line: int
    text: str
    reason: str

    def show(self, lines: list[str]) -> str:
        i = self.line - 1
        out = [f"{self.path}:{self.line}: {self.reason}"]
        for n in range(max(0, i - CONTEXT_LINES), i):
            out.append(f"  {n + 1:4} {lines[n].rstrip()}")
        if self.kind != ChangeKind.ADD:
            out.append(f"- {self.line:4} {lines[i].rstrip()}")
        if self.kind != ChangeKind.REMOVE:
            out.append(f"+      {self.text}")
        after = i if self.kind == ChangeKind.ADD else i + 1
        for n in range(after, min(len(lines), after + CONTEXT_LINES)):
            out.append(f"  {n + 1:4} {lines[n].rstrip()}")
        return "\n".join(out)

    def apply(self, lines: list[str]):
        i = self.line - 1
        match self.kind:
            case ChangeKind.ADD:
                lines.insert(i, self.text + "\n")
            case ChangeKind.CHANGE:
                lines[i] = self.text + "\n"
            case ChangeKind.REMOVE:
                del lines[i]


CHANGES = pytest.StashKey[list[Change]]()


@dataclass
class Block:
    path: Path
    fence_line: int
    source: str
    runs_asserts: bool
    changes: list[Change] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def check(self):
        program = analyze_program(self.source)
        if not program:
            self.failures.append(f"{self.path}:{self.fence_line}: {program}")
            return
        comments = program.file.comments
        matched = []

        for e in program.diagnostics.errors:
            error_line = e.line
            assert error_line is not None
            comment_line = error_line - 1
            comment = comments.get(comment_line, "")
            expected = f'# error: "{e.message}"'

            if not comment.startswith("# error:"):
                self.changes.append(
                    Change(
                        ChangeKind.ADD,
                        self.path,
                        self.fence_line + error_line,
                        expected,
                        "this line has an error but no `# error:` comment above it",
                    )
                )
                continue

            matched.append(comment_line)
            if comment.rstrip() == expected:
                continue
            self.changes.append(
                Change(
                    ChangeKind.CHANGE,
                    self.path,
                    self.fence_line + comment_line,
                    expected,
                    "the error is different from the `# error:` comment",
                )
            )

        for line, comment in comments.items():
            if not comment.startswith("# error:") or line in matched:
                continue
            self.changes.append(
                Change(
                    ChangeKind.REMOVE,
                    self.path,
                    self.fence_line + line,
                    "",
                    "this `# error:` comment expects an error on the next line, "
                    "but there is none",
                )
            )

        for line, comment in comments.items():
            if not comment.startswith("# type("):
                continue
            name = comment[len("# type(") : comment.find(")")].lstrip("%")
            expected = comment.split("`")[1]
            uop = program.names.get(name)
            if uop is None:
                self.failures.append(
                    f"{self.path}:{self.fence_line + line}: "
                    f"the `# type` comment names %{name}, which is not defined"
                )
                continue
            got = str(infer_type(uop))
            if got == expected:
                continue
            self.changes.append(
                Change(
                    ChangeKind.CHANGE,
                    self.path,
                    self.fence_line + line,
                    comment.rstrip().replace(f"`{expected}`", f"`{got}`"),
                    f"%{name} has type `{got}`, the comment says `{expected}`",
                )
            )

        if not self.runs_asserts or program.diagnostics.errors:
            return
        for b in program.file.bindings:
            uop = program.names.get(b.lhs)
            if not isinstance(uop, Assert):
                continue
            got = evaluate(uop.value, ())
            want = evaluate(uop.expected, ())
            if got == want:
                continue
            line = self.fence_line + program.file.node_spans[b.node_id].meta.line
            self.failures.append(
                f"{self.path}:{line}: assert failed, got {got}, expected {want}"
            )


class BlockFailed(Exception):
    pass


class BlockItem(pytest.Item):
    def __init__(self, *, block: Block, **kwargs):
        super().__init__(**kwargs)
        self.block = block

    def runtest(self):
        self.block.check()
        if self.config.getoption("update") or self.config.getoption("update_all"):
            self.config.stash[CHANGES].extend(self.block.changes)
            self.block.changes = []
        if self.block.changes or self.block.failures:
            raise BlockFailed

    def repr_failure(self, excinfo: pytest.ExceptionInfo[BaseException], style=None):
        if not isinstance(excinfo.value, BlockFailed):
            return super().repr_failure(excinfo, style)
        lines = self.path.read_text().splitlines()
        changes = sorted(self.block.changes, key=lambda c: c.line)
        parts = [c.show(lines) for c in changes] + self.block.failures
        if self.block.changes:
            parts.append(
                "Run pytest with --update to review these changes "
                "or --update-all to apply them."
            )
        return "\n\n".join(parts)

    def reportinfo(self):
        return self.path, self.block.fence_line - 1, self.name


class MarkdownFile(pytest.File):
    def collect(self) -> Iterator[BlockItem]:
        with open(self.path) as o:
            doc = mistletoe.Document(o)
        assert doc.children is not None
        lines = self.path.read_text().splitlines()
        heading = "block"

        for c in doc.children:
            line = c.line_number  # ty: ignore[missing-attribute]
            if isinstance(c, mistletoe.block_token.Heading):
                heading = lines[line - 1].lstrip("#").strip().replace("`", "")
                continue
            if not isinstance(c, mistletoe.block_token.CodeFence):
                continue
            if c.language not in ("uir", "uir-file"):
                continue
            text = cast(tuple[mistletoe.span_token.RawText], c.children)[0]
            block = Block(
                self.path.relative_to(self.config.rootpath),
                line,
                text.content,
                c.language == "uir-file",
            )
            yield BlockItem.from_parent(
                self, name=f"{heading}[line {line}]", block=block
            )


def pytest_addoption(parser: pytest.Parser):
    group = parser.getgroup("snapshots", "markdown snapshot tests")
    group.addoption(
        "--update",
        action="store_true",
        help="review each markdown snapshot change one by one",
    )
    group.addoption(
        "--update-all",
        action="store_true",
        help="apply every markdown snapshot change",
    )


def pytest_configure(config: pytest.Config):
    config.stash[CHANGES] = []


def pytest_collect_file(parent: pytest.Collector, file_path: Path):
    if file_path.suffix != ".md":
        return None
    return MarkdownFile.from_parent(parent, path=file_path)


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
):
    changes = sorted(config.stash[CHANGES], key=lambda c: (c.path, c.line))
    if not changes:
        return
    review = config.getoption("update")
    if review:
        capture = config.pluginmanager.getplugin("capturemanager")
        capture.suspend_global_capture(in_=True)

    terminalreporter.section("snapshot updates")
    files = {
        c.path: (config.rootpath / c.path).read_text().splitlines(keepends=True)
        for c in changes
    }
    accepted: list[Change] = []
    for c in changes:
        terminalreporter.write_line("")
        terminalreporter.write_line(c.show(files[c.path]))
        if review and input("Apply? [y/N] ").strip().lower() != "y":
            continue
        accepted.append(c)

    for c in sorted(accepted, key=lambda c: c.line, reverse=True):
        c.apply(files[c.path])
    for path in {c.path for c in accepted}:
        (config.rootpath / path).write_text("".join(files[path]))
    terminalreporter.write_line("")
    terminalreporter.write_line(
        f"Applied {len(accepted)} of {len(changes)} snapshot changes."
    )
