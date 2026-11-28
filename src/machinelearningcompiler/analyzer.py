from dataclasses import dataclass
from typing import Any

from machinelearningcompiler.parser import (
    AtomBool,
    AtomInt,
    AtomRef,
    AtomStack,
    Binding,
    File,
    Op,
    OpKind,
    Rhs,
)


class Attrs(dict):
    def __hash__(self):
        return hash(tuple(sorted(self.items())))


@dataclass
class Uop:
    op: OpKind
    inputs: list[Uop]
    arg: Any


class UopRewrite:
    def __init__(self):
        self.names: dict[str, Uop] = {}
        self.current_name: str = ""

    def visit_file(self, file: File):
        for binding in file.bindings:
            self.visit_binding(binding)

    def visit_binding(self, binding: Binding):
        self.current_name = binding.lhs
        self.visit_rhs(binding.rhs)

    def visit_rhs(self, rhs: Rhs):
        match rhs:
            case Op():
                self.visit_op(rhs)
            case _:
                raise NotImplementedError

    def visit_op(self, op: Op):
        inputs = []
        srcs, attrs = op.srcs, op.attrs

        for src in srcs:
            match src:
                case AtomInt(val):
                    inputs.append(Uop(OpKind.CONST, [], val))
                case AtomBool(val):
                    inputs.append(Uop(OpKind.CONST, [], val))
                case AtomStack(items):
                    if len(items) != 0:
                        raise NotImplementedError
                    inputs.append(Uop(OpKind.STACK, [], Attrs()))
                case AtomRef(name):
                    uop = self.names[name]
                    inputs.append(uop)
        self.names[self.current_name] = Uop(
            op.kind,
            inputs,
            Attrs({attr.key: attr.value for attr in attrs}),
        )
