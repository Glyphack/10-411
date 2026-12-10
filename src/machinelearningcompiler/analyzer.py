from dataclasses import dataclass, field
from enum import StrEnum, auto
from typing import Self, assert_never, overload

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

    def into_atom_kind(self) -> type[AtomInt | AtomBool]:
        match self:
            case self.I32:
                return AtomInt
            case self.BOOL:
                return AtomBool


@dataclass(frozen=True, eq=True)
class Ty:
    dtype: DType
    shape: tuple | tuple[int]
    limit: list[int]

    @classmethod
    def new_int(cls, v: int) -> Self:
        return cls(DType.I32, (), [v, v])

    @classmethod
    def new_bool(cls) -> Self:
        return cls(DType.BOOL, (), [0, 1])

    def is_compatible(self: Ty, t2: Ty):
        return self == t2

    def __str__(self):
        return f"{self.dtype}, {self.shape}, {self.limit}"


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


@dataclass(frozen=True, eq=False)
class Uop:
    kind: OpKind
    src: list[Uop]
    arg: ParamArg | ConstArg | DType | None


@dataclass
class OpUnpack:
    op: Op
    cursor: int = 0
    seen_attr: set[str] = field(default_factory=set)
    error: str | None = None

    def __post_init__(self):
        seen = set()
        for attr in self.op.attrs:
            if attr.key in seen:
                self.fail(f"sets {attr.key} more than once")
            seen.add(attr.key)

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

    def rest(self) -> list[Atom]:
        atoms = self.op.atoms[self.cursor :]
        self.cursor = len(self.op.atoms)
        return atoms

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
        if binding.lhs in self.program.names:
            return self.make_error(
                f"Name {binding.lhs} is already defined", binding.node_id
            )
        self.current_name = binding.lhs
        uop = self.visit_rhs(binding.rhs)
        if uop is None:
            return

        res = infer_type(self.program, uop)
        if isinstance(res, TyError):
            self.make_error(res.message, binding.node_id)

        self.program.names[self.current_name] = uop

    def visit_rhs(self, rhs: Rhs) -> Uop | None:
        match rhs:
            case Op():
                return self.visit_op(rhs)
            case AtomInt() | AtomBool() | AtomStack() | AtomRef():
                return self.visit_atom(rhs)
            case _:
                assert_never(rhs)

    def visit_atom(self, atom: Atom) -> Uop | None:
        match atom:
            case AtomInt(_, val):
                return Uop(OpKind.CONST, [], val)
            case AtomBool(_, val):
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

    def visit_atoms(self, atoms: list[Atom]) -> list[Uop]:
        srcs = []
        for atom in atoms:
            uop = self.visit_atom(atom)
            if uop is not None:
                srcs.append(uop)
        return srcs

    def visit_op(self, op: Op) -> Uop | None:
        args = None
        srcs = []
        node_id = op.node_id
        unpacker = OpUnpack(op)
        match op.kind:
            case OpKind.CONST:
                return self.make_error("CONST cannot be used directly", node_id)
            case OpKind.PARAM:
                shape = unpacker.next_atom_kind([AtomStack])
                limits = unpacker.next_atom_kind([AtomStack], True)
                address_space = unpacker.attr(ADDRESS_SPACE, AddressSpace)
                slot = unpacker.attr(SLOT)
                dtype = unpacker.attr(DTYPE, DType)
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                dtype = DType(dtype)
                assert (
                    address_space is not None
                    and slot is not None
                    and shape is not None
                    and dtype is not None
                )

                if len(shape.items) != 0:
                    self.make_error("TODO: shape must be [] in week 1", node_id)
                if limits is not None:
                    if len(limits.items) != 2:
                        return self.make_error(
                            f"limits must have 2 items, got {len(limits.items)}",
                            node_id,
                        )
                    low, high = limits.items
                    expected_limit_type = dtype.into_atom_kind()
                    if not isinstance(low, expected_limit_type) or not isinstance(
                        high, expected_limit_type
                    ):
                        return self.make_error(
                            f"param limits must be {expected_limit_type.label} literals",
                            node_id,
                        )
                    if low.val > high.val:
                        return self.make_error(
                            "param low limit is greater than high limit", node_id
                        )

                if not slot.isdecimal():
                    return self.make_error(
                        f"{SLOT} must be an unsigned decimal, got {slot}", node_id
                    )

                args = ParamArg(address_space, dtype, int(slot))
                srcs = self.visit_atoms(op.atoms)
            case OpKind.CALL:
                unpacker.next_atom()
                unpacker.rest()
                # TODO: Check args match with function params
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)
            case (
                OpKind.ADD
                | OpKind.MUL
                | OpKind.MAX
                | OpKind.DIV
                | OpKind.MOD
                | OpKind.XOR
                | OpKind.SHL
                | OpKind.CMPLT
            ):
                unpacker.next_atom()
                unpacker.next_atom()
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)
            case OpKind.ASSERT:
                unpacker.next_atom_kind([AtomRef, AtomBool, AtomInt, AtomStack])
                unpacker.next_atom_kind([AtomBool, AtomInt, AtomStack])
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)
            case OpKind.STACK:
                unpacker.rest()
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)
                if len(srcs) < 1:
                    return self.make_error("STACK elements cannot be empty", node_id)
                t1 = infer_type(self.program, srcs[0])
                if isinstance(t1, TyError):
                    return self.make_error(t1.message, node_id)
                for e in srcs:
                    t2 = infer_type(self.program, e)
                    if isinstance(t2, TyError):
                        return self.make_error(t2.message, node_id)
                    if t1.shape != t2.shape:
                        return self.make_error(
                            f"STACK elements must have same shape. {t1.shape} != {t2.shape}",
                            node_id,
                        )
                    if t1.dtype != t2.dtype:
                        return self.make_error(
                            f"STACK elements must have same dtype. {t1.shape} != {t2.shape}",
                            node_id,
                        )

            case OpKind.CAST:
                unpacker.next_atom()
                dtype = unpacker.attr(DTYPE, DType)
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                args = DType(dtype)
                srcs = self.visit_atoms(op.atoms)
            case OpKind.WHERE:
                _cond = unpacker.next_atom()
                _true_branch = unpacker.next_atom()
                _false_branch = unpacker.next_atom()
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)

            case OpKind.INDEX:
                unpacker.next_atom_kind([AtomRef, AtomStack])
                unpacker.next_atom_kind([AtomInt, AtomRef])
                if unpacker.validate() is False and unpacker.error:
                    return self.make_error(unpacker.error, node_id)
                srcs = self.visit_atoms(op.atoms)
            case _:
                assert_never(op.kind)

        self.program.names[self.current_name] = Uop(
            op.kind,
            srcs,
            args,
        )


@dataclass
class TyError:
    message: str


def infer_type(program: Program, up: Uop) -> Ty | TyError:
    match up.kind:
        case OpKind.CONST:
            val = up.arg
            if isinstance(val, bool):
                return Ty.new_bool()
            elif isinstance(val, int):
                return Ty.new_int(val)
            else:
                raise NotImplementedError
        case OpKind.PARAM:
            raise NotImplementedError
        case OpKind.CALL:
            return infer_type(program, up.src[0])
        case OpKind.ADD:
            t1 = infer_type(program, up.src[0])
            t2 = infer_type(program, up.src[1])
            if isinstance(t1, TyError):
                return t1
            if isinstance(t2, TyError):
                return t2
            print(t1, t2)
            if not t1.is_compatible(t2):
                return TyError(f"Types {t1} and {t2} are not compatible")
            return t1
        case OpKind.ASSERT:
            return Ty.new_bool()
        case _:
            raise NotImplementedError(up)
