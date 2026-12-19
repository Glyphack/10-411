from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum, auto
from typing import ClassVar, cast

from machinelearningcompiler.common import CompileError
from machinelearningcompiler.parser import (
    Atom,
    AtomBool,
    AtomInt,
    AtomRef,
    AtomStack,
    Attr,
    Op,
    OpKind,
)

I32_MIN = -(2**31)
I32_MAX = 2**31 - 1


@dataclass(frozen=True)
class I32:
    v: int

    @classmethod
    def new(cls, v: int) -> I32:
        return cls((v + 2**31) % 2**32 - 2**31)

    def add(self, other: Value) -> I32:
        return I32.new(self.v + cast(I32, other).v)

    def mul(self, other: Value) -> I32:
        return I32.new(self.v * cast(I32, other).v)

    def max(self, other: Value) -> I32:
        return I32.new(max(self.v, cast(I32, other).v))

    def div(self, other: Value) -> I32:
        if other.v == 0:
            return I32(-1)
        return I32.new(self.v // cast(I32, other).v)

    def mod(self, other: Value) -> I32:
        if other.v == 0:
            return self
        return I32.new(self.v % cast(I32, other).v)

    def shl(self, other: Value) -> I32:
        return I32.new(self.v << (cast(I32, other).v % 32))

    def xor(self, other: Value) -> I32:
        return I32.new(self.v ^ cast(I32, other).v)

    def __lt__(self, other: Value) -> bool:
        return self.v < cast(I32, other).v

    def __gt__(self, other: Value) -> bool:
        return self.v > cast(I32, other).v

    def __str__(self):
        return str(self.v)


@dataclass(frozen=True)
class Bool:
    v: bool

    def add(self, other: Value) -> Bool:
        return Bool(self.v or cast(Bool, other).v)

    def mul(self, other: Value) -> Bool:
        return Bool(self.v and cast(Bool, other).v)

    def max(self, other: Value) -> Bool:
        return Bool(max(self.v, cast(Bool, other).v))

    def xor(self, other: Value) -> Bool:
        return Bool(self.v != cast(Bool, other).v)

    def __lt__(self, other: Value) -> bool:
        return self.v < cast(Bool, other).v

    def __gt__(self, other: Value) -> bool:
        return self.v > cast(Bool, other).v

    def __str__(self):
        return str(self.v).lower()


type Value = I32 | Bool


class DType(StrEnum):
    I32 = auto()
    BOOL = auto()

    def into_atom_kind(self) -> type[AtomInt | AtomBool]:
        match self:
            case self.I32:
                return AtomInt
            case self.BOOL:
                return AtomBool

    def full_range(self) -> tuple[int, int]:
        match self:
            case self.I32:
                return (I32_MIN, I32_MAX)
            case self.BOOL:
                return 0, 1


ADDRESS_SPACE = "addrspace"
SLOT = "slot"
DTYPE = "dtype"


class AddressSpace(StrEnum):
    ALU = "ALU"


@dataclass(frozen=True)
class ParamArg:
    address_space: AddressSpace
    dtype: DType
    slot: int


ANY: list[type[Atom]] = [AtomRef, AtomInt, AtomBool, AtomStack]


@dataclass(frozen=True)
class Form:
    inputs: list[list[type[Atom]]] = field(default_factory=list)
    optional: list[list[type[Atom]]] = field(default_factory=list)
    rest: bool = False
    attrs: dict[str, type[StrEnum] | None] = field(default_factory=dict)

    def check(self, op: Op) -> CompileError | None:
        reason = self.check_atoms(op.atoms) or self.check_attrs(op.attrs)
        if reason is None:
            return None
        return CompileError(f"{op.kind} {reason}")

    def check_atoms(self, atoms: list[Atom]) -> str | None:
        expected = self.inputs + self.optional
        for i, kinds in enumerate(expected):
            if i >= len(atoms):
                if i < len(self.inputs):
                    return f"input is missing at position {i}"
                break
            if not isinstance(atoms[i], tuple(kinds)):
                names = " or ".join(k.label for k in kinds)
                return f"expected input kind {names} at position {i + 1}, got {atoms[i].label}"
        if not self.rest and len(atoms) > len(expected):
            return f"only takes {len(expected)} inputs, got {len(atoms)} inputs"
        return None

    def check_attrs(self, attrs: list[Attr]) -> str | None:
        values: dict[str, str] = {}
        for a in attrs:
            if a.key in values:
                return f"sets {a.key} more than once"
            if a.key not in self.attrs:
                return f"does not accept attribute {a.key}"
            values[a.key] = a.value
        for key, allowed in self.attrs.items():
            if key not in values:
                return f"is missing {key}"
            if allowed is not None and values[key] not in allowed:
                return f"{key} must be {' or '.join(allowed)}, got {values[key]}"
        return None


@dataclass(frozen=True, eq=False)
class Uop:
    kind: OpKind
    src: tuple[AnyUop, ...]
    arg: ParamArg | Value | DType | None
    form: ClassVar[Form]

    _cache: ClassVar[dict[tuple, Uop]] = {}

    def __new__(cls, kind, src, arg):
        key = (kind, src, arg)
        if key in cls._cache:
            return cls._cache[key]
        new = super().__new__(cls)
        cls._cache[key] = new
        return new

    @classmethod
    def check(cls, op: Op) -> CompileError | None:
        return None

    @classmethod
    def make_arg(cls, op: Op) -> ParamArg | Value | DType | None:
        return None

    def get_params(self) -> set[Param]:
        params = set()
        for src in self.src:
            if isinstance(src, Param):
                params.add(src)
            else:
                params.update(src.get_params())

        return params


class Const(Uop):
    form = Form(rest=True)

    @classmethod
    def check(cls, op: Op) -> CompileError | None:
        return CompileError("CONST cannot be used directly")

    @property
    def value(self) -> Value:
        return cast(Value, self.arg)


class Param(Uop):
    form = Form(
        inputs=[[AtomStack]],
        optional=[[AtomStack]],
        attrs={ADDRESS_SPACE: AddressSpace, SLOT: None, DTYPE: DType},
    )

    @classmethod
    def check(cls, op: Op) -> CompileError | None:
        if cast(AtomStack, op.atoms[0]).items:
            return CompileError("TODO: shape must be [] in week 1")
        slot = op.attr(SLOT)
        if not slot.isdecimal():
            return CompileError(f"{SLOT} must be an unsigned decimal, got {slot}")
        if len(op.atoms) == 1:
            return None
        limits = cast(AtomStack, op.atoms[1])
        if len(limits.items) != 2:
            return CompileError(f"limits must have 2 items, got {len(limits.items)}")
        low, high = limits.items
        kind = DType(op.attr(DTYPE)).into_atom_kind()
        if not isinstance(low, kind) or not isinstance(high, kind):
            return CompileError(f"param limits must be {kind.label} literals")
        if low.val > high.val:
            return CompileError("param low limit is greater than high limit")
        return None

    @classmethod
    def make_arg(cls, op: Op) -> ParamArg:
        return ParamArg(
            AddressSpace(op.attr(ADDRESS_SPACE)),
            DType(op.attr(DTYPE)),
            int(op.attr(SLOT)),
        )

    @property
    def dtype(self) -> DType:
        return cast(ParamArg, self.arg).dtype

    @property
    def slot(self) -> int:
        return cast(ParamArg, self.arg).slot

    @property
    def shape(self) -> tuple[int, ...]:
        return tuple(cast(Const, d).value.v for d in self.src[0].src)

    @property
    def bounds(self) -> tuple[int, int]:
        if len(self.src) == 1:
            return self.dtype.full_range()
        low, high = self.src[1].src
        return int(cast(Const, low).value.v), int(cast(Const, high).value.v)


class Call(Uop):
    form = Form(inputs=[ANY], rest=True)

    @property
    def body(self) -> AnyUop:
        return self.src[0]

    @property
    def args(self) -> Sequence[AnyUop]:
        return self.src[1:]


class Stack(Uop):
    form = Form(rest=True)

    @classmethod
    def check(cls, op: Op) -> CompileError | None:
        if not op.atoms:
            return CompileError("STACK elements cannot be empty")
        return None

    @property
    def items(self) -> Sequence[AnyUop]:
        return self.src


class Index(Uop):
    form = Form(inputs=[[AtomRef, AtomStack], [AtomInt, AtomRef]])

    @property
    def vector(self) -> AnyUop:
        return self.src[0]

    @property
    def index(self) -> AnyUop:
        return self.src[1]


class Cast(Uop):
    form = Form(inputs=[ANY], attrs={DTYPE: DType})

    @classmethod
    def make_arg(cls, op: Op) -> DType:
        return DType(op.attr(DTYPE))

    @property
    def x(self) -> AnyUop:
        return self.src[0]

    @property
    def dtype(self) -> DType:
        return cast(DType, self.arg)


class BinaryOp(Uop):
    form = Form(inputs=[ANY, ANY])

    @property
    def x(self) -> AnyUop:
        return self.src[0]

    @property
    def y(self) -> AnyUop:
        return self.src[1]


class Add(BinaryOp):
    pass


class Mul(BinaryOp):
    pass


class Max(BinaryOp):
    pass


class Div(BinaryOp):
    pass


class Mod(BinaryOp):
    pass


class Xor(BinaryOp):
    pass


class Shl(BinaryOp):
    pass


class Cmplt(BinaryOp):
    pass


class Where(Uop):
    form = Form(inputs=[ANY, ANY, ANY])

    @property
    def cond(self) -> AnyUop:
        return self.src[0]

    @property
    def x(self) -> AnyUop:
        return self.src[1]

    @property
    def y(self) -> AnyUop:
        return self.src[2]


class Assert(Uop):
    form = Form(
        inputs=[[AtomRef, AtomBool, AtomInt, AtomStack], [AtomBool, AtomInt, AtomStack]]
    )

    @property
    def value(self) -> AnyUop:
        return self.src[0]

    @property
    def expected(self) -> AnyUop:
        return self.src[1]


type AnyUop = (
    Const
    | Param
    | Call
    | Stack
    | Index
    | Cast
    | Add
    | Mul
    | Max
    | Div
    | Mod
    | Xor
    | Shl
    | Cmplt
    | Where
    | Assert
)


UOP_CLASSES: dict[OpKind, type[AnyUop]] = {
    OpKind.CONST: Const,
    OpKind.PARAM: Param,
    OpKind.CALL: Call,
    OpKind.STACK: Stack,
    OpKind.INDEX: Index,
    OpKind.CAST: Cast,
    OpKind.ADD: Add,
    OpKind.MUL: Mul,
    OpKind.MAX: Max,
    OpKind.DIV: Div,
    OpKind.MOD: Mod,
    OpKind.XOR: Xor,
    OpKind.SHL: Shl,
    OpKind.CMPLT: Cmplt,
    OpKind.WHERE: Where,
    OpKind.ASSERT: Assert,
}
