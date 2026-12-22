"""Regression test: Matrix questions must parse with statements as
sub_questions and the scale as choices.

In both QSF payloads and survey-definitions responses, Matrix questions store
the row statements under ``Choices`` and the scale points under ``Answers`` —
the reverse of every other question type. The parser used to map these
verbatim, so QSF-mode matrices were presented to the models with the axes
inverted (scale labels as rows, statements as the selectable options) and no
model could answer coherently (first reported by a real user, run #89).
"""
from qualtrics_client import _parse_question

# Shape mirrors QID110 from the reporting user's survey: 4 statements rated
# on a 5-point likelihood scale.
_MATRIX_PAYLOAD = {
    "QuestionType": "Matrix",
    "Selector": "Likert",
    "SubSelector": "SingleAnswer",
    "DataExportTag": "Q_shows",
    "QuestionText": "How likely are you to watch any of the following shows?",
    "Choices": {
        "1": {"Display": "Show A"},
        "2": {"Display": "Show B"},
        "3": {"Display": "Show C"},
        "4": {"Display": "Show D"},
    },
    "ChoiceOrder": ["1", "2", "3", "4"],
    "Answers": {
        "1": {"Display": "Very unlikely"},
        "2": {"Display": "Unlikely"},
        "3": {"Display": "Neutral"},
        "4": {"Display": "Likely"},
        "5": {"Display": "Very likely"},
    },
    "AnswerOrder": ["1", "2", "3", "4", "5"],
}

_MC_PAYLOAD = {
    "QuestionType": "MC",
    "Selector": "SAVR",
    "DataExportTag": "Q_mc",
    "QuestionText": "Pick one.",
    "Choices": {"1": {"Display": "Yes"}, "2": {"Display": "No"}},
    "ChoiceOrder": ["1", "2"],
}


def test_matrix_statements_become_sub_questions():
    q = _parse_question("QID110", _MATRIX_PAYLOAD)
    assert [s.text for s in q.sub_questions] == [
        "Show A", "Show B", "Show C", "Show D",
    ]
    assert [c.text for c in q.choices] == [
        "Very unlikely", "Unlikely", "Neutral", "Likely", "Very likely",
    ]


def test_matrix_scale_ids_are_the_selectable_choices():
    q = _parse_question("QID110", _MATRIX_PAYLOAD)
    assert [c.choice_id for c in q.choices] == ["1", "2", "3", "4", "5"]
    assert [s.choice_id for s in q.sub_questions] == ["1", "2", "3", "4"]


def test_non_matrix_choices_unaffected():
    q = _parse_question("QID1", _MC_PAYLOAD)
    assert [c.text for c in q.choices] == ["Yes", "No"]
    assert q.sub_questions == []
