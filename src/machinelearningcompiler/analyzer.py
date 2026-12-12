from dataclasses import dataclass, field
from enum import StrEnum, auto
from typing import ClassVar, Self, assert_never, cast

from machinelearningcompiler.common import CompileError
from machinelearningcompiler.parser import (
    Atom,
    AtomBool,
    AtomInt,
    AtomRef,
    AtomStack,
    Attr,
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
    bounds: list[int]

    @classmethod
    def new_int(cls, v: int) -> Self:
        return cls(DType.I32, (), [v, v])

    @classmethod
    def new_bool(cls) -> Self:
        return cls(DType.BOOL, (), [0, 1])

    def is_compatible(self: Ty, t2: Ty):
        return self.dtype == t2.dtype and self.shape == t2.shape

    def __str__(self):
        return f"{self.dtype}, {self.shape}, {self.bounds}"


ADDRESS_SPACE = "addrspace"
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

ANY: list[type[Atom]] = [AtomRef, AtomInt, AtomBool, AtomStack]


@dataclass(frozen=True)
class Form:
    inputs: list[list[type[Atom]]] = field(default_factory=list)
    optional: list[list[type[Atom]]] = field(default_factory=list)
    rest: bool = False
    attrs: dict[str, type[StrEnum] | None] = field(default_factory=dict)

    def check(self, op: Op) -> str | None:
        error = self.check_atoms(op.atoms) or self.check_attrs(op.attrs)
        if error is None:
            return None
        return f"{op.kind} {error}"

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
    src: list[Uop]
    arg: ParamArg | ConstArg | DType | None
    form: ClassVar[Form]

    @classmethod
    def check(cls, op: Op) -> str | None:
        return None

    @classmethod
    def make_arg(cls, op: Op) -> ParamArg | ConstArg | DType | None:
        return None


class Const(Uop):
    form = Form(rest=True)

    @classmethod
    def check(cls, op: Op) -> str | None:
        return "CONST cannot be used directly"

    @property
    def value(self) -> ConstArg:
        return cast(ConstArg, self.arg)


class Param(Uop):
    form = Form(
        inputs=[[AtomStack]],
        optional=[[AtomStack]],
        attrs={ADDRESS_SPACE: AddressSpace, SLOT: None, DTYPE: DType},
    )

    @classmethod
    def check(cls, op: Op) -> str | None:
        if cast(AtomStack, op.atoms[0]).items:
            return "TODO: shape must be [] in week 1"
        slot = op.attr(SLOT)
        if not slot.isdecimal():
            return f"{SLOT} must be an unsigned decimal, got {slot}"
        if len(op.atoms) == 1:
            return None
        limits = cast(AtomStack, op.atoms[1])
        if len(limits.items) != 2:
            return f"limits must have 2 items, got {len(limits.items)}"
        low, high = limits.items
        kind = DType(op.attr(DTYPE)).into_atom_kind()
        if not isinstance(low, kind) or not isinstance(high, kind):
            return f"param limits must be {kind.label} literals"
        if low.val > high.val:
            return "param low limit is greater than high limit"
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
        return tuple(cast(Const, d).value for d in self.src[0].src)

    @property
    def limits(self) -> tuple[int, int] | None:
        if len(self.src) == 1:
            return None
        low, high = self.src[1].src
        return int(cast(Const, low).value), int(cast(Const, high).value)


class Call(Uop):
    form = Form(inputs=[ANY], rest=True)

    @property
    def body(self) -> Uop:
        return self.src[0]

    @property
    def args(self) -> list[Uop]:
        return self.src[1:]


class Stack(Uop):
    form = Form(rest=True)

    @classmethod
    def check(cls, op: Op) -> str | None:
        if not op.atoms:
            return "STACK elements cannot be empty"
        return None

    @property
    def items(self) -> list[Uop]:
        return self.src


class Index(Uop):
    form = Form(inputs=[[AtomRef, AtomStack], [AtomInt, AtomRef]])

    @property
    def vector(self) -> Uop:
        return self.src[0]

    @property
    def index(self) -> Uop:
        return self.src[1]


class Cast(Uop):
    form = Form(inputs=[ANY], attrs={DTYPE: DType})

    @classmethod
    def make_arg(cls, op: Op) -> DType:
        return DType(op.attr(DTYPE))

    @property
    def x(self) -> Uop:
        return self.src[0]

    @property
    def dtype(self) -> DType:
        return cast(DType, self.arg)


class BinaryOp(Uop):
    form = Form(inputs=[ANY, ANY])

    @property
    def x(self) -> Uop:
        return self.src[0]

    @property
    def y(self) -> Uop:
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
    def cond(self) -> Uop:
        return self.src[0]

    @property
    def x(self) -> Uop:
        return self.src[1]

    @property
    def y(self) -> Uop:
        return self.src[2]


class Assert(Uop):
    form = Form(
        inputs=[[AtomRef, AtomBool, AtomInt, AtomStack], [AtomBool, AtomInt, AtomStack]]
    )

    @property
    def value(self) -> Uop:
        return self.src[0]

    @property
    def expected(self) -> Uop:
        return self.src[1]


UOP_CLASSES: dict[OpKind, type[Uop]] = {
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
                return Const(OpKind.CONST, [], val)
            case AtomBool(_, val):
                return Const(OpKind.CONST, [], val)
            case AtomStack(_, items):
                s = []
                for i in items:
                    a = self.visit_atom(i)
                    if a is None:
                        return None
                    s.append(a)
                return Stack(OpKind.STACK, s, None)
            case AtomRef(_, name):
                uop = self.program.names.get(name)
                if uop is not None:
                    return uop
                return self.make_error(f"Name {name} is not defined", atom.node_id)

    def visit_op(self, op: Op) -> Uop | None:
        cls = UOP_CLASSES[op.kind]
        error = cls.form.check(op) or cls.check(op)
        if error is not None:
            return self.make_error(error, op.node_id)
        srcs = []
        failed = False
        for atom in op.atoms:
            uop = self.visit_atom(atom)
            if uop is None:
                failed = True
                continue
            srcs.append(uop)
        if failed:
            return None
        return cls(op.kind, srcs, cls.make_arg(op))


@dataclass
class TyError:
    message: str


def infer_same_type(program: Program, x: Uop, y: Uop) -> Ty | TyError:
    t1 = infer_type(program, x)
    if isinstance(t1, TyError):
        return t1
    t2 = infer_type(program, y)
    if isinstance(t2, TyError):
        return t2
    if not t1.is_compatible(t2):
        return TyError(f"Types {t1} and {t2} are not compatible")
    return t1


def infer_type(program: Program, up: Uop) -> Ty | TyError:
    match up:
        case Const(value=bool()):
            return Ty.new_bool()
        case Const(value=int(v)):
            return Ty.new_int(v)
        case Param(dtype=dtype, shape=shape, limits=limits):
            return Ty(dtype, shape, [] if limits is None else list(limits))
        case Call(body=body):
            return infer_type(program, body)
        case Stack(items=items):
            types = []
            for item in items:
                t = infer_type(program, item)
                if isinstance(t, TyError):
                    return t
                types.append(t)
            first = types[0]
            for t in types:
                if t.shape != first.shape:
                    return TyError(
                        f"STACK elements must have same shape. {first.shape} != {t.shape}",
                    )
                if t.dtype != first.dtype:
                    return TyError(
                        f"STACK elements must have same dtype. {first.dtype} != {t.dtype}",
                    )
            low = min(t.bounds[0] for t in types)
            high = max(t.bounds[1] for t in types)
            return Ty(first.dtype, (len(types),), [low, high])
        case Index(vector=vector, index=index):
            tv = infer_type(program, vector)
            if isinstance(tv, TyError):
                return tv
            ti = infer_type(program, index)
            if isinstance(ti, TyError):
                return ti
            if len(tv.shape) != 1:
                return TyError(f"index needs a vector, got shape {tv.shape}")
            if ti.dtype != DType.I32 or ti.shape != ():
                return TyError(f"index position must be an i32 scalar, got {ti}")
            return Ty(tv.dtype, (), tv.bounds)
        case Cast(x=x, dtype=dtype):
            t = infer_type(program, x)
            if isinstance(t, TyError):
                return t
            if dtype == DType.BOOL:
                return Ty(dtype, t.shape, [0, 1])
            return Ty(dtype, t.shape, t.bounds)
        case Add(x=x, y=y) | Mul(x=x, y=y) | Max(x=x, y=y) | Xor(x=x, y=y):
            return infer_same_type(program, x, y)
        case Div(x=x, y=y) | Mod(x=x, y=y) | Shl(x=x, y=y):
            t = infer_same_type(program, x, y)
            if isinstance(t, TyError):
                return t
            if t.dtype != DType.I32:
                return TyError(f"{up.kind} needs i32 inputs, got {t.dtype}")
            return t
        case Cmplt(x=x, y=y):
            t = infer_same_type(program, x, y)
            if isinstance(t, TyError):
                return t
            return Ty.new_bool()
        case Where(cond=cond, x=x, y=y):
            tc = infer_type(program, cond)
            if isinstance(tc, TyError):
                return tc
            if tc.dtype != DType.BOOL:
                return TyError(f"where condition must be bool, got {tc.dtype}")
            return infer_same_type(program, x, y)
        case Assert():
            return Ty.new_bool()
        case _:
            raise NotImplementedError(up)
