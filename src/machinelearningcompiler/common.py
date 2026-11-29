from machinelearningcompiler.parser import NodeSpan


class CompileError(Exception):
    def __init__(self, message: str, node_span: NodeSpan):
        super().__init__(message)
        self.message = message
        self.node_span = node_span
