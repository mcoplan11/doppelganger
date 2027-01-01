"""Send transactional emails via Resend.

If RESEND_API_KEY is empty (local dev), just prints the link to stdout.
"""
import html
import sys
import time

import resend

from app_config import settings

ADMIN_EMAIL = "hello@doppelgangerlabs.com"


def _send(to: str, subject: str, html: str) -> None:
    if not settings.resend_api_key:
        print(f"\n[DEV] Email to {to}\nSubject: {subject}\n{html}\n")
        return
    resend.api_key = settings.resend_api_key
    last_exc: Exception | None = None
    for attempt in range(3):
        if attempt:
            time.sleep(5 * attempt)  # 5s, 10s
        try:
            resend.Emails.send({"from": settings.from_email, "to": to, "subject": subject, "html": html})
            return
        except Exception as e:
            last_exc = e
            print(f"[email] send attempt {attempt + 1}/3 failed: {e}", file=sys.stderr, flush=True)
    raise last_exc  # type: ignore[misc]


def send_new_signup_notification(
    *,
    user_id: int,
    email: str,
    total_users: int,
    attribution_json: str | None,
) -> None:
    """ADMIN-ONLY: tell us someone new requested a login link (account created).

    Fires on account creation, before the user clicks the magic link, so it
    includes people who never verify. Callers run this off the request thread;
    _send's retries can take ~15s.
    """
    rows = ""
    if attribution_json:
        try:
            import json
            for k, v in (json.loads(attribution_json) or {}).items():
                if v not in (None, ""):
                    rows += (
                        f"<tr><td style='padding:2px 12px 2px 0;color:#666'>{html.escape(str(k))}</td>"
                        f"<td>{html.escape(str(v))}</td></tr>"
                    )
        except (ValueError, TypeError, AttributeError):
            rows += f"<tr><td colspan=2>{html.escape(attribution_json)}</td></tr>"
    body = (
        f"<h2 style='margin-bottom:4px'>New signup: {html.escape(email)}</h2>"
        f"<p>User #{user_id} · {total_users} users total</p>"
        + (f"<table style='margin:16px 0;border-collapse:collapse'>{rows}</table>" if rows
           else "<p style='color:#666'>No referrer/UTM attribution captured.</p>")
        + "<p style='color:#666'>Sent when the login link is requested; they may not have clicked it yet.</p>"
    )
    _send(ADMIN_EMAIL, f"🎉 New signup: {email}", body)


def send_magic_link(to_email: str, magic_url: str) -> None:
    _send(
        to_email,
        "Your login link for Doppelganger",
        f"""
        <p>Click the link below to log in. It expires in 15 minutes.</p>
        <p><a href="{magic_url}" style="font-size:18px">Log in →</a></p>
        <p style="color:#888;font-size:12px">If you didn't request this, ignore this email.</p>
        """,
    )


def send_user_run_complete(
    *,
    run_id: int,
    to_email: str | None,
    survey_name: str | None,
    is_smoke: bool,
    status: str,
    n_completed: int,
    n_participants: int,
    credits_used: int,
) -> None:
    """Tell the user their run finished, with a link to the results.

    USER-FACING: never include model identities, provider errors, or anything
    from the admin notification. The run page already shows the (anonymized,
    user-safe) details, so this email only links there. Failures are swallowed
    so a notification problem never affects the run outcome.
    """
    if not to_email or to_email == "unknown":
        return
    try:
        run_url = f"{settings.frontend_url.rstrip('/')}/run/{run_id}"
        run_type = "trial run" if is_smoke else "simulation"
        # "of <b>Name</b>" when we know the survey, else "(Run #N)".
        label = survey_name or f"Run #{run_id}"
        of_what = f"of <b>{html.escape(survey_name)}</b>" if survey_name else f"(Run #{run_id})"

        if status == "done":
            subject = f"Your {run_type} is ready: {label}"
            if is_smoke:
                detail = "No credits were charged for this trial run."
            else:
                detail = f"{credits_used} credit{'s' if credits_used != 1 else ''} used."
            body = f"""
            <p>Your {run_type} {of_what} has finished.</p>
            <p>{n_completed} of {n_participants} AI respondents completed the survey.
            {detail}</p>
            <p><a href="{run_url}" style="font-size:18px">View your results →</a></p>
            """
        else:
            subject = f"Your {run_type} didn't complete: {label}"
            body = f"""
            <p>Unfortunately your {run_type} {of_what} didn't complete.
            No credits were charged.</p>
            <p><a href="{run_url}" style="font-size:18px">See what happened →</a></p>
            <p>You can start it again from the run page. If it keeps failing, just
            reply to this email and we'll take a look.</p>
            """

        _send(to_email, subject, body)
        print(f"[run {run_id}] user notification sent ({status})", flush=True)
    except Exception as e:
        print(f"[run {run_id}] user notification FAILED: {e}", file=sys.stderr, flush=True)


def survey_name_from_qsf(qsf_json: str | None) -> str | None:
    """Best-effort survey title from an uploaded .qsf (QSF-mode runs)."""
    if not qsf_json:
        return None
    try:
        import json
        name = ((json.loads(qsf_json) or {}).get("SurveyEntry") or {}).get("SurveyName")
        if not isinstance(name, str):
            return None
        return name.strip() or None
    except Exception:
        return None


def _models_table_html(models: list[dict]) -> str:
    """Render the internal per-model breakdown table (admin email only)."""
    td = "padding:2px 12px 2px 0"
    rows = []
    for m in models:
        sessions = f"{m.get('n_completed', 0)} done"
        if m.get("failed"):
            sessions += f", {m['failed']} failed"
        copy = f"<code>{m['ai_survey_id']}</code>" if m.get("ai_survey_id") else "—"
        rows.append(
            "<tr>"
            f"<td style='{td}'><b>{m.get('label', '?')}</b></td>"
            f"<td style='{td}'><code>{m.get('model', '?')}</code></td>"
            f"<td style='{td}'>{sessions}</td>"
            f"<td style='padding:2px 0'>{copy}</td>"
            "</tr>"
        )
        if m.get("error"):
            rows.append(
                f"<tr><td colspan='4' style='padding:0 0 6px;color:#c00'>{m['error']}</td></tr>"
            )
    return (
        "<p><b>Models (internal):</b></p>"
        "<table style='border-collapse:collapse;font-size:13px'>"
        f"<tr style='color:#666'><td style='{td}'>Label</td>"
        f"<td style='{td}'>Model</td><td style='{td}'>Sessions</td>"
        "<td style='padding:2px 0'>AI copy</td></tr>"
        f"{''.join(rows)}</table>"
    )


def send_run_notification(
    *,
    run_id: int,
    user_email: str,
    survey_id: str,
    ai_survey_id: str | None,
    is_smoke: bool,
    status: str,
    credits_used: int,
    n_participants: int,
    duration_seconds: int,
    branch_counts: dict,
    error: str | None,
    models: list[dict] | None = None,
) -> None:
    """Email the admin when a simulation run finishes (any outcome).

    ADMIN-ONLY: this is internal analytics, so ``models`` may include the real
    model identities (unlike every user-facing surface, which is anonymized).
    Each item: {label, model, ai_survey_id, n_completed, failed, error}.
    """
    try:
        run_type = "Trial run" if is_smoke else "Simulation"
        mins, secs = divmod(duration_seconds, 60)
        duration = f"{mins}m {secs}s" if mins else f"{secs}s"
        icon = "✅" if status == "done" else "⚠️"
        subject = f"{icon} {run_type} #{run_id} {status} — {survey_id}"

        # Per-model ensemble breakdown (internal — shows real model ids).
        models_html = ""
        if models:
            models_html = _models_table_html(models)

        conditions_html = ""
        if branch_counts:
            rows = "".join(
                f"<tr><td style='padding:2px 12px 2px 0'>{k}</td>"
                f"<td style='padding:2px 0'><b>{v}</b></td></tr>"
                for k, v in branch_counts.items()
            )
            conditions_html = f"<p><b>Conditions:</b></p><table>{rows}</table>"

        error_html = (
            f"<p style='color:#c00'><b>Error:</b> {error}</p>" if error else ""
        )

        html = f"""
        <h2 style='margin-bottom:4px'>{icon} {run_type} #{run_id}: <code>{status}</code></h2>
        <table style='margin:16px 0;border-collapse:collapse'>
          <tr><td style='padding:2px 12px 2px 0;color:#666'>User</td><td><b>{user_email}</b></td></tr>
          <tr><td style='padding:2px 12px 2px 0;color:#666'>Survey</td><td><code>{survey_id}</code></td></tr>
          {"<tr><td style='padding:2px 12px 2px 0;color:#666'>AI copy</td><td><code>" + ai_survey_id + "</code></td></tr>" if ai_survey_id else ""}
          <tr><td style='padding:2px 12px 2px 0;color:#666'>Participants</td><td><b>{credits_used} / {n_participants}</b></td></tr>
          <tr><td style='padding:2px 12px 2px 0;color:#666'>Duration</td><td>{duration}</td></tr>
          <tr><td style='padding:2px 12px 2px 0;color:#666'>Type</td><td>{run_type}</td></tr>
        </table>
        {models_html}
        {conditions_html}
        {error_html}
        """

        _send(ADMIN_EMAIL, subject, html)
        print(f"[run {run_id}] admin notification sent: {subject}", flush=True)
    except Exception as e:
        # Never let a notification failure affect the run outcome
        print(f"[run {run_id}] admin notification FAILED (all retries exhausted): {e}", file=sys.stderr, flush=True)
