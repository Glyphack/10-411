import argparse
import sys
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path
from typing import cast

import mistletoe
import mistletoe.span_token

from machinelearningcompiler import analyze_program
from machinelearningcompiler.analyzer import infer_type

CONTEXT_LINES = 2


class ActionKind(StrEnum):
    ADD = auto()
    CHANGE = auto()
    REMOVE = auto()


@dataclass
class SnapshotAction:
    kind: ActionKind
    path: Path
    line: int
    text: str
    reason: str

    def show(self, lines: list[str]):
        i = self.line - 1
        print(f"\n{self.path}:{self.line}: {self.reason}")
        for n in range(max(0, i - CONTEXT_LINES), i):
            print(f"  {n + 1:4} {lines[n]}", end="")
        if self.kind != ActionKind.ADD:
            print(f"- {self.line:4} {lines[i]}", end="")
        if self.kind != ActionKind.REMOVE:
            print(f"+      {self.text}")
        after = i if self.kind == ActionKind.ADD else i + 1
        for n in range(after, min(len(lines), after + CONTEXT_LINES)):
            print(f"  {n + 1:4} {lines[n]}", end="")

    def apply(self, lines: list[str]):
        i = self.line - 1
        match self.kind:
            case ActionKind.ADD:
                lines.insert(i, self.text + "\n")
            case ActionKind.CHANGE:
                lines[i] = self.text + "\n"
            case ActionKind.REMOVE:
                del lines[i]


parser = argparse.ArgumentParser()
parser.add_argument(
    "--update", action="store_true", help="review each snapshot change one by one"
)
parser.add_argument(
    "--update-all", action="store_true", help="apply every snapshot change"
)
args = parser.parse_args()

actions: list[SnapshotAction] = []
for path in sorted(Path("tests/e2e").glob("*.md")):
    with open(path) as o:
        doc = mistletoe.Document(o)
    assert doc.children is not None

    for c in doc.children:
        if not isinstance(c, mistletoe.block_token.CodeFence):
            continue
        if c.language != "uir":
            continue

        text = cast(tuple[mistletoe.span_token.RawText], c.children)[0]
        source = text.content
        fence_line = c.line_number  # ty: ignore[missing-attribute]

        t = analyze_program(source)
        comments = t.file.comments
        matched_asserts = []

        for e in t.diagnostics.errors:
            error_line = e.node_span.meta.line
            assert_line_number = error_line - 1
            assert_line = comments.get(assert_line_number, "")
            expected = f'# error: "{e.message}"'

            if not assert_line.startswith("# error:"):
                actions.append(
                    SnapshotAction(
                        ActionKind.ADD,
                        path,
                        fence_line + error_line,
                        expected,
                        f"line has an error but no assertion above it, add: {expected}",
                    )
                )
                continue

            matched_asserts.append(assert_line_number)
            if assert_line.rstrip() == expected:
                continue
            actions.append(
                SnapshotAction(
                    ActionKind.CHANGE,
                    path,
                    fence_line + assert_line_number,
                    expected,
                    f"assertion does not match the error, change to: {expected}",
                )
            )

        for line, comment in comments.items():
            if not comment.startswith("# error:") or line in matched_asserts:
                continue
            actions.append(
                SnapshotAction(
                    ActionKind.REMOVE,
                    path,
                    fence_line + line,
                    "",
                    "asserted error did not happen on the next line, remove it",
                )
            )

        for line, comment in comments.items():
            if comment.startswith("# type("):
                start = len("# type(")
                end = comment.find(")")
                name = comment[start:end]
                name = name.lstrip("%")
                uop = t.names[name]
                ty = infer_type(t, uop)
                expected = comment.split("`")[1]

                if str(ty) != expected:
                    actions.append(
                        SnapshotAction(
                            ActionKind.CHANGE,
                            path,
                            fence_line + line,
                            expected,
                            f"type mismatch. Expected: `{expected}` Got: `{ty}`",
                        )
                    )


actions.sort(key=lambda a: (a.path, a.line))

if not args.update and not args.update_all:
    for a in actions:
        print(f"{a.path}:{a.line}: {a.reason}")
    if not actions:
        sys.exit(0)
    print(
        f"\n{len(actions)} mismatches. "
        "Run with --update to review them or --update-all to apply all of them."
    )
    sys.exit(1)

files = {a.path: a.path.read_text().splitlines(keepends=True) for a in actions}
accepted: list[SnapshotAction] = []
for a in actions:
    if args.update:
        a.show(files[a.path])
        if input("Apply? [y/N] ").strip().lower() != "y":
            continue
    accepted.append(a)

for a in sorted(accepted, key=lambda a: a.line, reverse=True):
    a.apply(files[a.path])
for path in {a.path for a in accepted}:
    path.write_text("".join(files[path]))
print(f"Applied {len(accepted)} of {len(actions)} snapshot changes.")
