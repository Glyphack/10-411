import re
from pathlib import Path

import pytest

from machinelearningcompiler import Outcome, compile_file

EVAL_DIR = Path(__file__).parent / "e2e" / "eval"

PREFIXES = {
    "mismatch_": Outcome.MISMATCH,
    "rejected_": Outcome.REJECTED,
    "overbudget_": Outcome.OVERBUDGET,
}


@pytest.mark.parametrize("path", sorted(EVAL_DIR.glob("*.uir")), ids=lambda p: p.name)
def test_eval(path: Path):
    name = re.sub(r"^week\d+_", "", path.name)
    want = Outcome.MATCH
    for prefix, outcome in PREFIXES.items():
        if name.startswith(prefix):
            want = outcome
    got = compile_file(str(path), show_graph=False)
    if got != want:
        pytest.fail(f"{path.name}: got {got}, want {want}", pytrace=False)
