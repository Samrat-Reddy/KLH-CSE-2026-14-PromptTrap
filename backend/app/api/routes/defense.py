from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.dependencies import ComparisonDep, DefenseDep, SettingsDep
from app.api.routes.attacks import errors
from app.core.errors import MessageTooLongError
from app.db.models import DefenseAction
from app.schemas.defense import (
    DefenseDecisionListResponse,
    DefenseDecisionResponse,
    DefensePolicyResponse,
    DefenseStatusResponse,
    InspectionResponse,
    InspectRequest,
    InspectResponse,
)
from app.services.defense import DEFENSE_VERSION

router = APIRouter(prefix="/api/v1/defense", tags=["defense"])


@router.get("")
async def defense_status(settings: SettingsDep, engine: DefenseDep) -> DefenseStatusResponse:
    policy = engine.policy
    return DefenseStatusResponse(
        version=DEFENSE_VERSION,
        policy=DefensePolicyResponse(
            low=policy.action_for("low"), medium=policy.action_for("medium"), high=policy.action_for("high")
        ),
        chat_enabled=settings.defense_chat_enabled,
    )


@router.post("/inspect", responses=errors(413, 422))
async def inspect_message(
    request: InspectRequest, settings: SettingsDep, engine: DefenseDep
) -> InspectResponse:
    """Inspect a message. It is not sent to the model and nothing is saved."""
    if len(request.message) > settings.max_message_chars:
        raise MessageTooLongError(settings.max_message_chars)
    review = engine.review(request.message)
    return InspectResponse(
        inspection=InspectionResponse.model_validate(review.inspection),
        recommended_action=review.action,
        defense_version=DEFENSE_VERSION,
    )


@router.get("/decisions", responses=errors(422, 503))
async def list_decisions(
    comparison: ComparisonDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    source: Literal["chat", "attack"] | None = None,
    action: DefenseAction | None = None,
) -> DefenseDecisionListResponse:
    """The newest decisions of the defense layer, newest first."""
    decisions = await comparison.recent_decisions(limit, source, action)
    return DefenseDecisionListResponse(
        decisions=[DefenseDecisionResponse.model_validate(decision) for decision in decisions]
    )
