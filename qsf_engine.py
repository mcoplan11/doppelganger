"""Run a Qualtrics survey locally from a .qsf export — no Qualtrics account needed.

Three parts:
  - parse_qsf():   .qsf JSON → ParsedQsf (reuses qualtrics_client's question/
                   branch parsing, so Question/SurveyDefinition objects are
                   identical to the API path's).
  - validate_qsf(): strict whitelist over flow elements and logic expressions.
                   Anything we can't execute faithfully is REJECTED with a
                   human-readable reason — we never guess at survey logic.
  - LocalSessionEngine: duck-types the two QualtricsClient methods the
                   simulator uses (start_session / advance_session), walking
                   the QSF flow per respondent: randomizer assignment, branch
                   conditions, embedded data, display logic, basic piping.

Design notes:
  - One SessionBlock per survey block (the Sessions API paginates within
    blocks; answering block-at-a-time preserves the same reading order).
  - BlockRandomizer with EvenPresentation balances across the engine's
    lifetime (per model run), matching Qualtrics's evenly-present behavior
    closely enough for pretest sample sizes.
  - Sliders become numeric text-entry items (same transformation and prompt
    wording as convert_to_ai.convert_sliders_to_te) so the LLM answers on the
    original scale. Matrix questions run natively — there is no Sessions API
    here to reject them.
"""
from __future__ import annotations

import json
import random
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any, Iterator

from qualtrics_client import (
    Question,
    SessionBlock,
    SurveyDefinition,
    _parse_survey_definition,
)


class QsfError(ValueError):
    """Raised when a QSF can't be parsed or uses unsupported features."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("; ".join(problems))


# Question (type, selector-prefix) pairs that are dropped at parse time:
# machinery for human respondents that an AI panel never needs. (FileUpload,
# Signature, and Draw collect physical artifacts — a human-respondent export
# would just have a file reference there, so dropping them IS the faithful
# simulation of the rest of the survey.)
_DROP_QUESTION_TYPES = {"Timing", "Captcha", "Meta", "FileUpload", "Signature", "Draw"}

# Question types the engine + prompt builder can execute faithfully. Anything
# not here and not dropped fails validation with a type-specific reason.
_EXECUTABLE_QUESTION_TYPES = {"MC", "TE", "Matrix", "Slider", "DB"}

# Human-readable names for the types we reject, so the error says what the
# user actually built rather than a QSF code.
_QUESTION_TYPE_LABELS = {
    "RO": "Rank Order",
    "CS": "Constant Sum",
    "SBS": "Side by Side",
    "DD": "Drill Down",
    "PGR": "Pick, Group & Rank",
    "HeatMap": "Heat Map",
    "HotSpot": "Hot Spot",
    "SS": "Graphic Slider",
    "DynamicMatrix": "Dynamic Matrix",
    "TreeSelect": "Tree Select",
}

# Matrix variants we can execute: standard Likert rows with single- or
# multi-answer selection (DL = per-row dropdown, same single-answer shape).
_EXECUTABLE_MATRIX_SELECTORS = {"Likert"}
_EXECUTABLE_MATRIX_SUBSELECTORS = {"SingleAnswer", "MultipleAnswer", "DL"}

# Carry-forward locators we can resolve against local session state.
_CARRY_LOCATOR_RE = re.compile(
    r"^q://([^/]+)/(Selected|Unselected|Displayed)Choices$"
)

_REJECT_FOOTER = (
    "Run this survey through the Qualtrics API connection instead, or email "
    "hello@doppelgangerlabs.com and we'll help."
)

# Flow element types we can execute faithfully.
_SUPPORTED_FLOW_TYPES = {
    "Block", "Standard", "BlockRandomizer", "Randomizer", "Branch",
    "EmbeddedData", "EndSurvey", "Group", "Root",
}

# Logic operators we evaluate. Anything else fails validation.
_SUPPORTED_OPERATORS = {
    "EqualTo", "NotEqualTo", "Selected", "NotSelected",
    "GreaterThan", "GreaterThanOrEqual", "LessThan", "LessThanOrEqual",
    "Displayed", "NotDisplayed",
}
_SUPPORTED_LOGIC_TYPES = {"EmbeddedField", "Question"}

_PIPE_RE = re.compile(r"\$\{([^}]*)\}")


@dataclass
class ParsedQsf:
    definition: SurveyDefinition
    flow: list[dict]                      # the FL Payload Flow list
    blocks: dict[str, dict]               # block_id -> block payload
    questions: dict[str, Question]        # qid -> parsed Question (post-transform)
    display_logic: dict[str, dict]        # qid -> raw DisplayLogic payload
    raw_question_payloads: dict[str, dict]


# ── Parsing ──────────────────────────────────────────────────────────────────

def parse_qsf(qsf: str | bytes | dict) -> ParsedQsf:
    """Parse a .qsf export. Raises QsfError on malformed input."""
    if isinstance(qsf, (str, bytes)):
        try:
            qsf = json.loads(qsf)
        except (ValueError, UnicodeDecodeError) as exc:
            raise QsfError([f"File is not valid QSF JSON: {exc}"]) from exc
    if not isinstance(qsf, dict) or "SurveyElements" not in qsf:
        raise QsfError(["File is not a Qualtrics .qsf export (no SurveyElements)."])

    entry = qsf.get("SurveyEntry") or {}
    name = entry.get("SurveyName", "Uploaded survey")
    # Image stimuli: QSFs sometimes embed <img> with brand-relative src paths
    # (/ControlPanel/Graphic.php?IM=...). The brand's vanity hostname serves
    # those publicly (anonymous respondents load them), so resolve against it.
    brand = (entry.get("SurveyBrandID") or "").strip()
    origin = f"https://{brand}.qualtrics.com" if brand else ""

    question_payloads: dict[str, dict] = {}
    blocks: dict[str, dict] = {}
    flow: list[dict] = []
    for el in qsf.get("SurveyElements") or []:
        kind = el.get("Element")
        payload = el.get("Payload")
        if kind == "SQ" and isinstance(payload, dict):
            qid = payload.get("QuestionID") or el.get("PrimaryAttribute")
            if qid:
                question_payloads[qid] = payload
        elif kind == "BL":
            # Block payload is a dict keyed by index in some exports, a list in others.
            entries = payload.values() if isinstance(payload, dict) else (payload or [])
            for b in entries:
                if isinstance(b, dict) and b.get("ID"):
                    blocks[b["ID"]] = b
        elif kind == "FL" and isinstance(payload, dict):
            flow = payload.get("Flow") or []

    if not flow:
        raise QsfError(["The .qsf has no survey flow — nothing to run."])
    if not question_payloads:
        raise QsfError(["The .qsf contains no questions."])

    # Build a survey-definitions-shaped payload so qualtrics_client's parser
    # produces the exact same Question/SurveyDefinition objects as API mode.
    def_payload = {
        "SurveyName": name,
        "Questions": question_payloads,
        "Blocks": blocks,
        "SurveyFlow": {"Flow": flow},
    }
    definition = _parse_survey_definition("qsf_local", def_payload, origin=origin)

    questions: dict[str, Question] = {}
    display_logic: dict[str, dict] = {}
    for q in definition.questions:
        payload = question_payloads.get(q.qid) or {}
        if payload.get("QuestionType") in _DROP_QUESTION_TYPES:
            continue
        dl = payload.get("DisplayLogic")
        if isinstance(dl, dict):
            display_logic[q.qid] = dl
        questions[q.qid] = q

    parsed = ParsedQsf(
        definition=definition,
        flow=flow,
        blocks=blocks,
        questions=questions,
        display_logic=display_logic,
        raw_question_payloads=question_payloads,
    )
    _transform_sliders(parsed)
    _transform_forms(parsed)
    return parsed


def _slider_items(q: Question, payload: dict) -> list[Question]:
    """Mirror convert_to_ai.convert_sliders_to_te locally: one numeric
    text-entry item per slider statement, same scale, same prompt wording."""
    cfg = payload.get("Configuration") or {}

    def _num(val: Any, default: float) -> float:
        try:
            return float(val)
        except (TypeError, ValueError):
            return float(default)

    if payload.get("Selector") == "STAR" and cfg.get("CSSliderMax") in (None, ""):
        lo, hi, decimals = 1.0, _num(cfg.get("NumStars"), 5), 0
    else:
        lo = _num(cfg.get("CSSliderMin"), 0)
        hi = _num(cfg.get("CSSliderMax"), 100)
        decimals = int(_num(cfg.get("NumDecimals"), 0))

    def _fmt(v: float) -> str:
        return str(int(v)) if float(v).is_integer() else str(v)

    note = (f"Please enter the number between {_fmt(lo)} and {_fmt(hi)} "
            f"that best represents your answer.")
    if decimals:
        note += f" Up to {decimals} decimal place(s) allowed."

    statements = q.choices or []
    items: list[Question] = []
    if len(statements) <= 1:
        text = statements[0].text if statements else ""
        prompt = q.prompt_text + (f"\n{text}" if text else "") + f"\n{note}"
        items.append(replace(
            q, question_type="TE", selector="SL", sub_selector="",
            prompt_text=prompt, choices=[], sub_questions=[],
        ))
    else:
        for st in statements:
            items.append(replace(
                q,
                qid=f"{q.qid}_{st.choice_id}",
                export_tag=f"{q.export_tag}_{st.choice_id}",
                question_type="TE", selector="SL", sub_selector="",
                prompt_text=f"{q.prompt_text}\n{st.text}\n{note}",
                choices=[], sub_questions=[],
            ))
    return items


def _transform_sliders(parsed: ParsedQsf) -> None:
    for qid in list(parsed.questions):
        q = parsed.questions[qid]
        if q.question_type != "Slider":
            continue
        payload = parsed.raw_question_payloads.get(qid) or {}
        items = _slider_items(q, payload)
        del parsed.questions[qid]
        dl = parsed.display_logic.pop(qid, None)
        for item in items:
            parsed.questions[item.qid] = item
            if dl is not None:
                parsed.display_logic[item.qid] = dl
        # Children inherit the parent's slot in block order via _expand_qid.


def _transform_forms(parsed: ParsedQsf) -> None:
    """TE/FORM = several labeled text fields in one question. Split into one
    text-entry item per field (mirrors the slider transform) so each field
    gets its own answer instead of one mushed free-text blob."""
    for qid in list(parsed.questions):
        q = parsed.questions[qid]
        if q.question_type != "TE" or q.selector != "FORM":
            continue
        fields = q.choices
        if not fields:
            continue  # degenerate FORM with no fields: leave as plain TE
        del parsed.questions[qid]
        dl = parsed.display_logic.pop(qid, None)
        for f in fields:
            item = replace(
                q,
                qid=f"{qid}_{f.choice_id}",
                export_tag=f"{q.export_tag}_{f.choice_id}",
                selector="SL",
                prompt_text=f"{q.prompt_text}\n{f.text}",
                choices=[], sub_questions=[],
            )
            parsed.questions[item.qid] = item
            if dl is not None:
                parsed.display_logic[item.qid] = dl


# ── Validation ───────────────────────────────────────────────────────────────

def validate_qsf(parsed: ParsedQsf) -> list[str]:
    """Return a list of human-readable problems. Empty list = runnable."""
    problems: list[str] = []
    seen: set[str] = set()

    def add(msg: str) -> None:
        if msg not in seen:
            seen.add(msg)
            problems.append(msg)

    def walk(node: dict) -> None:
        t = node.get("Type") or ""
        if t not in _SUPPORTED_FLOW_TYPES:
            add(f"Unsupported survey-flow element: {t or 'unknown'}. "
                "QSF mode supports blocks, randomizers, branches, and embedded data.")
        if t == "Branch":
            _validate_logic(node.get("BranchLogic"), "a branch condition", add)
        if t in ("Block", "Standard") and (node.get("ID") or "") not in parsed.blocks:
            add(f"Flow references block {node.get('ID') or '?'}, which doesn't exist in the file.")
        for child in node.get("Flow") or []:
            walk(child)

    for node in parsed.flow:
        walk(node)

    # Loop & merge lives on the block, not the flow.
    for bid, block in parsed.blocks.items():
        looping = (block.get("Options") or {}).get("Looping")
        if looping and looping not in ("None", "Off"):
            desc = block.get("Description") or bid
            add(f"Block “{desc}” uses Loop & Merge, which QSF mode doesn't support yet. "
                "Use the Qualtrics API connection for this survey.")

    for qid, dl in parsed.display_logic.items():
        _validate_logic(dl, f"display logic on {qid}", add)

    # Question types: reject anything we can't execute faithfully, naming the
    # question and the type so the user knows exactly what to change.
    for qid, payload in parsed.raw_question_payloads.items():
        qtype = payload.get("QuestionType") or ""
        if qtype in _DROP_QUESTION_TYPES:
            continue
        tag = payload.get("DataExportTag") or qid
        if qtype not in _EXECUTABLE_QUESTION_TYPES:
            label = _QUESTION_TYPE_LABELS.get(qtype, qtype or "an unrecognized type")
            add(f"Question “{tag}” is a {label} question, which QSF mode can't "
                f"simulate faithfully yet — we reject the survey rather than guess "
                f"at answers. {_REJECT_FOOTER}")
            continue
        if qtype == "Matrix":
            sel = payload.get("Selector") or ""
            sub = payload.get("SubSelector") or ""
            if (sel not in _EXECUTABLE_MATRIX_SELECTORS
                    or sub not in _EXECUTABLE_MATRIX_SUBSELECTORS):
                add(f"Question “{tag}” uses the {sel or '?'}/{sub or '?'} matrix "
                    f"variant; QSF mode supports standard Likert matrices "
                    f"(single or multiple answer) only. {_REJECT_FOOTER}")
        dyn = payload.get("DynamicChoicesData") or payload.get("DynamicChoices")
        if isinstance(dyn, dict):
            locator = dyn.get("Locator") or ""
            m = _CARRY_LOCATOR_RE.match(locator)
            if not m:
                add(f"Question “{tag}” carries forward choices via “{locator}”, "
                    f"a form we can't resolve locally. {_REJECT_FOOTER}")
            elif m.group(1) not in parsed.raw_question_payloads:
                add(f"Question “{tag}” carries forward choices from "
                    f"{m.group(1)}, which doesn't exist in this file. {_REJECT_FOOTER}")
            elif qtype not in ("MC", "Matrix"):
                add(f"Question “{tag}” uses carry-forward on a {qtype} question; "
                    f"QSF mode supports carry-forward into multiple-choice and "
                    f"matrix questions only. {_REJECT_FOOTER}")

    # Image stimuli: never drop images silently. If a question's HTML contains
    # an <img> that extract_image_urls couldn't resolve to an absolute URL,
    # surface it — for stimulus studies the image IS the manipulation.
    for qid, q in parsed.questions.items():
        payload = parsed.raw_question_payloads.get(qid.split("_")[0]) or {}
        html = payload.get("QuestionText") or ""
        if "<img" in html.lower() and not q.image_urls:
            tag = payload.get("DataExportTag") or qid
            add(f"Question “{tag}” embeds an image whose URL we can't resolve "
                "from the .qsf. Run this survey via the Qualtrics API connection, "
                "or edit the image to use a full https:// URL and re-export.")

    return problems


def _iter_expressions(logic: Any) -> Iterator[dict]:
    """Yield every leaf Expression inside a BooleanExpression payload."""
    if not isinstance(logic, dict):
        return
    if logic.get("Type") == "Expression":
        yield logic
        return
    for key, value in logic.items():
        if key in ("Type", "inPage"):
            continue
        yield from _iter_expressions(value)


def _validate_logic(logic: Any, where: str, add) -> None:
    if logic is None:
        return
    exprs = list(_iter_expressions(logic))
    if not exprs:
        add(f"Could not read {where} — the condition format is unsupported.")
        return
    for e in exprs:
        lt = e.get("LogicType") or ""
        op = e.get("Operator") or ""
        if lt not in _SUPPORTED_LOGIC_TYPES:
            add(f"Unsupported condition type “{lt}” in {where}. "
                "QSF mode evaluates embedded-data and question-choice conditions.")
            continue
        if op not in _SUPPORTED_OPERATORS:
            add(f"Unsupported condition operator “{op}” in {where}.")
        if lt == "Question":
            left = e.get("LeftOperand") or ""
            if not re.match(r"^q://[^/]+(/SelectableChoice/[^/]+|/ChoiceTextEntryValue.*)?$", left):
                add(f"Unsupported question reference “{left}” in {where}.")


# ── Flow walking / session engine ────────────────────────────────────────────

class _EndSurveyReached(Exception):
    pass


@dataclass
class _SessionState:
    session_id: str
    embedded_data: dict[str, str] = field(default_factory=dict)
    selected: dict[str, set[str]] = field(default_factory=dict)   # qid -> choice ids
    texts: dict[str, str] = field(default_factory=dict)           # qid -> text answer
    matrices: dict[str, dict[str, str]] = field(default_factory=dict)  # qid -> sub -> choice
    displayed: set[str] = field(default_factory=set)
    walker: Iterator[list[Question]] | None = None
    done: bool = False


class LocalSessionEngine:
    """Duck-types QualtricsClient.start_session / advance_session for
    simulator.run_many, executing the QSF flow in-process."""

    def __init__(self, parsed: ParsedQsf, seed: int | None = None):
        self._p = parsed
        self._rng = random.Random(seed)
        self._sessions: dict[str, _SessionState] = {}
        self._rand_counts: dict[str, Counter] = {}
        self._lock = threading.Lock()

    # -- public interface (mirrors QualtricsClient) --------------------------

    def start_session(self, survey: SurveyDefinition, embedded_data=None, **_: Any) -> SessionBlock:
        state = _SessionState(session_id=f"local_{uuid.uuid4().hex[:16]}")
        if embedded_data:
            state.embedded_data.update({k: str(v) for k, v in embedded_data.items()})
        state.walker = self._walk(self._p.flow, state)
        with self._lock:
            self._sessions[state.session_id] = state
        return self._next_block(state)

    def advance_session(
        self, survey: SurveyDefinition, session_id: str, responses: dict[str, Any]
    ) -> SessionBlock:
        with self._lock:
            state = self._sessions.get(session_id)
        if state is None:
            raise KeyError(f"unknown local session {session_id}")
        self._record(state, responses)
        return self._next_block(state)

    def close_session(self, survey_id: str, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    # -- internals ------------------------------------------------------------

    def _next_block(self, state: _SessionState) -> SessionBlock:
        questions: list[Question] = []
        try:
            while True:
                questions = next(state.walker)  # type: ignore[arg-type]
                if questions:
                    break
        except (StopIteration, _EndSurveyReached):
            state.done = True
            questions = []
        return SessionBlock(
            session_id=state.session_id,
            questions=questions,
            done=state.done,
            embedded_data=dict(state.embedded_data),
        )

    def _walk(self, nodes: list[dict], state: _SessionState) -> Iterator[list[Question]]:
        for node in nodes:
            t = node.get("Type") or ""
            if t == "EmbeddedData":
                for entry in node.get("EmbeddedData") or []:
                    name = entry.get("Field")
                    if not name:
                        continue
                    value = entry.get("Value")
                    # Fields declared without a value (e.g. PROLIFIC_PID from
                    # the URL) stay as-is if already set, else empty string.
                    if value is not None:
                        state.embedded_data[name] = str(value)
                    else:
                        state.embedded_data.setdefault(name, "")
            elif t in ("Block", "Standard"):
                block = self._p.blocks.get(node.get("ID") or "")
                if block is not None:
                    yield from self._emit_block_waves(block, state)
            elif t in ("BlockRandomizer", "Randomizer"):
                children = node.get("Flow") or []
                if children:
                    chosen = self._pick(node, children)
                    yield from self._walk(chosen, state)
            elif t == "Branch":
                if _eval_logic(node.get("BranchLogic"), state):
                    yield from self._walk(node.get("Flow") or [], state)
            elif t in ("Group", "Root"):
                yield from self._walk(node.get("Flow") or [], state)
            elif t == "EndSurvey":
                raise _EndSurveyReached()
            # Unsupported types were rejected at validation; ignore defensively.

    def _pick(self, node: dict, children: list[dict]) -> list[dict]:
        """Choose SubSet children. EvenPresentation balances assignment counts
        across the engine's lifetime; otherwise uniform random."""
        try:
            k = int(node.get("SubSet") or 0)
        except (TypeError, ValueError):
            k = 0
        if k <= 0 or k >= len(children):
            # SubSet 0 / missing = present all, randomized order.
            order = list(children)
            with self._lock:
                self._rng.shuffle(order)
            return order
        key = node.get("FlowID") or id(node)
        with self._lock:
            counts = self._rand_counts.setdefault(str(key), Counter())
            indexed = list(enumerate(children))
            self._rng.shuffle(indexed)  # tie-break randomly
            if node.get("EvenPresentation"):
                indexed.sort(key=lambda pair: counts[pair[0]])
                chosen = indexed[:k]
            else:
                chosen = indexed[:k]
            for idx, _child in chosen:
                counts[idx] += 1
        return [child for _idx, child in chosen]

    def _emit_block_waves(self, block: dict, state: _SessionState) -> Iterator[list[Question]]:
        """Emit a block's questions, honoring in-page display logic.

        Wave 1 is every question whose display logic passes now. A question
        with in-page logic that fails stays pending and is re-evaluated after
        each wave's answers are recorded (the generator resumes only after
        advance_session calls _record), so a same-page selection reveals its
        follow-up question exactly like the live Qualtrics page does.
        """
        first: list[Question] = []
        pending: list[Question] = []
        for q in self._block_questions(block):
            dl = self._p.display_logic.get(q.qid)
            if dl is None or _eval_logic(dl, state):
                item = self._finalize(q, state)
                if item is not None:
                    first.append(item)
            elif dl.get("inPage"):
                pending.append(q)
        yield first
        while pending:
            ready = [q for q in pending
                     if _eval_logic(self._p.display_logic[q.qid], state)]
            if not ready:
                break
            pending = [q for q in pending if q not in ready]
            wave = []
            for q in ready:
                item = self._finalize(q, state)
                if item is not None:
                    wave.append(item)
            if not wave:
                break  # all newly-ready questions skipped (empty carry-forward)
            yield wave

    def _block_questions(self, block: dict) -> list[Question]:
        out: list[Question] = []
        for element in block.get("BlockElements") or []:
            if element.get("Type") != "Question":
                continue  # page breaks etc.
            out.extend(self._expand_qid(element.get("QuestionID") or ""))
        return out

    def _finalize(self, q: Question, state: _SessionState) -> Question | None:
        """Carry-forward + piping + displayed-tracking for a question whose
        display logic has passed. Returns None when the question shouldn't
        appear at all (nothing carried forward)."""
        payload = self._p.raw_question_payloads.get(q.qid.split("_")[0]) or {}
        dyn = payload.get("DynamicChoicesData") or payload.get("DynamicChoices")
        if isinstance(dyn, dict):
            carried = self._carry_forward(q, dyn.get("Locator") or "", state)
            if carried is None:
                return None
            q = carried
        state.displayed.add(q.qid)
        return replace(q, prompt_text=_resolve_pipes(q.prompt_text, state, self._p))

    def _carry_forward(self, q: Question, locator: str, state: _SessionState) -> Question | None:
        """Materialize carried-forward options from this session's answers.
        MC destinations carry into choices; Matrix destinations carry into the
        row statements (the scale stays the destination's own). Returns None
        when nothing carries — Qualtrics renders an empty shell, we skip."""
        m = _CARRY_LOCATOR_RE.match(locator)
        if not m:
            return None  # validation rejects these; defensive skip
        src_qid, mode = m.group(1), m.group(2)
        src = self._p.questions.get(src_qid)
        if src is None or src_qid not in state.displayed:
            return None
        selected = state.selected.get(src_qid, set())
        if mode == "Selected":
            carried = [c for c in src.choices if c.choice_id in selected]
        elif mode == "Unselected":
            carried = [c for c in src.choices if c.choice_id not in selected]
        else:  # Displayed
            carried = list(src.choices)
        if not carried:
            return None
        if q.is_matrix:
            return replace(q, sub_questions=carried)
        return replace(q, choices=carried)

    def _expand_qid(self, qid: str) -> list[Question]:
        """A block references the original QID; sliders may have been split
        into per-statement items keyed qid_choice."""
        if qid in self._p.questions:
            return [self._p.questions[qid]]
        prefix = f"{qid}_"
        return [q for k, q in self._p.questions.items() if k.startswith(prefix)]

    def _record(self, state: _SessionState, responses: dict[str, Any]) -> None:
        """Parse the Qualtrics submission shape back into answer state.
        Shapes (see simulator._gemini_answers_to_qualtrics):
          MC:     {qid: {choiceId: {"selected": true}, ...}}
          TE:     {qid: "free text"}
          Matrix: {qid: {subId: {choiceId: {"selected": true}}}}
        """
        for qid, value in (responses or {}).items():
            if isinstance(value, dict):
                if any(isinstance(v, dict) and "selected" in v for v in value.values()):
                    state.selected[qid] = {
                        str(cid) for cid, v in value.items()
                        if isinstance(v, dict) and v.get("selected")
                    }
                else:  # matrix: sub -> {choice: {selected}} (1+ per row)
                    rows: dict[str, str] = {}
                    for sub, inner in value.items():
                        if isinstance(inner, dict):
                            sel = sorted(
                                str(cid) for cid, flag in inner.items()
                                if isinstance(flag, dict) and flag.get("selected")
                            )
                            if sel:
                                rows[str(sub)] = ",".join(sel)
                    state.matrices[qid] = rows
            else:
                state.texts[qid] = str(value)


# ── Logic evaluation ─────────────────────────────────────────────────────────

_Q_CHOICE_RE = re.compile(r"^q://([^/]+)/SelectableChoice/(.+)$")
_Q_TEXT_RE = re.compile(r"^q://([^/]+)/ChoiceTextEntryValue")
_Q_BARE_RE = re.compile(r"^q://([^/]+)$")


def _eval_logic(logic: Any, state: _SessionState) -> bool:
    """Evaluate a BooleanExpression payload against session state.
    Expressions within an If-set combine left-to-right via each expression's
    Conjuction (And/Or), matching Qualtrics's sequential evaluation."""
    if not isinstance(logic, dict):
        return True
    if logic.get("Type") == "Expression":
        return _eval_expression(logic, state)

    result: bool | None = None
    for key in sorted(k for k in logic.keys() if k.isdigit()):
        clause = logic[key]
        if not isinstance(clause, dict):
            continue
        value = _eval_logic(clause, state)
        conj = (clause.get("Conjuction") or clause.get("Conjunction") or "And")
        if result is None:
            result = value
        elif conj == "Or":
            result = result or value
        else:
            result = result and value
    return True if result is None else result


def _eval_expression(e: dict, state: _SessionState) -> bool:
    lt = e.get("LogicType")
    op = e.get("Operator") or ""
    left_ref = e.get("LeftOperand") or ""
    right = e.get("RightOperand")

    if lt == "EmbeddedField":
        left = state.embedded_data.get(left_ref, "")
        return _compare(op, left, right)

    if lt == "Question":
        m = _Q_CHOICE_RE.match(left_ref)
        if m:
            qid, cid = m.group(1), m.group(2)
            chosen = state.selected.get(qid, set())
            if op == "Selected":
                return cid in chosen
            if op == "NotSelected":
                return cid not in chosen
            return _compare(op, "1" if cid in chosen else "0", right)
        m = _Q_TEXT_RE.match(left_ref)
        if m:
            return _compare(op, state.texts.get(m.group(1), ""), right)
        m = _Q_BARE_RE.match(left_ref)
        if m:
            if op == "Displayed":
                return m.group(1) in state.displayed
            if op == "NotDisplayed":
                return m.group(1) not in state.displayed
    return False


def _compare(op: str, left: Any, right: Any) -> bool:
    ls, rs = str(left or "").strip(), str(right or "").strip()
    if op == "EqualTo":
        return ls == rs
    if op == "NotEqualTo":
        return ls != rs
    try:
        ln, rn = float(ls), float(rs)
    except (TypeError, ValueError):
        return False
    if op == "GreaterThan":
        return ln > rn
    if op == "GreaterThanOrEqual":
        return ln >= rn
    if op == "LessThan":
        return ln < rn
    if op == "LessThanOrEqual":
        return ln <= rn
    return False


# ── Piping ───────────────────────────────────────────────────────────────────

def _resolve_pipes(text: str, state: _SessionState, parsed: ParsedQsf) -> str:
    """Resolve ${e://Field/X} and ${q://QID/...} pipes against session state;
    unknown pipes are stripped so the LLM never sees raw ${...} syntax."""
    if "${" not in (text or ""):
        return text

    def sub(m: re.Match) -> str:
        ref = m.group(1)
        if ref.startswith("e://Field/"):
            return state.embedded_data.get(ref[len("e://Field/"):], "")
        qm = re.match(r"^q://([^/]+)/ChoiceGroup/SelectedChoices", ref)
        if qm:
            qid = qm.group(1)
            q = parsed.questions.get(qid)
            chosen = state.selected.get(qid, set())
            if q:
                texts = [c.text for c in q.choices if c.choice_id in chosen]
                return ", ".join(texts)
            return ""
        qm = re.match(r"^q://([^/]+)/ChoiceTextEntryValue", ref)
        if qm:
            return state.texts.get(qm.group(1), "")
        return ""

    return _PIPE_RE.sub(sub, text)
