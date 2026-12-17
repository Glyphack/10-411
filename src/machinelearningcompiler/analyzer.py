import math
from dataclasses import dataclass, field
from functools import cache
from typing import Self, assert_never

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
from machinelearningcompiler.uop import (
    I32,
    UOP_CLASSES,
    Add,
    AnyUop,
    Assert,
    Bool,
    Call,
    Cast,
    Cmplt,
    Const,
    Div,
    DType,
    Index,
    Max,
    Mod,
    Mul,
    Param,
    Shl,
    Stack,
    Uop,
    Value,
    Where,
    Xor,
)

I32_MIN = -(2**31)
I32_MAX = 2**31 - 1


@dataclass
class Diagnostics:
    errors: list[CompileError] = field(default_factory=list)

    def append(self, error: CompileError):
        self.errors.append(error)


@dataclass
class Program:
    file: File
    diagnostics: Diagnostics = field(default_factory=Diagnostics)
    names: dict[str, AnyUop] = field(default_factory=dict)


@dataclass(frozen=True, eq=True)
class Ty:
    dtype: DType
    shape: tuple | tuple[int]
    bounds: list[int]

    @classmethod
    def new_int(cls, v: int) -> Self:
        return cls(DType.I32, (), [v, v])

    @classmethod
    def new_bool(cls, v: bool) -> Self:
        return cls(DType.BOOL, (), [int(v), int(v)])

    def fixed(self) -> int | None:
        low, high = self.bounds
        if low != high:
            return None
        return low

    def is_compatible(self: Ty, t2: Ty):
        return self.dtype == t2.dtype and self.shape == t2.shape

    def with_bounds(self, low: int, high: int) -> Ty:
        if self.dtype == DType.BOOL:
            if low == 0 and high == 0:
                return Ty(self.dtype, self.shape, [0, 0])
            if low > 0 or high < 0:
                return Ty(self.dtype, self.shape, [1, 1])
            return Ty(self.dtype, self.shape, [0, 1])
        if low < I32_MIN or high > I32_MAX:
            return Ty(self.dtype, self.shape, [I32_MIN, I32_MAX])
        return Ty(self.dtype, self.shape, [low, high])

    def __str__(self):
        return f"{self.dtype}, {self.shape}, {self.bounds}"

    def elm_count(self):
        return math.prod(self.shape)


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

        res = infer_type(uop)
        if isinstance(res, TyError):
            self.make_error(res.message, binding.node_id)

        self.program.names[self.current_name] = uop

    def visit_rhs(self, rhs: Rhs) -> AnyUop | None:
        match rhs:
            case Op():
                return self.visit_op(rhs)
            case AtomInt() | AtomBool() | AtomStack() | AtomRef():
                return self.visit_atom(rhs)
            case _:
                assert_never(rhs)

    def visit_atom(self, atom: Atom) -> AnyUop | None:
        match atom:
            case AtomInt(_, val):
                return Const(OpKind.CONST, (), I32.new(val))
            case AtomBool(_, val):
                return Const(OpKind.CONST, (), Bool(val))
            case AtomStack(_, items):
                s = []
                for i in items:
                    a = self.visit_atom(i)
                    if a is None:
                        return None
                    s.append(a)
                return Stack(OpKind.STACK, tuple(s), None)
            case AtomRef(_, name):
                uop = self.program.names.get(name)
                if uop is not None:
                    return uop
                return self.make_error(f"Name {name} is not defined", atom.node_id)

    def visit_op(self, op: Op) -> AnyUop | None:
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
        return cls(op.kind, tuple(srcs), cls.make_arg(op))


@dataclass
class TyError:
    message: str


def infer_same_type(x: AnyUop, y: AnyUop) -> tuple[Ty, Ty] | TyError:
    t1 = infer_type(x)
    if isinstance(t1, TyError):
        return t1
    t2 = infer_type(y)
    if isinstance(t2, TyError):
        return t2
    if not t1.is_compatible(t2):
        return TyError(f"Types {t1} and {t2} are not compatible")
    return t1, t2


def binary_bounds(
    up: Add | Mul | Max | Xor | Div | Mod | Shl | Cmplt, x: list[int], y: list[int]
) -> tuple[int, int]:
    (a, b), (c, d) = x, y
    match up:
        case Add():
            return a + c, b + d
        case Mul():
            corners = [a * c, a * d, b * c, b * d]
            return min(corners), max(corners)
        case Max():
            return max(a, c), max(b, d)
        case Xor():
            if a == b and c == d:
                return a ^ c, a ^ c
            return I32_MIN, I32_MAX
        case Div():
            if c != d:
                return I32_MIN, I32_MAX
            if c == 0:
                return -1, -1
            quotients = [a // c, b // c]
            return min(quotients), max(quotients)
        case Mod():
            if c != d:
                return I32_MIN, I32_MAX
            if c == 0:
                return a, b
            if a // c == b // c:
                remainders = [a % c, b % c]
                return min(remainders), max(remainders)
            if c > 0:
                return 0, c - 1
            return c + 1, 0
        case Shl():
            shifts = range(32) if d - c >= 31 else {k % 32 for k in range(c, d + 1)}
            values = [v << k for v in (a, b) for k in shifts]
            return min(values), max(values)
        case Cmplt():
            if b < c:
                return 1, 1
            if a >= d:
                return 0, 0
            return 0, 1
        case _:
            assert_never(up)


@cache
def infer_type(up: AnyUop) -> Ty | TyError:
    match up:
        case Const(value=Bool(v)):
            return Ty.new_bool(v)
        case Const(value=I32(v)):
            return Ty.new_int(v)
        case Param(dtype=dtype, shape=shape, limits=limits):
            if limits is None:
                return Ty(dtype, shape, []).with_bounds(I32_MIN, I32_MAX)
            return Ty(dtype, shape, list(limits))
        case Call(body=body):
            # TODO param check
            return infer_type(body)
        case Stack(items=items):
            types = []
            for item in items:
                t = infer_type(item)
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
            tv = infer_type(vector)
            if isinstance(tv, TyError):
                return tv
            ti = infer_type(index)
            if isinstance(ti, TyError):
                return ti
            if len(tv.shape) != 1:
                return TyError(f"index needs a vector, got shape {tv.shape}")
            if ti.dtype != DType.I32 or ti.shape != ():
                return TyError(f"index position must be an i32 scalar, got {ti}")
            # TODO: bound check
            return Ty(tv.dtype, (), tv.bounds)
        case Cast(x=x, dtype=dtype):
            t = infer_type(x)
            if isinstance(t, TyError):
                return t
            if dtype == DType.BOOL:
                return Ty(dtype, t.shape, [0, 1])
            return Ty(dtype, t.shape, t.bounds)
        case Add(x=x, y=y) | Mul(x=x, y=y) | Max(x=x, y=y) | Xor(x=x, y=y):
            types = infer_same_type(x, y)
            if isinstance(types, TyError):
                return types
            tx, ty = types
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return tx.with_bounds(low, high)
        case Div(x=x, y=y) | Mod(x=x, y=y) | Shl(x=x, y=y):
            types = infer_same_type(x, y)
            if isinstance(types, TyError):
                return types
            tx, ty = types
            if tx.dtype != DType.I32:
                return TyError(f"{up.kind} needs i32 inputs, got {tx.dtype}")
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return tx.with_bounds(low, high)
        case Cmplt(x=x, y=y):
            types = infer_same_type(x, y)
            if isinstance(types, TyError):
                return types
            tx, ty = types
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return Ty(DType.BOOL, tx.shape, [low, high])
        case Where(cond=cond, x=x, y=y):
            tc = infer_type(cond)
            if isinstance(tc, TyError):
                return tc
            if tc.dtype != DType.BOOL:
                return TyError(f"where condition must be bool, got {tc.dtype}")
            types = infer_same_type(x, y)
            if isinstance(types, TyError):
                return types
            return types[0]
        case Assert():
            return Ty(DType.BOOL, (), [0, 1])
        case _:
            raise NotImplementedError(up)


@cache
def evaluate(up: AnyUop, args: tuple[Value, ...]) -> Value:
    match up:
        case Const(value=v):
            return v
        case Param(slot=slot):
            return args[slot]
        case Call(body=body, args=call_args):
            return evaluate(body, tuple(evaluate(a, args) for a in call_args))
        case Add(x=x, y=y):
            return evaluate(x, args).add(evaluate(y, args))
        case Assert(value=value, expected=expected):
            v = evaluate(value, ())
            e = evaluate(expected, ())
            return Bool(v == e)

        case _:
            raise NotImplementedError(up)


@dataclass
class CostSum:
    program: Program
    calculated: dict[AnyUop, int] = field(default_factory=dict)
    body_calculated: dict[Uop, int] = field(default_factory=dict)

    def cost(self, up: AnyUop) -> int:
        if up in self.calculated:
            return 0

        sources = up.src

        match up:
            case Const() | Param() | Assert():
                c = 0
            case Call(body=body):
                if body in self.body_calculated:
                    body_cost = self.body_calculated[body]
                else:
                    body_cost = CostSum(self.program).cost(body)
                    self.body_calculated[body] = body_cost
                c = 1 + body_cost
                sources = sources[1:]

            case Stack(items=items):
                c = len(items)
                if c == 0:
                    c = 1
            case Index():
                c = 1
            case (
                Cast(x=x)
                | Add(x=x)
                | Mul(x=x)
                | Max(x=x)
                | Div(x=x)
                | Mod(x=x)
                | Xor(x=x)
                | Shl(x=x)
                | Cmplt(x=x)
                | Where(x=x)
            ):
                ty = infer_type(x)
                assert isinstance(ty, Ty)
                c = ty.elm_count()
            case _:
                raise assert_never(up)
        self.calculated[up] = c

        others = 0
        for src in sources:
            others += self.cost(src)

        return c + others
