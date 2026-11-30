from dataclasses import dataclass
from enum import StrEnum, auto
from typing import ClassVar

from lark import Discard, Lark, Token, Tree
from lark.tree import Meta

type NodeId = int


@dataclass
class NodeSpan:
    meta: Meta


@dataclass
class File:
    bindings: list[Binding]
    node_spans: dict[int, NodeSpan]
    source: str
    # Line number to text
    comments: dict[int, str]

    def get_text(self, node_span: NodeSpan):
        return self.source[node_span.meta.start_pos : node_span.meta.end_pos]


@dataclass
class Binding:
    node_id: NodeId
    lhs: str
    rhs: Rhs


# Right-hand side

type Rhs = Op | Atom


@dataclass(unsafe_hash=True)
class Op:
    node_id: NodeId
    kind: OpKind
    atoms: list[Atom]
    attrs: list[Attr]

    def get_attr(self, key: str) -> str | None:
        for attr in self.attrs:
            if attr.key == key:
                return attr.value


@dataclass
class Attr:
    key: str
    value: str


class OpKind(StrEnum):
    CONST = auto()
    PARAM = auto()
    CALL = auto()
    STACK = auto()
    INDEX = auto()
    CAST = auto()
    ADD = auto()
    MUL = auto()
    MAX = auto()
    DIV = auto()
    MOD = auto()
    XOR = auto()
    SHL = auto()
    CMPLT = auto()
    WHERE = auto()
    ASSERT = auto()


# Atoms


type Atom = AtomRef | AtomInt | AtomBool | AtomStack


@dataclass
class AtomBase:
    kind: ClassVar[str]
    node_id: NodeId


@dataclass
class AtomRef(AtomBase):
    kind: ClassVar[str] = "reference"
    name: str


@dataclass
class AtomInt(AtomBase):
    kind: ClassVar[str] = "int"
    val: int


@dataclass
class AtomBool(AtomBase):
    kind: ClassVar[str] = "bool"
    val: bool


@dataclass
class AtomStack(AtomBase):
    kind: ClassVar[str] = "stack"
    items: list[Atom]


GRAMMAR = r"""
file: (binding | COMMENT)+

binding: DEF rhs

rhs: OP atom* ATTR*   -> op_rhs
   | atom             -> alias

?atom: reference | integer | boolean | stack
stack: "[" atom* "]"

# This is only here because I don't think there's a way to get the meta for TOKENS.
reference: REF
integer: INT
boolean: BOOL


IDENTIFIER: /[A-Za-z0-9_]+/
INT: /0x[0-9a-fA-F]+/ | /-?[0-9]+/
BOOL: "true" | "false"
OP: "const" | "param" | "call" | "stack" | "index" | "cast" | "add" | "mul" | "max"
  | "div" | "mod" | "xor" | "shl" | "cmplt" | "where" | "assert"
ATTR: IDENTIFIER "=" IDENTIFIER

DEF: "%" IDENTIFIER WS? "="
REF :"%" IDENTIFIER

COMMENT: /#[^\n]*/

%import common.WS
%ignore WS
"""

from lark import Transformer, v_args


@v_args(meta=True, inline=True)
class ToAst(Transformer[Tree, File]):
    def __init__(self, source: str, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.node_spans = {}
        self.source = source
        self.comments: dict[int, str] = {}

    def get_node_id(self, meta) -> NodeId:
        _id = len(self.node_spans)
        self.node_spans[_id] = NodeSpan(meta)
        return _id

    def DEF(self, tok: str) -> str:
        return tok.rstrip("= \t\r\n").lstrip("%")

    def reference(self, meta: Meta, tok: Token) -> AtomRef:
        return AtomRef(self.get_node_id(meta), tok.lstrip("%"))

    def integer(self, meta: Meta, tok: Token) -> AtomInt:
        value = int(tok, 16) if tok.startswith("0x") else int(tok)
        return AtomInt(self.get_node_id(meta), value)

    def boolean(self, meta: Meta, tok: Token) -> AtomBool:
        return AtomBool(self.get_node_id(meta), tok == "true")

    @v_args(inline=True)
    def COMMENT(self, tok: Token):
        assert tok.line is not None
        assert self.comments.get(tok.line) is None
        self.comments[tok.line] = tok.value
        return Discard

    def OP(self, tok: str) -> OpKind:
        return OpKind(tok)

    def ATTR(self, tok: str) -> Attr:
        key, value = tok.split("=", 1)
        return Attr(key, value)

    def stack(self, meta: Meta, *items: Atom) -> AtomStack:
        return AtomStack(self.get_node_id(meta), list(items))

    def alias(self, meta, atom: Atom) -> Atom:
        return atom

    def op_rhs(self, meta, name: OpKind, *rest: Atom | Attr) -> Op:
        srcs = [x for x in rest if not isinstance(x, Attr)]
        attrs = [x for x in rest if isinstance(x, Attr)]
        return Op(self.get_node_id(meta), name, srcs, attrs)

    def binding(self, meta, name: str, rhs: Rhs) -> Binding:
        return Binding(self.get_node_id(meta), name, rhs)

    @v_args(inline=True)
    def file(self, *bindings: Binding) -> File:
        return File(
            bindings=list(bindings),
            node_spans=self.node_spans,
            source=self.source,
            comments=self.comments,
        )


def parse_file(program: str) -> File:
    parser = Lark(
        GRAMMAR,
        start="file",
        parser="lalr",
        propagate_positions=True,
    )

    tree = parser.parse(program)
    tree = ToAst(program).transform(tree)
    assert isinstance(tree, File), "Program should be a file"
    return tree
