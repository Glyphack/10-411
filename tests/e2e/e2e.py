import re
from typing import cast

import mistletoe
import mistletoe.span_token

import machinelearningcompiler
from machinelearningcompiler import analyze_program

with open("./tests/e2e/validate_syntax.md") as o:
    doc = mistletoe.Document(o)
    assert doc.children is not None
    code_fences = []
    for c in doc.children:
        if not isinstance(c, mistletoe.block_token.CodeFence):
            continue
        if c.language != "uir":
            continue
        code_fences.append(c)

    for c in code_fences:
        text = c.children
        text = cast(
            tuple[mistletoe.span_token.RawText],
            text,
        )
        text = text[0]
        source = text.content

        file = machinelearningcompiler.parse_file(source)

        matched_asserts = []

        # TODO: Do line numbers in the markdown
        # So pasting that into rg would go into the line number
        t = analyze_program(source)

        for e in t.errors:
            error_line = e.node_span.meta.line
            assert_line_number = error_line - 1
            assert_line = file.comments.get(assert_line_number)
            assert (
                assert_line is not None
            ), f"""line {error_line} has an error but there's no assertion above it. Add:
# error: \"{e.message}\""""
            matched_asserts.append(assert_line_number)
            assert assert_line.startswith("#")

            match = re.match(r'^#\s*(\w+):\s*"([^"]*)"$', assert_line)

            if match:
                _, message = match.groups()

            assert message == e.message, f"expected `{message}`, got `{e.message}`"

        for line, comment in file.comments.items():
            if comment.startswith("# error:"):
                assert line in matched_asserts, f"error on line {line} is not matched"
