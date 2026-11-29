import sys

from machinelearningcompiler.analyzer import UopRewrite
from machinelearningcompiler.parser import parse_file
from machinelearningcompiler.viz import show


def analyze_program(source):
    program = parse_file(source)

    e = UopRewrite(program)
    e.visit_file()

    return e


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
