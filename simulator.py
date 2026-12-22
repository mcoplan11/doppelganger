from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from gemini_client import BatchInput, GeminiClient, is_answerable
from personas import Persona
from qualtrics_client import QualtricsClient, Question, SessionBlock, SurveyDefinition


# Default cross-persona-batch threshold: above this, run_many switches to the
# Gemini Batch API (50% cost). Set to 1 so any multi-session run uses batch.
DEFAULT_BATCH_THRESHOLD = 1


_NUMERIC_HINTS = (
    "percent", "%", "0-100", "0 to 100",
    "please enter the number", "enter your age", "in years",
    "how many", "how much",
)


def _looks_numeric(q: Question) -> bool:
    text = (q.prompt_text or "").lower()
    return any(h in text for h in _NUMERIC_HINTS)


def _extract_number(value: Any) -> str:
    # Pull the first integer (incl. negatives) from the LLM's free-form response,
    # so answers like "60%", "around 50", or "$25" get reduced to the numeric
    # value Qualtrics's text-entry validation will accept.
    m = re.search(r"-?\d+", str(value))
    return m.group(0) if m else str(value)


@dataclass
class SessionRun:
    persona: Persona
    session_id: str
    branch_id: str | None
    branch_description: str | None
    embedded_data: dict[str, Any] = field(default_factory=dict)
    answers: dict[str, Any] = field(default_factory=dict)
    completed: bool = False
    error: str | None = None


def run_session(
    qualtrics: QualtricsClient,
    gemini: GeminiClient,
    survey: SurveyDefinition,
    persona: Persona,
) -> SessionRun:
    """Start a Qualtrics session, have the persona answer every block until done."""
    run = SessionRun(
        persona=persona,
        session_id="",
        branch_id=None,
        branch_description=None,
    )

    answer_history: list[tuple[Question, Any]] = []
    # Descriptive (DB) blocks carry scenario/instruction text — they're not
    # answered but they prime the persona for later questions. Accumulate them
    # in reading order so each call to the LLM sees the same context the
    # respondent would have read on screen by that point.
    read_context: list[Question] = []
    try:
        block = qualtrics.start_session(survey)
        run.session_id = block.session_id
        run.branch_id = _detect_branch(survey, block)
        run.branch_description = _branch_description(survey, run.branch_id)
        run.embedded_data = dict(block.embedded_data or {})

        current_block = block
        while not current_block.done:
            for q in current_block.questions:
                # image_urls counts too: a DB block can be a pure image stimulus
                # (e.g. the ad being rated) with no text at all.
                if q.question_type == "DB" and (q.prompt_text or q.image_urls):
                    read_context.append(q)

            answers = gemini.answer_block(
                persona=persona,
                questions=current_block.questions,
                prior_answers=answer_history,
                read_context=read_context,
                survey_name=survey.name,
            )

            for q in current_block.questions:
                if q.qid in answers:
                    run.answers[q.qid] = answers[q.qid]
                    answer_history.append((q, answers[q.qid]))

            submission = _gemini_answers_to_qualtrics(current_block.questions, answers)
            current_block = qualtrics.advance_session(survey, run.session_id, submission)

            # Embedded data values can be set partway through the flow (e.g.
            # by a Randomizer after a consent block). Refresh from the latest
            # session state so we capture the assignment whenever it lands.
            if current_block.embedded_data:
                run.embedded_data.update(current_block.embedded_data)
            if run.branch_id is None:
                run.branch_id = _detect_branch(survey, current_block)
                run.branch_description = _branch_description(survey, run.branch_id)

        run.completed = True
    except Exception as e:
        run.error = f"{type(e).__name__}: {e}"
    return run


def run_many(
    qualtrics: QualtricsClient,
    gemini: GeminiClient,
    survey: SurveyDefinition,
    personas: list[Persona],
    runs_per_persona: int,
    out_dir: "Path | None" = None,
    use_batch: bool | None = None,
    batch_threshold: int = DEFAULT_BATCH_THRESHOLD,
    on_progress: "Callable[[int], None] | None" = None,
    max_pending_seconds: int = 30 * 60,
    is_cancelled: "Callable[[], bool] | None" = None,
    log_prefix: str = "",
) -> list[SessionRun]:
    """Run each persona through the survey N times.

    Default (`use_batch=None`): auto-detect. Switches to the Gemini Batch API
    (50% cost discount) when total sessions > batch_threshold; uses per-persona
    sync calls otherwise. Pass use_batch=True/False to override explicitly.

    `on_progress(n)` is called after each batch round with the cumulative count
    of completed sessions so the caller can report live progress.

    `is_cancelled()` is polled between rounds/sessions; if it returns True the
    run stops immediately and returns whatever completed so far.

    `log_prefix` is prepended to every progress line — the ensemble runner uses
    it to tag each model's output (e.g. "[run 52][Model A] ") since the models
    run in parallel and otherwise interleave indistinguishably. Defaults to ""
    so CLI/experiment output is unchanged.
    """
    total_sessions = len(personas) * runs_per_persona
    if use_batch is None:
        use_batch = total_sessions > batch_threshold

    if use_batch:
        # NB: "batched runner" is the round-based loop, NOT necessarily the real
        # Gemini Batch API. Actual LLM dispatch depends on the client: Gemini
        # Batch API off-Vertex, concurrent sync on Vertex (no inline batch API),
        # and a thread pool for OpenRouter.
        print(f"{log_prefix}Using batched runner "
              f"({total_sessions} sessions > threshold {batch_threshold}).",
              flush=True)
        return _run_many_batched(
            qualtrics, gemini, survey, personas, runs_per_persona, out_dir,
            on_progress, max_pending_seconds, is_cancelled, log_prefix,
        )
    return _run_many_sync(
        qualtrics, gemini, survey, personas, runs_per_persona, out_dir,
        is_cancelled, log_prefix,
    )


def _save_run(out_dir: "Path | None", idx: int, run: SessionRun) -> None:
    if out_dir is None:
        return
    artifact = {
        "session_id": run.session_id,
        "persona": run.persona.name,
        "branch_id": run.branch_id,
        "branch_description": run.branch_description,
        "embedded_data": run.embedded_data,
        "completed": run.completed,
        "error": run.error,
        "answers": run.answers,
    }
    suffix = "completed" if run.completed else "failed"
    (out_dir / f"{idx:03d}_{run.persona.name}_{suffix}.json").write_text(
        json.dumps(artifact, indent=2)
    )


def _is_transient_error(error: str | None) -> bool:
    """True for errors that are worth retrying (upstream capacity / gateway blips).

    Covers model-provider capacity errors (503/429/overloaded) and transient
    Qualtrics gateway/internal errors during session submission (502/504,
    'Gateway Time-out', QHRI_*) which otherwise fail a whole session.
    """
    if not error:
        return False
    return any(s in error for s in (
        "503", "UNAVAILABLE", "429", "Too Many Requests", "overloaded",
        "502", "504", "Gateway Time-out", "Gateway Timeout", "QHRI",
    ))


def _run_session_with_retry(
    qualtrics: QualtricsClient,
    gemini: GeminiClient,
    survey: SurveyDefinition,
    persona: Persona,
    max_retries: int = 3,
) -> SessionRun:
    """Run a single session with per-attempt retry on transient Gemini errors.

    Non-transient errors (bad survey, bad answer, etc.) fail immediately —
    no point retrying those. Transient errors (503, 429) get up to max_retries
    attempts with exponential backoff (30s → 60s → 120s).
    """
    last_run: SessionRun | None = None
    for attempt in range(max_retries):
        if attempt:
            wait = 30 * (2 ** (attempt - 1))  # 30s, 60s, 120s
            print(
                f"    [sync retry {attempt + 1}/{max_retries}] {persona.name} — "
                f"waiting {wait}s (last error: {last_run.error if last_run else '?'})...",
                flush=True,
            )
            time.sleep(wait)
        run = run_session(qualtrics, gemini, survey, persona)
        if run.completed:
            return run
        if _is_transient_error(run.error):
            last_run = run
            continue
        # Non-transient — give up immediately
        return run
    return last_run or run_session(qualtrics, gemini, survey, persona)


def _run_many_sync(
    qualtrics: QualtricsClient,
    gemini: GeminiClient,
    survey: SurveyDefinition,
    personas: list[Persona],
    runs_per_persona: int,
    out_dir: "Path | None",
    is_cancelled: "Callable[[], bool] | None" = None,
    log_prefix: str = "",
) -> list[SessionRun]:
    runs: list[SessionRun] = []
    total = len(personas) * runs_per_persona
    idx = 0
    for persona in personas:
        for i in range(runs_per_persona):
            if is_cancelled and is_cancelled():
                print(f"{log_prefix}[run cancelled] stopping sync run before {persona.name}", flush=True)
                return runs
            idx += 1
            pct = idx * 100 // total if total else 0
            print(f"\n{log_prefix}[{idx}/{total} ({pct}%)] {persona.name} "
                  f"{i + 1}/{runs_per_persona} starting session...", flush=True)
            run = run_session(qualtrics, gemini, survey, persona)
            runs.append(run)
            status = "completed" if run.completed else f"FAILED ({run.error})"
            branch = f" branch={run.branch_description!r}" if run.branch_description else ""
            print(f"{log_prefix}  → {status}{branch}", flush=True)
            _save_run(out_dir, idx, run)
    return runs


@dataclass
class _BatchState:
    """Per-session running state for the cross-persona batched runner."""
    idx: int
    persona: Persona
    run: SessionRun
    current_block: SessionBlock | None = None
    answer_history: list[tuple[Question, Any]] = field(default_factory=list)
    read_context: list[Question] = field(default_factory=list)


def _run_many_batched(
    qualtrics: QualtricsClient,
    gemini: GeminiClient,
    survey: SurveyDefinition,
    personas: list[Persona],
    runs_per_persona: int,
    out_dir: "Path | None",
    on_progress: "Callable[[int], None] | None" = None,
    max_pending_seconds: int = 30 * 60,
    is_cancelled: "Callable[[], bool] | None" = None,
    log_prefix: str = "",
) -> list[SessionRun]:
    """Cross-persona batched runner.

    Pattern: start all sessions sync. Then loop — collect each active session's
    current-block questions into a single Gemini batch request, wait for the
    batch round to resolve, distribute answers back, then advance each
    session's Qualtrics state. Repeat until every session is done or errored.
    """
    total_sessions = len(personas) * runs_per_persona
    states: list[_BatchState] = []
    flat_idx = 0
    # Log the reason for the first few start failures live (not just the final
    # count) so a startup problem — e.g. Qualtrics rate-limiting a 600-wide run —
    # is diagnosable straight from the Railway log without waiting for the
    # post-run error summary. Throttled so a mass failure can't flood the log.
    MAX_START_ERRORS_LOGGED = 5
    start_errors_logged = 0
    print(f"{log_prefix}Phase 1: starting {total_sessions} Qualtrics sessions...",
          flush=True)
    for persona in personas:
        for i in range(runs_per_persona):
            flat_idx += 1
            run = SessionRun(persona=persona, session_id="", branch_id=None,
                             branch_description=None)
            state = _BatchState(idx=flat_idx, persona=persona, run=run)
            try:
                block = qualtrics.start_session(survey)
                run.session_id = block.session_id
                run.branch_id = _detect_branch(survey, block)
                run.branch_description = _branch_description(survey, run.branch_id)
                run.embedded_data = dict(block.embedded_data or {})
                state.current_block = block
            except Exception as e:
                run.error = f"{type(e).__name__}: {e}"
                _save_run(out_dir, flat_idx, run)
                if start_errors_logged < MAX_START_ERRORS_LOGGED:
                    start_errors_logged += 1
                    print(f"{log_prefix}  start_session failed "
                          f"({flat_idx}/{total_sessions}): {run.error}", flush=True)
                    if start_errors_logged == MAX_START_ERRORS_LOGGED:
                        print(f"{log_prefix}  (further start_session errors "
                              f"suppressed — see the count below)", flush=True)
            states.append(state)
    n_start_failed = sum(1 for s in states if s.run.error)
    print(f"{log_prefix}Sessions started. {n_start_failed} failed at start.",
          flush=True)

    round_idx = 0
    while True:
        if is_cancelled and is_cancelled():
            print(f"{log_prefix}[run cancelled] stopping batched run after round {round_idx}", flush=True)
            return [s.run for s in states]
        active = [s for s in states
                  if not s.run.completed and not s.run.error
                  and s.current_block is not None and not s.current_block.done]
        if not active:
            break
        round_idx += 1

        # Build one BatchInput per (session, answerable question).
        # Splitting into single-question requests keeps each JSON schema to
        # exactly one required property — the Gemini Batch API silently drops
        # keys from multi-property required schemas, causing Qualtrics 400s.
        # Per-question results are merged back into per-session dicts below.
        inputs: list[BatchInput] = []
        # composite_key = "{session_id}::{qid}" → (state, question)
        key_map: dict[str, tuple[_BatchState, Question]] = {}
        # Sessions whose current block has no answerable questions
        db_only: list[_BatchState] = []

        for s in active:
            for q in s.current_block.questions:
                # image_urls counts too: a DB block can be a pure image stimulus.
                if q.question_type == "DB" and (q.prompt_text or q.image_urls):
                    s.read_context.append(q)
            answerable = [q for q in s.current_block.questions if is_answerable(q)]
            if not answerable:
                db_only.append(s)
                continue
            for q in answerable:
                composite_key = f"{s.run.session_id}::{q.qid}"
                inputs.append(BatchInput(
                    key=composite_key,
                    persona=s.persona,
                    answerable=[q],
                    prior_answers=list(s.answer_history),
                    read_context=list(s.read_context),
                    survey_name=survey.name,
                ))
                key_map[composite_key] = (s, q)

        n_q = len(inputs)
        done_so_far = sum(1 for s in states if s.run.completed)
        pct = done_so_far * 100 // total_sessions if total_sessions else 0
        print(f"\n{log_prefix}--- Round {round_idx}: {len(active)} active, "
              f"{done_so_far}/{total_sessions} done ({pct}%) "
              f"— {n_q} question requests ---", flush=True)
        if db_only:
            print(f"{log_prefix}  ({len(db_only)} sessions on all-DB blocks — no Gemini call needed)",
                  flush=True)

        # Merge per-question answers back into per-session dicts.
        # DB-only sessions get an empty answers dict so they still advance.
        session_merged: dict[str, dict[str, Any]] = {
            s.run.session_id: {} for s in db_only
        }
        session_error: dict[str, str] = {}

        if inputs:
            raw = None
            last_batch_err: Exception | None = None
            for batch_attempt in range(3):
                if batch_attempt:
                    wait = 5 * 60  # 5 min between retries
                    print(
                        f"{log_prefix}  Batch attempt {batch_attempt + 1}/3 — waiting {wait//60} min "
                        f"before retry (last error: {last_batch_err})...",
                        flush=True,
                    )
                    time.sleep(wait)
                try:
                    raw = gemini.answer_blocks_batch(
                        inputs,
                        poll_interval_seconds=30,
                        max_pending_seconds=max_pending_seconds,
                        on_progress=lambda msg: print(f"{log_prefix}  {msg}", flush=True),
                    )
                    break
                except Exception as e:
                    last_batch_err = e
                    print(f"{log_prefix}  BATCH ERROR (attempt {batch_attempt + 1}/3): {e}",
                          file=sys.stderr, flush=True)

            if raw is None:
                print(
                    f"{log_prefix}  All batch attempts failed — falling back to sync for "
                    f"{len(active)} remaining sessions. Last error: {last_batch_err}",
                    file=sys.stderr, flush=True,
                )
                for s in active:
                    if is_cancelled and is_cancelled():
                        print(f"{log_prefix}[run cancelled] stopping sync fallback before {s.persona.name}", flush=True)
                        return [s2.run for s2 in states]
                    sync_run = _run_session_with_retry(qualtrics, gemini, survey, s.persona)
                    s.run.completed = sync_run.completed
                    s.run.answers = sync_run.answers
                    s.run.error = sync_run.error
                    s.run.branch_id = sync_run.branch_id
                    s.run.branch_description = sync_run.branch_description
                    s.run.embedded_data = sync_run.embedded_data
                    _save_run(out_dir, s.idx, s.run)
                    status = "✓ completed" if sync_run.completed else f"✗ failed ({sync_run.error})"
                    print(f"{log_prefix}  [sync fallback] {s.persona.name}: {status}", flush=True)
                break

            # Collect batch results; queue any missing/empty answers for a
            # second batch pass (avoids sync calls, keeps 50% cost discount).
            retry_inputs: list[BatchInput] = []
            retry_key_map: dict[str, tuple[_BatchState, Question]] = {}
            for composite_key, single_ans in raw.items():
                s, q = key_map[composite_key]
                sid = s.run.session_id
                if single_ans and q.qid in single_ans:
                    session_merged.setdefault(sid, {}).update(single_ans)
                else:
                    retry_key = f"{sid}::retry::{q.qid}"
                    retry_inputs.append(BatchInput(
                        key=retry_key,
                        persona=s.persona,
                        answerable=[q],
                        prior_answers=list(s.answer_history),
                        read_context=list(s.read_context),
                        survey_name=survey.name,
                    ))
                    retry_key_map[retry_key] = (s, q)

            if retry_inputs:
                print(f"{log_prefix}  Batch retry: {len(retry_inputs)} questions with empty responses...",
                      flush=True)
                try:
                    retry_raw = gemini.answer_blocks_batch(
                        retry_inputs,
                        poll_interval_seconds=30,
                        on_progress=lambda msg: print(f"{log_prefix}    {msg}", flush=True),
                    )
                    for retry_key, single_ans in retry_raw.items():
                        s, q = retry_key_map[retry_key]
                        sid = s.run.session_id
                        if single_ans and q.qid in single_ans:
                            session_merged.setdefault(sid, {}).update(single_ans)
                        else:
                            session_error[sid] = f"batch retry still empty for {q.qid}"
                except Exception as e:
                    for retry_key in retry_inputs:
                        s, q = retry_key_map[retry_key.key]
                        session_error[s.run.session_id] = f"batch retry error: {e}"

        # Advance each session's Qualtrics state.
        for s in active:
            sid = s.run.session_id
            if sid in session_error:
                s.run.error = session_error[sid]
                _save_run(out_dir, s.idx, s.run)
                continue

            answers = session_merged.get(sid, {})

            for q in s.current_block.questions:
                if q.qid in answers:
                    s.run.answers[q.qid] = answers[q.qid]
                    s.answer_history.append((q, answers[q.qid]))

            submission = _gemini_answers_to_qualtrics(s.current_block.questions, answers)
            try:
                next_block = qualtrics.advance_session(survey, s.run.session_id, submission)
            except Exception as e:
                s.run.error = f"{type(e).__name__}: {e}"
                _save_run(out_dir, s.idx, s.run)
                continue

            if next_block.embedded_data:
                s.run.embedded_data.update(next_block.embedded_data)
            if s.run.branch_id is None:
                s.run.branch_id = _detect_branch(survey, next_block)
                s.run.branch_description = _branch_description(survey, s.run.branch_id)
            s.current_block = next_block
            if next_block.done:
                s.run.completed = True
                _save_run(out_dir, s.idx, s.run)
                done_now = sum(1 for s2 in states if s2.run.completed)
                pct_now = done_now * 100 // total_sessions if total_sessions else 0
                print(f"{log_prefix}  ✓ {s.persona.name}: completed "
                      f"({done_now}/{total_sessions}, {pct_now}%)", flush=True)

        if on_progress:
            on_progress(sum(1 for s in states if s.run.completed))

        # NOTE: we intentionally do NOT save in-progress sessions mid-batch.
        # Doing so creates duplicate `_failed` files that get superseded by
        # `_completed` files later in the run. Crash-recovery for long-running
        # batched sessions is a future feature (see project memory if added).

    completed = sum(1 for s in states if s.run.completed)
    failed = sum(1 for s in states if s.run.error)
    print(f"\n{log_prefix}Batched run done. {completed} completed, {failed} failed.", flush=True)
    return [s.run for s in states]


def _detect_branch(survey: SurveyDefinition, block: SessionBlock) -> str | None:
    # First try: the arm contains the question's block directly (simple case).
    for q in block.questions:
        branch_id = survey.branch_for_qid(q.qid)
        if branch_id:
            return branch_id
    # Fallback: the randomizer arms set embedded data (the common Qualtrics
    # pattern where arms are EmbeddedData setters and downstream Branch elements
    # do the actual routing). Match the session's embedded_data against each
    # arm's declared embedded_data signature.
    session_ed = block.embedded_data or {}
    for arm in survey.branches:
        if not arm.embedded_data:
            continue
        if all(str(session_ed.get(k)) == str(v) for k, v in arm.embedded_data.items()):
            return arm.branch_id
    return None


def _branch_description(survey: SurveyDefinition, branch_id: str | None) -> str | None:
    if not branch_id:
        return None
    for b in survey.branches:
        if b.branch_id == branch_id:
            return b.description
    return branch_id


def _gemini_answers_to_qualtrics(
    questions: list[Question],
    answers: dict[str, Any],
) -> dict[str, Any]:
    # Sessions API answer shape (verified by probing the live API; the legacy
    # POST /responses bulk endpoint uses a different format with recode ints
    # and QIDN_choiceN keys — do not reach for that here).
    #   MC:     {qid: {choiceId: {"selected": true}, ...}}
    #   TE:     {qid: "free text"}
    #   Matrix: {qid: {subId: {choiceId: {"selected": true}}}}   (per-row single-select)
    out: dict[str, Any] = {}
    questions_by_qid = {q.qid: q for q in questions}

    for qid, value in answers.items():
        q = questions_by_qid.get(qid)
        if not q:
            continue

        if q.is_multiple_choice:
            if q.allows_multiple_answers and isinstance(value, list):
                out[qid] = {str(cid): {"selected": True} for cid in value}
            else:
                out[qid] = {str(value): {"selected": True}}

        elif q.is_text_entry:
            out[qid] = _extract_number(value) if _looks_numeric(q) else str(value)

        elif q.is_matrix and isinstance(value, dict):
            out[qid] = {
                str(sub_id): (
                    {str(cid): {"selected": True} for cid in chosen}
                    if isinstance(chosen, list)
                    else {str(chosen): {"selected": True}}
                )
                for sub_id, chosen in value.items()
            }

        else:
            out[qid] = value

    return out


def summarize_run(run: SessionRun, survey: SurveyDefinition) -> str:
    status = "completed" if run.completed else f"FAILED ({run.error})"
    lines = [
        f"=== {run.persona.name} ===",
        f"branch: {run.branch_description or '<none / no randomizer>'}",
        f"status: {status}",
        "",
    ]
    for qid, value in run.answers.items():
        q = survey.question(qid)
        if not q:
            continue
        lines.append(f"[{qid}] {q.prompt_text}")
        if q.is_multiple_choice:
            if isinstance(value, list):
                texts = [_choice_text(q, cid) for cid in value]
                lines.append(f"  → {', '.join(texts)}")
            else:
                lines.append(f"  → {_choice_text(q, value)}")
        elif q.is_matrix and isinstance(value, dict):
            for sub_id, choice_id in value.items():
                sub_text = next((s.text for s in q.sub_questions if s.choice_id == sub_id), sub_id)
                lines.append(f"  {sub_text} → {_choice_text(q, choice_id)}")
        else:
            lines.append(f"  → {value}")
        lines.append("")
    return "\n".join(lines)


def _choice_text(q: Question, choice_id: str) -> str:
    c = next((c for c in q.choices if c.choice_id == choice_id), None)
    return c.text if c else f"<unknown:{choice_id}>"
