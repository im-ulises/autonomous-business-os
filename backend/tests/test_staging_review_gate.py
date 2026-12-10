"""Release gate unit tests; no GitHub credentials required."""
import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location("release_gate", Path(__file__).resolve().parents[1] / "scripts/staging_review_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
SHA = "a" * 40
PULL = {"head":{"sha":SHA},"user":{"login":"author"}}
CHECKS = [{"name":name,"head_sha":SHA,"status":"completed","conclusion":"success"} for name in ("build","test","typecheck","pyodide-dry-run")]
REVIEW = {"id":1,"state":"APPROVED","commit_id":SHA,"author_association":"COLLABORATOR","user":{"login":"reviewer","type":"User"}}


def test_staging_gate_accepts_exact_reviewed_candidate():
    gate.verify(SHA,PULL,CHECKS,[REVIEW])


@pytest.mark.parametrize("reviews",[
    [],
    [{**REVIEW,"commit_id":"b"*40}],
    [{**REVIEW,"user":{"login":"author","type":"User"}}],
    [{**REVIEW,"user":{"login":"bot","type":"Bot"}}],
    [{**REVIEW,"author_association":"NONE"}],
    [REVIEW,{**REVIEW,"id":2,"state":"CHANGES_REQUESTED"}],
    [REVIEW,{**REVIEW,"id":2,"state":"DISMISSED"}],
])
def test_staging_gate_rejects_missing_or_invalid_review(reviews):
    with pytest.raises(SystemExit):
        gate.verify(SHA,PULL,CHECKS,reviews)


def test_staging_gate_rejects_failed_check():
    with pytest.raises(SystemExit):
        gate.verify(SHA,PULL,[{**CHECKS[0],"conclusion":"failure"},*CHECKS[1:]],[REVIEW])
