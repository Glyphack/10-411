from dataclasses import dataclass
from typing import Literal, Self

from lark.tree import Meta


@dataclass
class NodeSpan:
    meta: Meta


@dataclass(frozen=True)
class CompileError:
    message: str
    line: int | None = None
    column: int | None = None

    @classmethod
    def at(cls, message: str, span: NodeSpan) -> Self:
        return cls(message, span.meta.line, span.meta.column)

    def __bool__(self) -> Literal[False]:
        return False

    def __str__(self) -> str:
        if self.line is None:
            return self.message
        return f"{self.line}:{self.column}: {self.message}"
