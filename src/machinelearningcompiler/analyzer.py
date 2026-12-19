import math
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Literal, Self, assert_never, cast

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
    I32_MAX,
    I32_MIN,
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

    def __bool__(self) -> Literal[True]:
        return True


@dataclass(frozen=True)
class Ty:
    dtype: DType
    shape: tuple[int, ...]
    bounds: tuple[int, int]

    @classmethod
    def new_int(cls, v: int) -> Self:
        return cls(DType.I32, (), (v, v))

    @classmethod
    def new_bool(cls, v: bool) -> Self:
        return cls(DType.BOOL, (), (int(v), int(v)))

    @classmethod
    def unbounded(cls, dtype: DType, shape: tuple[int, ...]) -> Self:
        range = dtype.full_range()
        return cls(dtype, shape, range)

    @property
    def low(self) -> int:
        return self.bounds[0]

    @property
    def high(self) -> int:
        return self.bounds[1]

    def fixed(self) -> int | None:
        if self.low != self.high:
            return None
        return self.low

    def is_i32(self) -> bool:
        return self.dtype == DType.I32

    def is_bool(self) -> bool:
        return self.dtype == DType.BOOL

    def is_scalar(self) -> bool:
        return self.shape == ()

    def is_vector(self) -> bool:
        return len(self.shape) == 1

    def same_dtype(self, other: Ty) -> bool:
        return self.dtype == other.dtype

    def same_shape(self, other: Ty) -> bool:
        return self.shape == other.shape

    def is_compatible(self, other: Ty) -> bool:
        return self.same_dtype(other) and self.same_shape(other)

    def is_within_bounds_of(self, other: Ty) -> bool:
        return self.low >= other.low and self.high <= other.high

    def elm_count(self) -> int:
        return math.prod(self.shape)

    def with_bounds(self, low: int, high: int) -> Self:
        if self.is_bool():
            if low == 0 and high == 0:
                return replace(self, bounds=(0, 0))
            if low > 0 or high < 0:
                return replace(self, bounds=(1, 1))
            return replace(self, bounds=(0, 1))
        if low < I32_MIN or high > I32_MAX:
            return replace(self, bounds=(I32_MIN, I32_MAX))
        return replace(self, bounds=(low, high))

    def __str__(self) -> str:
        return f"{self.dtype}, {self.shape}, [{self.low}, {self.high}]"

    def __bool__(self) -> Literal[True]:
        return True


class RewriteToUops:
    def __init__(self, program: Program):
        self.program = program
        self.file = program.file
        self.current_name: str = ""

    def make_error(self, message: str, node_id: int):
        span = self.file.node_spans[node_id]
        self.program.diagnostics.append(CompileError.at(message, span))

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
        if not res:
            return self.make_error(res.message, binding.node_id)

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
        error = cls.form.check(op)
        if error is None:
            error = cls.check(op)
        if error is not None:
            return self.make_error(error.message, op.node_id)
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


def infer_same_type(x: AnyUop, y: AnyUop) -> tuple[Ty, Ty] | CompileError:
    t1 = infer_type(x)
    if not t1:
        return t1
    t2 = infer_type(y)
    if not t2:
        return t2
    if not t1.is_compatible(t2):
        return CompileError(f"Types {t1} and {t2} are not compatible")
    return t1, t2


def binary_bounds(
    up: Add | Mul | Max | Xor | Div | Mod | Shl | Cmplt,
    x: tuple[int, int],
    y: tuple[int, int],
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
def infer_type(up: AnyUop) -> Ty | CompileError:
    match up:
        case Const(value=Bool(v)):
            return Ty.new_bool(v)
        case Const(value=I32(v)):
            return Ty.new_int(v)
        case Param(dtype=dtype, shape=shape, bounds=bounds):
            if bounds is None:
                return Ty.unbounded(dtype, shape)
            return Ty(dtype, shape, bounds)
        case Call(body=body, args=args):
            params = body.get_params()
            slots = {}

            for param in params:
                if param.slot not in slots:
                    slots[param.slot] = infer_type(param)
                else:
                    return CompileError(
                        f"Slot {param.slot} used twice: {slots[param.slot]} and {param.arg}"
                    )

            for slot, arg in enumerate(args):
                expected = slots.get(slot)
                if not expected:
                    return CompileError(
                        f"argument provided for slot {slot} but there's no parameter expected here"
                    )

                arg_type = infer_type(arg)
                if not arg_type:
                    return arg_type

                if not arg_type.is_compatible(
                    expected
                ) or not arg_type.is_within_bounds_of(expected):
                    return CompileError(
                        f"Provided arg type is not compatible for parameter in slot {slot}. Expected `{expected}` Provided `{arg_type}`"
                    )

            return infer_type(body)
        case Stack(items=items):
            if not items:
                return CompileError("STACK elements cannot be empty")
            types = []
            for item in items:
                t = infer_type(item)
                if not t:
                    return t
                types.append(t)
            first = types[0]
            for t in types:
                if not t.same_shape(first):
                    return CompileError(
                        f"STACK elements must have same shape. {first.shape} != {t.shape}",
                    )
                if not t.same_dtype(first):
                    return CompileError(
                        f"STACK elements must have same dtype. {first.dtype} != {t.dtype}",
                    )
            low = min(t.low for t in types)
            high = max(t.high for t in types)
            return Ty(first.dtype, (len(types),), (low, high))
        case Index(vector=vector, index=index):
            tv = infer_type(vector)
            if not tv:
                return tv
            ti = infer_type(index)
            if not ti:
                return ti
            if not tv.is_vector():
                return CompileError(f"index needs a vector, got shape {tv.shape}")
            if not ti.is_i32() or not ti.is_scalar():
                return CompileError(f"index position must be an i32 scalar, got {ti}")

            last = tv.shape[0] - 1
            if ti.low < 0 or ti.high > last:
                return CompileError(
                    f"index out of bounds, must be within (0, {last}) got {ti.bounds}"
                )

            return replace(tv, shape=())
        case Cast(x=x, dtype=dtype):
            t = infer_type(x)
            if not t:
                return t
            if dtype == DType.BOOL:
                return Ty.unbounded(dtype, t.shape)
            return replace(t, dtype=dtype)
        case Add(x=x, y=y) | Mul(x=x, y=y) | Max(x=x, y=y) | Xor(x=x, y=y):
            types = infer_same_type(x, y)
            if not types:
                return types
            tx, ty = types
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return tx.with_bounds(low, high)
        case Div(x=x, y=y) | Mod(x=x, y=y) | Shl(x=x, y=y):
            types = infer_same_type(x, y)
            if not types:
                return types
            tx, ty = types
            if not tx.is_i32():
                return CompileError(f"{up.kind} needs i32 inputs, got {tx.dtype}")
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return tx.with_bounds(low, high)
        case Cmplt(x=x, y=y):
            types = infer_same_type(x, y)
            if not types:
                return types
            tx, ty = types
            low, high = binary_bounds(up, tx.bounds, ty.bounds)
            return Ty(DType.BOOL, tx.shape, (low, high))
        case Where(cond=cond, x=x, y=y):
            tc = infer_type(cond)
            if not tc:
                return tc
            if not tc.is_bool():
                return CompileError(f"where condition must be bool, got {tc.dtype}")
            types = infer_same_type(x, y)
            if not types:
                return types
            return types[0]
        case Assert(value=value, expected=expected):
            types = infer_same_type(value, expected)
            if not types:
                return types
            tv, _ = types
            if not tv.is_scalar():
                return CompileError(
                    f"assert value must be a scalar, got shape {tv.shape}"
                )
            return Ty.unbounded(DType.BOOL, ())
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
        case Stack():
            raise NotImplementedError(
                "a stack has no scalar value, only index reads it"
            )
        case Index(vector=vector, index=index):
            assert isinstance(vector, Stack)
            position = cast(I32, evaluate(index, args)).v
            return evaluate(vector.items[position], args)
        case Cast(x=x, dtype=dtype):
            v = evaluate(x, args).v
            if dtype == DType.BOOL:
                return Bool(v != 0)
            return I32(int(v))
        case Add(x=x, y=y):
            return evaluate(x, args).add(evaluate(y, args))
        case Mul(x=x, y=y):
            return evaluate(x, args).mul(evaluate(y, args))
        case Max(x=x, y=y):
            return evaluate(x, args).max(evaluate(y, args))
        case Div(x=x, y=y):
            return cast(I32, evaluate(x, args)).div(cast(I32, evaluate(y, args)))
        case Mod(x=x, y=y):
            return cast(I32, evaluate(x, args)).mod(cast(I32, evaluate(y, args)))
        case Xor(x=x, y=y):
            return evaluate(x, args).xor(evaluate(y, args))
        case Shl(x=x, y=y):
            return cast(I32, evaluate(x, args)).shl(cast(I32, evaluate(y, args)))
        case Cmplt(x=x, y=y):
            return Bool(evaluate(x, args) > evaluate(y, args))
        case Where(cond=cond, x=x, y=y):
            if evaluate(cond, args) == 1:
                return evaluate(x, args)
            return evaluate(y, args)
        case Assert(value=value, expected=expected):
            v = evaluate(value, ())
            e = evaluate(expected, ())
            return Bool(v == e)
        case _:
            assert_never(up)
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
