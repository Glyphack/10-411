from dataclasses import dataclass, field
from enum import StrEnum, auto
from typing import Self, overload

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


@dataclass
class Diagnostics:
    errors: list[CompileError] = field(default_factory=list)

    def append(self, error: CompileError):
        self.errors.append(error)


@dataclass
class Program:
    file: File
    diagnostics: Diagnostics = field(default_factory=Diagnostics)
    names: dict[str, Uop] = field(default_factory=dict)


class DType(StrEnum):
    I32 = auto()
    BOOL = auto()


@dataclass
class Ty:
    dtype: DType
    shape: tuple | tuple[int]

    @classmethod
    def new_int(cls) -> Self:
        return cls(DType.I32, ())

    @classmethod
    def new_bool(cls) -> Self:
        return cls(DType.BOOL, ())


ADDRESS_SPACE = "addrspace"
ALU = "ALU"
SLOT = "slot"
DTYPE = "dtype"


class AddressSpace(StrEnum):
    ALU = "ALU"


@dataclass
class ParamArg:
    address_space: AddressSpace
    dtype: DType
    slot: int


type ConstArg = int | bool


@dataclass
class Uop:
    kind: OpKind
    src: list[Uop]
    arg: ParamArg | ConstArg | None


@dataclass
class OpUnpack:
    op: Op
    cursor: int = 0
    seen_attr: set[str] = field(default_factory=set)
    error: str | None = None

    def fail(self, message: str):
        if self.error is None:
            self.error = f"{self.op.kind} {message}"

    def next_atom(self, optional: bool = False) -> None | Atom:
        if len(self.op.atoms) <= self.cursor:
            if optional is False:
                self.fail(f"input is missing at position {self.cursor}")
            return None
        v = self.op.atoms[self.cursor]
        self.cursor += 1
        return v

    def next_atom_kind[T: Atom](
        self, expected_kinds: list[type[T]], optional: bool = False
    ) -> None | T:
        n = self.next_atom(optional)
        if n is None:
            return
        for kind in expected_kinds:
            if isinstance(n, kind):
                return n
        expected = " or ".join(k.label for k in expected_kinds)
        self.fail(
            f"expected input kind {expected} at position {self.cursor}, got {n.label}"
        )
        return None

    @overload
    def attr(self, key: str) -> str | None: ...
    @overload
    def attr[E: StrEnum](self, key: str, allowed: type[E]) -> E | None: ...
    def attr[E: StrEnum](
        self, key: str, allowed: type[E] | None = None
    ) -> E | str | None:
        self.seen_attr.add(key)
        v = None
        for attr in self.op.attrs:
            if attr.key == key:
                v = attr.value
        if v is None:
            self.fail(f"is missing {key}")
            return
        if allowed and v not in allowed:
            self.fail(f"{key} must be {' or '.join(allowed)}, got {v}")
        return v

    def validate(self):
        if len(self.op.atoms) > self.cursor:
            self.fail(
                f"only takes {self.cursor} inputs, got {len(self.op.atoms)} inputs"
            )
        for a in self.op.attrs:
            if a.key in self.seen_attr:
                continue
            self.fail(f"does not accept attribute {a.key}")
        return self.error is None


class RewriteToUops:
    def __init__(self, program: Program):
        self.program = program
        self.file = program.file
        self.current_name: str = ""

    def make_error(self, message: str, node_id: int):
        span = self.file.node_spans[node_id]
        e = CompileError(message, span)
        self.program.diagnostics.append(e)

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
                uop = self.visit_atom(rhs)
                if uop is None:
                    return
                self.program.names[self.current_name] = uop
            case _:
                raise NotImplementedError

    def visit_atom(self, atom: Atom) -> Uop | None:
        match atom:
            case AtomInt(_, val) | AtomBool(_, val):
                return Uop(OpKind.CONST, [], val)
            case AtomStack(_, items):
                s = []
                for i in items:
                    a = self.visit_atom(i)
                    if a is None:
                        return None
                    s.append(a)
                return Uop(OpKind.STACK, s, None)
            case AtomRef(_, name):
                uop = self.program.names.get(name)
                if uop is not None:
                    return uop
                self.make_error(f"Name {name} is not defined", atom.node_id)
                # TODO Placeholder Uop for errors
                return None

    def visit_op(self, op: Op):
        # TODO: Check attribute is set more than once
        args = None
        srcs = []
        node_id = op.node_id
        unpacker = OpUnpack(op)
        match op.kind:
            case OpKind.CONST:
                x = unpacker.next_atom_kind([AtomInt, AtomBool])
                if x is None:
                    return
                args = x.val
            case OpKind.PARAM:
                shape = unpacker.next_atom_kind([AtomStack])
                limits = unpacker.next_atom_kind([AtomStack], True)
                address_space = unpacker.attr(ADDRESS_SPACE, AddressSpace)
                slot = unpacker.attr(SLOT)
                dtype = unpacker.attr(DTYPE, DType)
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                assert (
                    address_space is not None
                    and slot is not None
                    and shape is not None
                    and dtype is not None
                )

                if len(shape.items) != 0:
                    self.make_error("TODO: shape must be [] in week 1", node_id)
                if limits is not None and len(limits.items) != 2:
                    return self.make_error(
                        f"limits must have 2 items, got {len(limits.items)}",
                        node_id,
                    )
                if not slot.isdecimal():
                    return self.make_error(
                        f"{SLOT} must be an unsigned decimal, got {slot}", node_id
                    )

                args = ParamArg(address_space, dtype, int(slot))
            case OpKind.CALL:
                body = unpacker.next_atom()

                if body and (b := self.visit_atom(body)) is not None:
                    srcs.append(b)
                n = unpacker.next_atom(True)
                while n is not None:
                    if (b := self.visit_atom(n)) is not None:
                        srcs.append(b)
                    n = unpacker.next_atom(True)
                    # TODO: Check args match with function params
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                unpacker.validate()
            case OpKind.ADD:
                unpacker.next_atom()
                unpacker.next_atom()
                unpacker.validate()
            case OpKind.ASSERT:
                unpacker.next_atom_kind([AtomRef, AtomBool, AtomInt, AtomStack])
                unpacker.next_atom_kind([AtomBool, AtomInt, AtomStack])
                unpacker.validate()
            case _:
                raise NotImplementedError

        if unpacker.error is not None:
            return self.make_error(unpacker.error, node_id)

        self.program.names[self.current_name] = Uop(
            op.kind,
            srcs,
            args,
        )


def infer_type(program: Program, up: Uop) -> Ty:
    match up.kind:
        case OpKind.CONST:
            val = up.arg
            if isinstance(val, bool):
                return Ty.new_bool()
            elif isinstance(val, int):
                return Ty.new_int()
            else:
                raise NotImplementedError
        case OpKind.PARAM:
            # TODO: Here we should return a ParamTy or something and then in the CALL check check that the function body is taking params.
            raise NotImplementedError
        case OpKind.CALL:
            return infer_type(program, up.src[0])
        case OpKind.ADD:
            t1 = infer_type(program, up.src[0])
            t2 = infer_type(program, up.src[1])
            if not is_compatible(t1, t2):
                raise NotImplementedError
            return t1
        case OpKind.ASSERT:
            return Ty.new_bool()
        case _:
            raise NotImplementedError


def is_compatible(t1: Ty, t2: Ty):
    return t1 == t2
