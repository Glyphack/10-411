import sys

from machinelearningcompiler.analyzer import Program, RewriteToUops
from machinelearningcompiler.parser import parse_file
from machinelearningcompiler.viz import show


def analyze_program(source) -> Program:
    file = parse_file(source)
    program = Program(file)
    RewriteToUops(program).visit_file()

    return program


def main() -> None:
    file = sys.argv[1]
    show_graph = sys.argv[2] == "--show-graph" if len(sys.argv) > 2 else False
    with open(file, "r") as o:
        content = o.read()

    e = analyze_program(content)
    if show_graph:
        show(e.names)


if __name__ == "__main__":
    main()
