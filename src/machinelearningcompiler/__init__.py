import argparse
import sys
from enum import StrEnum
from pathlib import Path

from machinelearningcompiler.analyzer import (
    CostSum,
    Program,
    RewriteToUops,
    evaluate,
)
from machinelearningcompiler.common import CompileError
from machinelearningcompiler.parser import Op, OpKind, parse_file
from machinelearningcompiler.uop import AnyUop, Bool
from machinelearningcompiler.viz import show


class Outcome(StrEnum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    REJECTED = "REJECTED"
    OVERBUDGET = "OVERBUDGET"


def analyze_program(source: str) -> Program | CompileError:
    file = parse_file(source)
    if not file:
        return file
    program = Program(file)
    RewriteToUops(program).visit_file()

    return program


def compile_file(path: str, show_graph: bool) -> Outcome:
    data = Path(path).read_bytes()
    if len(data) > 4096:
        return Outcome.OVERBUDGET
    source = data.decode("utf-8", errors="replace")
    program = analyze_program(source)
    if not program:
        print(f"{path}:{program}", file=sys.stderr)
        return Outcome.REJECTED
    if show_graph:
        show(program.names)
    nodes: set[AnyUop] = set()
    todo = list(program.names.values())
    while todo:
        uop = todo.pop()
        if uop in nodes:
            continue
        nodes.add(uop)
        todo.extend(uop.src)
    edges = sum(len(uop.src) for uop in nodes)
    if len(nodes) >= 100 or edges >= 300:
        return Outcome.OVERBUDGET

    if program.diagnostics.errors:
        for error in program.diagnostics.errors:
            print(f"{path}:{error}", file=sys.stderr)
        return Outcome.REJECTED

    last = program.file.bindings[-1]
    last_op = last.rhs
    if not isinstance(last_op, Op):
        return Outcome.REJECTED
    if last_op.kind != OpKind.ASSERT:
        return Outcome.REJECTED
    uop = program.names[last.lhs]

    if CostSum(program).cost(uop) >= 1_000_000:
        return Outcome.OVERBUDGET

    res = evaluate(uop, ())
    assert isinstance(res, Bool)
    if res.v is False:
        return Outcome.MISMATCH

    return Outcome.MATCH


def main() -> None:
    parser = argparse.ArgumentParser(prog="compile")
    parser.add_argument("files", nargs="*")
    parser.add_argument("--show-graph", action="store_true")
    args = parser.parse_args()
    for path in args.files:
        print(f"{compile_file(path, args.show_graph)} {path}")


if __name__ == "__main__":
    main()
