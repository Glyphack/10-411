import sys

from machinelearningcompiler.analyzer import UopRewrite
from machinelearningcompiler.parser import parse_file
from machinelearningcompiler.viz import show


def main() -> None:
    file = sys.argv[1]
    with open(file, "r") as o:
        content = o.read()
    program = parse_file(content)

    e = UopRewrite()
    e.visit_file(program)
    show(e.names)

    print(f"names: {e.names}")


if __name__ == "__main__":
    main()
