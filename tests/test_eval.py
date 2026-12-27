from evals import run_eval

from app import llm

CONTACTS = run_eval.read_csv(run_eval.HERE / "contacts_100.csv")


def test_dataset_has_100_unique_fictional_contacts():
    assert len(CONTACTS) == 100
    assert len({c["email"] for c in CONTACTS}) == 100
    assert all(c["email"].endswith("@example.com") for c in CONTACTS)


def test_run_saves_rows_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_MODE", "mock")
    path = tmp_path / "results.csv"
    run_eval.run(CONTACTS, path, delay=0, limit=2)
    run_eval.run(CONTACTS, path, delay=0, limit=3)
    assert [r["id"] for r in run_eval.read_csv(path)] == ["1", "2", "3", "4", "5"]


def test_stops_after_three_failures(tmp_path, monkeypatch):
    calls = []

    def fail(*args):
        calls.append(args)
        raise llm.LLMError("request_failed")

    monkeypatch.setattr(llm, "analyse_enquiry", fail)
    run_eval.run(CONTACTS, tmp_path / "results.csv", delay=0, limit=None)
    assert len(calls) == 3


def test_scoring():
    row = {"id": "1", "expected_intent": "other", "intent": "other",
           "expected_priority": "low", "priority": "high",
           "budget_stated": "no", "budget": "Unknown",
           "timeline_stated": "no", "timeline": "next week"}
    text = run_eval.summarise([row], 100)
    assert "Intent correct: 1/1" in text
    assert "Priority correct: 0/1" in text
    assert "Budget handled correctly: 1/1" in text
    assert "Timeline handled correctly: 0/1" in text