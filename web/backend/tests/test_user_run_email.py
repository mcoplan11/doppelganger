"""User-facing "your run finished" email."""
import email_client


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(email_client, "_send",
                        lambda to, subject, html: sent.append((to, subject, html)))
    monkeypatch.setattr(email_client.settings, "frontend_url", "https://app.example.com/")
    return sent


def _call(**overrides):
    kw = dict(
        run_id=42, to_email="researcher@uni.edu", survey_name="Price framing",
        is_smoke=False, status="done", n_completed=10, n_participants=10,
        credits_used=10,
    )
    kw.update(overrides)
    email_client.send_user_run_complete(**kw)


def test_done_email_goes_to_user_with_results_link(monkeypatch):
    sent = _capture(monkeypatch)
    _call()
    assert len(sent) == 1
    to, subject, html = sent[0]
    assert to == "researcher@uni.edu"
    assert "ready" in subject and "Price framing" in subject
    assert 'href="https://app.example.com/run/42"' in html
    assert "10 of 10" in html
    assert "10 credits used" in html


def test_trial_run_mentions_no_charge(monkeypatch):
    sent = _capture(monkeypatch)
    _call(is_smoke=True, credits_used=0, n_participants=2, n_completed=2)
    _, subject, html = sent[0]
    assert "trial run" in subject
    assert "No credits were charged" in html


def test_failed_email(monkeypatch):
    sent = _capture(monkeypatch)
    _call(status="failed", n_completed=0, credits_used=0, survey_name=None)
    _, subject, html = sent[0]
    assert "didn't complete" in subject and "Run #42" in subject
    assert "your simulation (Run #42) didn't complete" in html
    assert "No credits were charged" in html
    assert "/run/42" in html


def test_survey_name_is_html_escaped(monkeypatch):
    sent = _capture(monkeypatch)
    _call(survey_name="<script>alert(1)</script>")
    assert "<script>" not in sent[0][2]
    assert "&lt;script&gt;" in sent[0][2]


def test_skips_unknown_or_missing_recipient(monkeypatch):
    sent = _capture(monkeypatch)
    _call(to_email="unknown")
    _call(to_email=None)
    _call(to_email="")
    assert sent == []


def test_send_failure_is_swallowed(monkeypatch):
    def boom(*a):
        raise RuntimeError("resend down")
    monkeypatch.setattr(email_client, "_send", boom)
    _call()  # must not raise


def test_failed_email_uses_survey_name_when_known(monkeypatch):
    sent = _capture(monkeypatch)
    _call(status="failed", n_completed=0, credits_used=0)
    _, subject, html = sent[0]
    assert subject == "Your simulation didn't complete: Price framing"
    assert "your simulation of <b>Price framing</b> didn't complete" in html


def test_survey_name_from_qsf():
    import json
    qsf = json.dumps({"SurveyEntry": {"SurveyName": "  Brand study  "}, "SurveyElements": []})
    assert email_client.survey_name_from_qsf(qsf) == "Brand study"
    assert email_client.survey_name_from_qsf(None) is None
    assert email_client.survey_name_from_qsf("not json") is None
    assert email_client.survey_name_from_qsf(json.dumps({"SurveyEntry": {}})) is None
