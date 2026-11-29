from dataclasses import dataclass
from typing import Any

from machinelearningcompiler.common import CompileError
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

address_space = "addrspace"
slot = "slot"
dtype = "dtype"
alu = "ALU"

dtypes = ("i32", "bool")


@dataclass
class Uop:
    op: OpKind
    inputs: list[Uop]
    # Attrs | int | bool
    arg: Any


class Attrs(dict):
    def __hash__(self):
        return hash(tuple(sorted(self.items())))


class UopRewrite:
    def __init__(self, file: File):
        self.names: dict[str, Uop] = {}
        self.current_name: str = ""
        self.file = file
        self.errors: list[CompileError] = []

    def make_error(self, message: str, node_id: int):
        span = self.file.node_spans[node_id]
        e = CompileError(message, span)
        self.errors.append(e)

    def visit_file(self):
        for binding in self.file.bindings:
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
        atoms, attrs = op.atoms, op.attrs

        match op.kind:
            case OpKind.CONST:
                if len(atoms) != 1:
                    return self.make_error(
                        f"const only accepts one input got {len(atoms)}", op.node_id
                    )
                if len(attrs) > 0:
                    return self.make_error(
                        "const does not accept attributes", op.node_id
                    )
                if not isinstance(atoms[0], AtomInt) and not isinstance(
                    atoms[0], AtomBool
                ):
                    return self.make_error("Const only accepts int or bool", op.node_id)
            case OpKind.PARAM:
                if not (0 < len(atoms) < 3):
                    return self.make_error("const only accepts one input", op.node_id)
                if len(attrs) != 3:
                    return self.make_error(
                        "param requires addrspace=ALU slot=k dtype=t", op.node_id
                    )

                if (s := op.get_attr(address_space)) is None or s != alu:
                    return self.make_error(
                        f"param {address_space} must be {alu}, but it is: {s}",
                        op.node_id,
                    )

                if (s := op.get_attr(slot)) is not None:
                    if isinstance(s, int):
                        raise self.make_error(f"{slot} must be an int", op.node_id)
                else:
                    return self.make_error(f"param is missing {slot}", op.node_id)

                if (d := op.get_attr(dtype)) is not None:
                    if d not in dtypes:
                        raise self.make_error(
                            f"param {dtype} must be in {dtypes}", op.node_id
                        )
                else:
                    return self.make_error(f"param is missing {slot}", op.node_id)

                if not isinstance(atoms[0], AtomStack):
                    return self.make_error("Param only accepts stack", op.node_id)

                if (
                    verify_attr_only_used_once(op, [address_space, slot, dtype])
                    is False
                ):
                    return self.make_error(
                        f"Param requires {[address_space, slot, dtype]} to be set once",
                        op.node_id,
                    )

        for src in atoms:
            match src:
                case AtomInt(val):
                    inputs.append(Uop(OpKind.CONST, [], val))
                case AtomBool(val):
                    inputs.append(Uop(OpKind.CONST, [], val))
                case AtomStack(_, items):
                    if len(items) != 0:
                        raise NotImplementedError
                    inputs.append(Uop(OpKind.STACK, [], Attrs()))
                case AtomRef(name):
                    uop = self.names[name]
                    inputs.append(uop)
        self.names[self.current_name] = Uop(
            op.kind,
            inputs,
            # TODO: check
            attrs,
        )


def verify_attr_only_used_once(op: Op, required: list[str]) -> bool:
    if len(required) != len(op.attrs):
        return False
    for attr in required:
        if op.get_attr(attr) is None:
            return False
    return True
