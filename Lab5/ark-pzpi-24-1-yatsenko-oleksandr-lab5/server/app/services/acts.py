"""Draft violation act: facts from the database, text, automatic check, human decision."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import conflict, not_found
from ..models import (
    ActDraft,
    ActStatus,
    Carrier,
    Claim,
    ClaimStatus,
    User,
    Violation,
    ViolationKind,
    ViolationStatus,
    utcnow,
)
from . import llm
from .audit import audit

KIND_NAMES = {
    "shock": "удар",
    "temperature": "вихід температури за межі",
    "opening": "відкривання за чинної пломби",
    "seal": "розбіжність пломби під час передачі",
}
SEVERITY_NAMES = {"minor": "незначне", "major": "значне", "critical": "критичне"}
UNITS = {ViolationKind.shock: "g", ViolationKind.temperature: "°C"}

NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
VIOLATION_MARK = re.compile(r"\[V(\d+)\]")
MAX_LISTED_NUMBERS = 5
MAX_REASON_LENGTH = 255


@dataclass(frozen=True)
class ActText:
    body: str
    source: str
    model: str | None = None
    fallback_reason: str | None = None


def draft(db: Session, user: User, claim_id: int) -> ActDraft:
    claim = db.get(Claim, claim_id)
    if not claim:
        raise not_found("Претензія")
    if claim.status is not ClaimStatus.under_review:
        raise conflict("bad_status", "Акт складають під час розгляду претензії")
    facts = build_facts(db, claim)
    if not facts["порушення"]:
        raise conflict("no_evidence", "До претензії не додано підтверджених порушень")

    # Do not keep the transaction open while the model is writing.
    db.commit()
    text = write_act(facts)
    act = ActDraft(
        claim_id=claim_id,
        facts=facts,
        body=text.body,
        source=text.source,
        model=text.model,
        fallback_reason=text.fallback_reason,
        created_by_id=user.id,
    )
    db.add(act)
    db.flush()
    audit(db, user, "act.draft", "act", act.id, claim_id=claim_id, source=act.source)
    return act


def review(db: Session, user: User, act_id: int, approve: bool, body: str | None) -> ActDraft:
    act = db.get(ActDraft, act_id, with_for_update=True)
    if not act:
        raise not_found("Акт")
    if act.status is not ActStatus.draft:
        raise conflict("bad_status", "Акт уже розглянуто")
    is_edited = body is not None and body != act.body
    if is_edited:
        act.body = body
    act.status = ActStatus.approved if approve else ActStatus.rejected
    act.reviewed_by_id = user.id
    act.reviewed_at = utcnow()
    action = "act.approve" if approve else "act.reject"
    audit(db, user, action, "act", act_id, edited=is_edited)
    return act


def build_facts(db: Session, claim: Claim) -> dict:
    """Collect confirmed violations only.

    Names, phone numbers and the claim text are never sent to the model.
    """
    carrier_names = {carrier.id: carrier.name for carrier in db.scalars(select(Carrier))}
    confirmed = [v for v in claim.violations if v.status is ViolationStatus.confirmed]
    return {
        "претензія": claim.id,
        "відправлення": claim.shipment.tracking_code,
        "вручено": _format_time(claim.shipment.delivered_at),
        "порушення": [_violation_facts(violation, carrier_names) for violation in confirmed],
    }


def write_act(facts: dict) -> ActText:
    """Use the model if possible; otherwise fill in the template and remember the reason."""
    if not llm.is_enabled():
        return _template_text(facts, "LLM не налаштовано")
    try:
        body = llm.generate_act(facts)
    except llm.LlmError as error:
        return _template_text(facts, str(error))
    problem = find_problem(body, facts)
    if problem:
        return _template_text(facts, problem)
    return ActText(body=body, source="llm", model=get_settings().llm_model)


def find_problem(text: str, facts: dict) -> str | None:
    """Return the reason why the text contradicts the facts, or None if it does not."""
    expected_ids = {violation["id"] for violation in facts["порушення"]}
    cited_ids = {int(number) for number in VIOLATION_MARK.findall(text)}
    if cited_ids != expected_ids:
        return "перелік порушень в акті не збігається з підтвердженим"

    list_numbers = {str(number) for number in range(1, len(expected_ids) + 1)}
    known_numbers = _numbers_in(json.dumps(facts, ensure_ascii=False)) | list_numbers
    unknown_numbers = sorted(_numbers_in(text) - known_numbers)
    if unknown_numbers:
        listed = ", ".join(unknown_numbers[:MAX_LISTED_NUMBERS])
        return f"в акті є числа, яких немає у фактах: {listed}"
    return None


def fill_template(facts: dict) -> str:
    header = f"АКТ ПРО ПОРУШЕННЯ УМОВ ПЕРЕВЕЗЕННЯ (чернетка до претензії № {facts['претензія']})"
    intro = (
        f"Відправлення {facts['відправлення']} вручено {facts['вручено']}. "
        "За даними датчика посилки та журналу передач підтверджено такі порушення:"
    )
    footer = "Чернетка потребує перевірки та затвердження відповідальною особою."
    violations = [_violation_line(violation) for violation in facts["порушення"]]
    return "\n".join([header, "", intro, "", *violations, "", footer])


def _template_text(facts: dict, reason: str) -> ActText:
    return ActText(
        body=fill_template(facts), source="template", fallback_reason=reason[:MAX_REASON_LENGTH]
    )


def _violation_facts(violation: Violation, carrier_names: dict[int, str]) -> dict:
    facts = {
        "id": violation.id,
        "вид": KIND_NAMES[violation.kind.value],
        "тяжкість": SEVERITY_NAMES[violation.severity.value],
        "початок": _format_time(violation.started_at),
        "кінець": _format_time(violation.ended_at),
        "відповідальний": carrier_names.get(violation.responsible_carrier_id, "відправник"),
        "кількість_подій": violation.event_count,
    }
    unit = UNITS.get(violation.kind)
    if unit:
        facts["пікове_значення"] = f"{violation.peak_value:.1f} {unit}"
        facts["межа"] = f"{violation.limit_value:.1f} {unit}"
    return facts


def _violation_line(violation: dict) -> str:
    parts = [
        f"[V{violation['id']}] {violation['вид']}, тяжкість: {violation['тяжкість']}",
        f"з {violation['початок']} до {violation['кінець']}",
    ]
    if "межа" in violation:
        parts.append(f"пікове значення {violation['пікове_значення']} за межі {violation['межа']}")
    parts.append(f"відповідальна сторона: {violation['відповідальний']}.")
    return "; ".join(parts)


def _numbers_in(text: str) -> set[str]:
    return {number.replace(",", ".") for number in NUMBER.findall(text)}


def _format_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
