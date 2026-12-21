"""Changing the free study time in the user's own words.

POST /constraints/suggest only proposes. The answer has the complete new
constraints, ready for PUT /constraints once the user agrees.
"""

from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app import db
from app.ai_client import AIClientDep, AIServiceBadOutput, ai_errors
from app.ai_contract import ChangeRequest, Constraints, SuggestedChange
from app.auth import CurrentUser
from app.planning import ConstraintsBody, TodayDep, saved_constraints

router = APIRouter(tags=["plan"])


class ChangeText(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=500)


class ChangeProposal(BaseModel):
    changes: list[SuggestedChange]  # only those that change something
    not_covered: bool  # the text asks for something this cannot do
    proposed: ConstraintsBody  # everything after the changes; the note is kept


def apply_changes(
    now: ConstraintsBody, changes: list[SuggestedChange]
) -> tuple[ConstraintsBody, list[SuggestedChange]]:
    """The constraints after the changes, in order, and the changes that had an
    effect. The result is checked by the same model as the form's."""
    hours = now.weekly_hours.model_dump()
    blocked: set[date] = set(now.blocked_dates)
    effective = []
    for change in changes:
        if change.kind == "weekly_hours":
            if hours[change.weekday] == change.hours:
                continue
            hours[change.weekday] = change.hours
        elif change.kind == "block":
            if blocked.issuperset(change.dates):
                continue
            blocked.update(change.dates)
        else:
            if blocked.isdisjoint(change.dates):
                continue
            blocked.difference_update(change.dates)
        effective.append(change)
    proposed = ConstraintsBody(
        weekly_hours=hours, blocked_dates=sorted(blocked), note=now.note
    )
    return proposed, effective


@router.post("/constraints/suggest", response_model=ChangeProposal)
def suggest_change(
    body: ChangeText,
    session: db.SessionDep,
    user: CurrentUser,
    ai: AIClientDep,
    today: TodayDep,
) -> ChangeProposal:
    """What the text asks to change. Saves nothing."""
    now = saved_constraints(session, user)
    request = ChangeRequest(
        text=body.text,
        today=today,
        constraints=Constraints(
            weekly_hours=now.weekly_hours, blocked_dates=now.blocked_dates
        ),
    )
    with ai_errors():
        answer = ai.suggest_change(request)
        try:
            proposed, changes = apply_changes(now, answer.changes)
        except ValidationError as exc:  # hours the form would not allow
            raise AIServiceBadOutput("the change breaks the limits") from exc
    return ChangeProposal(
        changes=changes, not_covered=answer.not_covered, proposed=proposed
    )
