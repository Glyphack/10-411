import textwrap
from dataclasses import dataclass

import pytest

from machinelearningcompiler import analyze_program
from machinelearningcompiler.analyzer import CostSum


@dataclass
class CostCase:
    name: str
    source: str
    cost: int


def add_chain(lines: int) -> CostCase:
    source = ["%a0 = add 1 1"]
    source += [f"%a{k} = add %a{k - 1} %a{k - 1}" for k in range(1, lines + 1)]
    source.append(f"%t = assert %a{lines} {2 ** (lines + 1)}")
    return CostCase(f"{lines} adds in a chain", "\n".join(source), lines + 1)


def nested_calls(levels: int) -> CostCase:
    source = [
        "%x = param [] slot=0 dtype=i32 addrspace=ALU",
        "%a = add %x 1",
        "%b = add 1 %x",
        "%f1 = add %x 3",
    ]
    for k in range(2, levels + 1):
        source += [
            f"%c{k} = call %f{k - 1} %a",
            f"%d{k} = call %f{k - 1} %b",
            f"%f{k} = add %c{k} %d{k}",
        ]
    source += [
        f"%v = call %f{levels} 0",
        f"%t = assert %v {2 ** (levels - 1) * (levels + 2)}",
    ]
    # C(f1) = 2 and C(fk) = 6 + 2 C(fk-1), so C(fk) = 2^(k+2) - 6.
    return CostCase(
        f"{levels} levels of calls", "\n".join(source), 2 ** (levels + 2) - 5
    )


CASES = [
    CostCase(
        "one add",
        """
%a = add 2 3
%t = assert %a 5
""",
        1,
    ),
    CostCase(
        "shared node counts once",
        """
%a = add 2 4
%m = mul %a %a
%t = assert %m 36
""",
        2,
    ),
    CostCase(
        "two different nodes",
        """
%a = add 2 4
%b = add 3 3
%m = mul %a %b
%t = assert %m 36
""",
        3,
    ),
    CostCase(
        "call counts its body once",
        """
%f = add 1 2
%v = call %f
%t = assert %v 3
""",
        2,
    ),
    CostCase(
        "empty shape costs 1",
        """
%x = param [] slot=0 dtype=i32 addrspace=ALU
%f = add %x 1
%v = call %f 2
%t = assert %v 3
""",
        3,
    ),
    CostCase(
        "stack costs its item count",
        """
%x = param [] [0 2] slot=0 dtype=i32 addrspace=ALU
%s = add %x 1
%v = call %s 2
%t = assert %v 3
""",
        5,
    ),
    CostCase(
        "call inside a body",
        """
%x = param [] slot=0 dtype=i32 addrspace=ALU
%g = add %x %x
%inner = call %g 5
%f = add %x %inner
%v = call %f 3
%t = assert %v 13
""",
        6,
    ),
    CostCase(
        "same body called twice",
        """
%x = param [] slot=0 dtype=i32 addrspace=ALU
%f = add %x 1
%a = call %f 1
%b = call %f 2
%s = add %a %b
%t = assert %s 5
""",
        7,
    ),
    CostCase(
        "node in a body and outside counts in both",
        """
%x = param [] slot=0 dtype=i32 addrspace=ALU
%a = add 2 3
%f = add %x %a
%v = call %f %a
%t = assert %v 10
""",
        5,
    ),
    CostCase(
        "body also used outside a call",
        """
%f = add 1 2
%v = call %f
%s = add %v %f
%t = assert %s 6
""",
        4,
    ),
    CostCase(
        "each body calls the one below twice",
        """
%x = param [] slot=0 dtype=i32 addrspace=ALU
%f1 = add %x 1
%c2 = call %f1 %x
%d2 = call %f1 1
%f2 = add %c2 %d2
%c3 = call %f2 %x
%d3 = call %f2 2
%f3 = add %c3 %d3
%v = call %f3 0
%t = assert %v 8
""",
        21,
    ),
    add_chain(20),
    nested_calls(20),
]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
def test_cost(case: CostCase):
    source = textwrap.indent(case.source.strip(), "    ")
    program = analyze_program(case.source)
    if not program:
        pytest.fail(f"program does not parse: {program}\n\n{source}", pytrace=False)
    if program.diagnostics.errors:
        messages = "\n".join(e.message for e in program.diagnostics.errors)
        pytest.fail(f"program has errors:\n{messages}\n\n{source}", pytrace=False)
    root = program.names[program.file.bindings[-1].lhs]
    got = CostSum(program).cost(root)
    if got != case.cost:
        pytest.fail(f"cost is {got}, want {case.cost}\n\n{source}", pytrace=False)
