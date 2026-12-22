"""Tests for the QSF-mode fixes: in-page display logic, carry-forward,
branch labeling, multi-answer matrices, FORM splitting, and type validation.

Each of these started as a silent-corruption bug found in the 2026-11-16
QSF-mode review (run #89 was the trigger): questions vanished, garbage was
recorded as answers, or every respondent's branch came back "unknown".
"""
import json

from gemini_client import _schema_for_question
from qsf_engine import LocalSessionEngine, parse_qsf, validate_qsf
from simulator import _gemini_answers_to_qualtrics


def _qsf(questions: list[dict], block_elements: list[str] | None = None,
         flow: list[dict] | None = None, blocks: list[dict] | None = None) -> dict:
    """Assemble a minimal QSF around the given question payloads."""
    if blocks is None:
        qids = block_elements or [q["QuestionID"] for q in questions]
        blocks = [{
            "Type": "Default", "ID": "BL_1", "Description": "Main block",
            "BlockElements": [{"Type": "Question", "QuestionID": qid} for qid in qids],
        }]
    if flow is None:
        flow = [{"Type": "Block", "ID": "BL_1", "FlowID": "FL_2"}]
    return {
        "SurveyEntry": {"SurveyName": "test"},
        "SurveyElements": (
            [{"Element": "SQ", "Payload": p} for p in questions]
            + [{"Element": "BL", "Payload": blocks}]
            + [{"Element": "FL", "Payload": {"Flow": flow, "Type": "Root", "FlowID": "FL_1"}}]
        ),
    }


def _mc(qid: str, text: str, choices: dict[str, str], **extra) -> dict:
    return {
        "QuestionID": qid, "QuestionType": "MC", "Selector": "SAVR",
        "DataExportTag": qid.lower(), "QuestionText": text,
        "Choices": {k: {"Display": v} for k, v in choices.items()},
        "ChoiceOrder": list(choices.keys()), **extra,
    }


def _inpage_dl(src_qid: str, cid: str) -> dict:
    return {
        "0": {"0": {"LogicType": "Question", "QuestionID": src_qid,
                    "Operator": "Selected",
                    "LeftOperand": f"q://{src_qid}/SelectableChoice/{cid}",
                    "Type": "Expression"},
              "Type": "If"},
        "Type": "BooleanExpression", "inPage": True,
    }


def _start(parsed, seed=1):
    eng = LocalSessionEngine(parsed, seed=seed)
    return eng, eng.start_session(parsed.definition)


def _select(cid: str) -> dict:
    return {cid: {"selected": True}}


# ── In-page display logic ────────────────────────────────────────────────────

def _inpage_survey():
    return parse_qsf(json.dumps(_qsf([
        _mc("QID1", "Yes or no?", {"1": "Yes", "2": "No"}),
        {"QuestionID": "QID2", "QuestionType": "TE", "Selector": "SL",
         "DataExportTag": "why", "QuestionText": "Why yes?",
         "DisplayLogic": _inpage_dl("QID1", "1")},
    ])))


def test_inpage_dl_passes_validation():
    assert validate_qsf(_inpage_survey()) == []


def test_inpage_question_revealed_when_condition_met():
    eng, blk = _start(_inpage_survey())
    assert [q.qid for q in blk.questions] == ["QID1"]
    blk2 = eng.advance_session(None, blk.session_id, {"QID1": _select("1")})
    assert [q.qid for q in blk2.questions] == ["QID2"]
    blk3 = eng.advance_session(None, blk2.session_id, {"QID2": "because"})
    assert blk3.done


def test_inpage_question_hidden_when_condition_not_met():
    eng, blk = _start(_inpage_survey())
    blk2 = eng.advance_session(None, blk.session_id, {"QID1": _select("2")})
    assert blk2.done and blk2.questions == []


def test_inpage_chain_reveals_in_waves():
    parsed = parse_qsf(json.dumps(_qsf([
        _mc("QID1", "Pick A?", {"1": "A", "2": "B"}),
        _mc("QID2", "Pick C?", {"1": "C", "2": "D"},
            DisplayLogic=_inpage_dl("QID1", "1")),
        {"QuestionID": "QID3", "QuestionType": "TE", "Selector": "SL",
         "DataExportTag": "q3", "QuestionText": "Why C?",
         "DisplayLogic": _inpage_dl("QID2", "1")},
    ])))
    eng, blk = _start(parsed)
    blk2 = eng.advance_session(None, blk.session_id, {"QID1": _select("1")})
    assert [q.qid for q in blk2.questions] == ["QID2"]
    blk3 = eng.advance_session(None, blk2.session_id, {"QID2": _select("1")})
    assert [q.qid for q in blk3.questions] == ["QID3"]


# ── Carry-forward ────────────────────────────────────────────────────────────

def _carry_survey(locator: str, two_blocks: bool = True):
    q1 = _mc("QID1", "Which snacks do you like?", {"1": "Chips", "2": "Fruit", "3": "Nuts"},
             Selector="MAVR")
    q2 = _mc("QID2", "Which is your favorite?", {})
    q2.pop("ChoiceOrder")
    q2["Choices"] = {}
    q2["DynamicChoicesData"] = {"Locator": locator, "Type": "DynamicChoices"}
    blocks = [
        {"Type": "Default", "ID": "BL_1", "Description": "First",
         "BlockElements": [{"Type": "Question", "QuestionID": "QID1"}]},
        {"Type": "Default", "ID": "BL_2", "Description": "Second",
         "BlockElements": [{"Type": "Question", "QuestionID": "QID2"}]},
    ]
    flow = [{"Type": "Block", "ID": "BL_1", "FlowID": "FL_2"},
            {"Type": "Block", "ID": "BL_2", "FlowID": "FL_3"}]
    return parse_qsf(json.dumps(_qsf([q1, q2], blocks=blocks, flow=flow)))


def test_carry_forward_selected_choices():
    parsed = _carry_survey("q://QID1/SelectedChoices")
    assert validate_qsf(parsed) == []
    eng, blk = _start(parsed)
    blk2 = eng.advance_session(None, blk.session_id,
                               {"QID1": {"1": {"selected": True}, "3": {"selected": True}}})
    q2 = blk2.questions[0]
    assert q2.qid == "QID2"
    assert [(c.choice_id, c.text) for c in q2.choices] == [("1", "Chips"), ("3", "Nuts")]


def test_carry_forward_unselected_choices():
    parsed = _carry_survey("q://QID1/UnselectedChoices")
    eng, blk = _start(parsed)
    blk2 = eng.advance_session(None, blk.session_id, {"QID1": _select("2")})
    assert [c.text for c in blk2.questions[0].choices] == ["Chips", "Nuts"]


def test_carry_forward_empty_skips_question():
    parsed = _carry_survey("q://QID1/SelectedChoices")
    eng, blk = _start(parsed)
    # Select nothing: carried set is empty, QID2 should never appear.
    blk2 = eng.advance_session(None, blk.session_id, {"QID1": {}})
    assert blk2.done and blk2.questions == []


def test_carry_forward_bad_locator_rejected():
    parsed = _carry_survey("q://QID1/ChoiceGroup/AllChoices")
    problems = validate_qsf(parsed)
    assert any("carries forward" in p and "hello@doppelgangerlabs.com" in p
               for p in problems)


# ── Branch labeling ──────────────────────────────────────────────────────────

def test_qsf_randomizer_arms_resolve_blocks_and_names():
    blocks = [
        {"Type": "Default", "ID": "BL_A", "Description": "Treatment",
         "BlockElements": [{"Type": "Question", "QuestionID": "QID1"}]},
        {"Type": "Default", "ID": "BL_B", "Description": "Control",
         "BlockElements": [{"Type": "Question", "QuestionID": "QID2"}]},
    ]
    flow = [{
        "Type": "BlockRandomizer", "FlowID": "FL_9", "SubSet": 1,
        "Flow": [
            {"Type": "Standard", "ID": "BL_A", "FlowID": "FL_10"},
            {"Type": "Standard", "ID": "BL_B", "FlowID": "FL_11"},
        ],
    }]
    parsed = parse_qsf(json.dumps(_qsf([
        _mc("QID1", "T?", {"1": "y"}), _mc("QID2", "C?", {"1": "y"}),
    ], blocks=blocks, flow=flow)))
    branches = parsed.definition.branches
    assert [b.block_ids for b in branches] == [["BL_A"], ["BL_B"]]
    assert [b.description for b in branches] == ["Treatment", "Control"]
    # branch_for_qid is what _detect_branch uses on the first emitted block.
    assert parsed.definition.branch_for_qid("QID1") == "FL_10"
    assert parsed.definition.branch_for_qid("QID2") == "FL_11"


# ── Multi-answer matrices ────────────────────────────────────────────────────

def _multi_matrix_q():
    from qualtrics_client import _parse_question
    return _parse_question("QIDM", {
        "QuestionType": "Matrix", "Selector": "Likert",
        "SubSelector": "MultipleAnswer", "DataExportTag": "m",
        "QuestionText": "Check all that apply.",
        "Choices": {"1": {"Display": "Row 1"}, "2": {"Display": "Row 2"}},
        "ChoiceOrder": ["1", "2"],
        "Answers": {"1": {"Display": "A"}, "2": {"Display": "B"}},
        "AnswerOrder": ["1", "2"],
    })


def test_multi_answer_matrix_schema_is_array_per_row():
    schema = _schema_for_question(_multi_matrix_q())
    row = schema["properties"]["1"]
    assert row["type"] == "array"
    assert row["items"]["enum"] == ["1", "2"]


def test_multi_answer_matrix_submission_shape():
    q = _multi_matrix_q()
    out = _gemini_answers_to_qualtrics([q], {"QIDM": {"1": ["1", "2"], "2": ["2"]}})
    assert out["QIDM"]["1"] == {"1": {"selected": True}, "2": {"selected": True}}
    assert out["QIDM"]["2"] == {"2": {"selected": True}}


# ── FORM splitting ───────────────────────────────────────────────────────────

def test_te_form_splits_into_per_field_items():
    parsed = parse_qsf(json.dumps(_qsf([{
        "QuestionID": "QID7", "QuestionType": "TE", "Selector": "FORM",
        "DataExportTag": "contact", "QuestionText": "Tell us about yourself.",
        "Choices": {"1": {"Display": "First name"}, "2": {"Display": "Occupation"}},
        "ChoiceOrder": ["1", "2"],
    }])))
    assert "QID7" not in parsed.questions
    f1, f2 = parsed.questions["QID7_1"], parsed.questions["QID7_2"]
    assert "First name" in f1.prompt_text and "Occupation" in f2.prompt_text
    assert f1.question_type == "TE" and not f1.choices
    eng, blk = _start(parsed)
    assert [q.qid for q in blk.questions] == ["QID7_1", "QID7_2"]


# ── Type validation: drops and rejections ────────────────────────────────────

def test_artifact_types_are_dropped_silently():
    parsed = parse_qsf(json.dumps(_qsf([
        _mc("QID1", "Real question?", {"1": "Yes"}),
        {"QuestionID": "QID8", "QuestionType": "FileUpload", "Selector": "FileUpload",
         "DataExportTag": "upload", "QuestionText": "Upload your receipt."},
    ], block_elements=["QID1", "QID8"])))
    assert validate_qsf(parsed) == []
    assert "QID8" not in parsed.questions


def test_rank_order_rejected_with_specific_reason():
    parsed = parse_qsf(json.dumps(_qsf([
        {"QuestionID": "QID9", "QuestionType": "RO", "Selector": "DND",
         "DataExportTag": "rank_snacks", "QuestionText": "Rank these snacks.",
         "Choices": {"1": {"Display": "Chips"}}, "ChoiceOrder": ["1"]},
    ])))
    problems = validate_qsf(parsed)
    assert len(problems) == 1
    p = problems[0]
    assert "rank_snacks" in p and "Rank Order" in p
    assert "Qualtrics API connection" in p and "hello@doppelgangerlabs.com" in p


def test_bipolar_matrix_rejected_with_specific_reason():
    parsed = parse_qsf(json.dumps(_qsf([{
        "QuestionID": "QID10", "QuestionType": "Matrix", "Selector": "Bipolar",
        "SubSelector": "SingleAnswer", "DataExportTag": "bipolar_q",
        "QuestionText": "Rate these.",
        "Choices": {"1": {"Display": "S1"}}, "ChoiceOrder": ["1"],
        "Answers": {"1": {"Display": "1"}}, "AnswerOrder": ["1"],
    }])))
    problems = validate_qsf(parsed)
    assert any("bipolar_q" in p and "matrix variant" in p for p in problems)
