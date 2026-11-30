from collections.abc import Collection
from dataclasses import dataclass, field
from typing import Any

from machinelearningcompiler.common import CompileError
from machinelearningcompiler.parser import (
    Atom,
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

ADDRESS_SPACE = "addrspace"
SLOT = "slot"
DTYPE = "dtype"
ALU = "ALU"

DTYPES = {"i32": AtomInt, "bool": AtomBool}


@dataclass
class Uop:
    op: OpKind
    inputs: list[Uop]
    # Attrs | int | bool
    arg: Any


class Attrs(dict):
    def __hash__(self):
        return hash(tuple(sorted(self.items())))


@dataclass
class OpValidator:
    op: Op
    error: str | None = None
    src_names: list[str] = field(default_factory=list)
    attr_keys: list[str] = field(default_factory=list)

    def fail(self, message: str):
        if self.error is None:
            self.error = f"{self.op.kind} {message}"

    # NOTE: Still not sure if this should do atom kind check or not
    def src(
        self, name: str, kinds: list[type[Atom]], optional: bool = False
    ) -> Atom | None:
        index = len(self.src_names)
        self.src_names.append(name)
        if index >= len(self.op.atoms):
            if not optional:
                self.fail(f"is missing {name}")
            return None
        atom = self.op.atoms[index]
        for kind in kinds:
            if isinstance(atom, kind):
                return atom
        expected = " or ".join(k.kind for k in kinds)
        self.fail(f"{name} must be {expected}, got {atom.kind}")
        return None

    def attr(self, key: str) -> str | None:
        self.attr_keys.append(key)
        values = [a.value for a in self.op.attrs if a.key == key]
        if len(values) == 0:
            self.fail(f"is missing {key}")
            return None
        if len(values) > 1:
            self.fail(f"sets {key} more than once")
            return None
        return values[0]

    def attr_in(self, key: str, allowed: Collection[str]) -> str | None:
        value = self.attr(key)
        if value is None or value in allowed:
            return value
        self.fail(f"{key} must be {' or '.join(allowed)}, got {value}")
        return None

    def attr_unsigned(self, key: str):
        value = self.attr(key)
        if value is None or value.isdecimal():
            return
        self.fail(f"{key} must be an unsigned decimal, got {value}")

    def no_extra(self):
        if len(self.op.atoms) > len(self.src_names):
            names = " and ".join(self.src_names)
            self.fail(f"only takes {names}, got {len(self.op.atoms)} inputs")
        for a in self.op.attrs:
            if a.key in self.attr_keys:
                continue
            return self.fail(f"does not accept attribute {a.key}")

    def scalar_shape(self, shape: Atom | None):
        if not isinstance(shape, AtomStack) or len(shape.items) == 0:
            return
        self.fail("TODO: shape must be [] in week 1")

    def limits(self, limits: Atom | None, param_dtype: str | None):
        if not isinstance(limits, AtomStack) or param_dtype is None:
            return
        if len(limits.items) != 2:
            return self.fail(f"limits must have 2 items, got {len(limits.items)}")
        low, high = limits.items
        literal = DTYPES[param_dtype]
        if not isinstance(low, literal):
            return self.fail(f"limits must be {param_dtype} literals, got {low.kind}")
        if not isinstance(high, literal):
            return self.fail(f"limits must be {param_dtype} literals, got {high.kind}")
        if low.val > high.val:
            self.fail("limits low is above high")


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
            case AtomInt() | AtomBool():
                self.names[self.current_name] = self.visit_atom(rhs)
            case _:
                raise NotImplementedError

    def visit_atom(self, atom: Atom) -> Uop:
        match atom:
            case AtomInt(_, val) | AtomBool(_, val):
                return Uop(OpKind.CONST, [], val)
            case AtomStack(_, items):
                return Uop(OpKind.STACK, [self.visit_atom(i) for i in items], Attrs())
            case AtomRef(_, name):
                uop = self.names.get(name)
                if uop is not None:
                    return uop
                # TODO Placeholder Uop for errors
                self.make_error(f"Name {name} is not defined", atom.node_id)
                return Uop(OpKind.ADD, [], {})

    def visit_op(self, op: Op):
        atoms, attrs = op.atoms, op.attrs

        check = OpValidator(op)
        match op.kind:
            case OpKind.CONST:
                check.fail("is not allowed, write the literal alone")
            case OpKind.PARAM:
                shape = check.src("shape", [AtomStack])
                limits = check.src("limits", [AtomStack], optional=True)
                # TODO: After week one this should accept other than alu
                check.attr_in(ADDRESS_SPACE, (ALU,))
                check.attr_unsigned(SLOT)
                param_dtype = check.attr_in(DTYPE, DTYPES)
                check.no_extra()
                check.scalar_shape(shape)
                check.limits(limits, param_dtype)
            case OpKind.CALL:
                check.src("f", [AtomRef, AtomBool, AtomInt])
            case OpKind.ADD:
                check.src("x", [AtomRef, AtomBool, AtomInt])
                check.src("y", [AtomRef, AtomBool, AtomInt])
                check.no_extra()
            case OpKind.ASSERT:
                check.src("x", [AtomRef, AtomBool, AtomInt, AtomStack])
                check.src("y", [AtomBool, AtomInt, AtomStack])
                check.no_extra()

        if check.error is not None:
            return self.make_error(check.error, op.node_id)

        inputs = [self.visit_atom(a) for a in atoms]
        self.names[self.current_name] = Uop(
            op.kind,
            inputs,
            attrs,
        )
