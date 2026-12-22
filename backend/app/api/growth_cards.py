"""GrowthCard 接口：基于已完成行动沉淀能力卡片。"""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, current_user, get_db, require_origin
from app.core.config import API_V1_PREFIX
from app.core.responses import success_response
from app.schemas.growth_card import GrowthCardCreate, GrowthCardUpdate
from app.services.growth_card import (
    create_growth_card,
    delete_growth_card,
    list_growth_cards,
    update_growth_card,
)

router = APIRouter(prefix=f"{API_V1_PREFIX}/growth-cards", tags=["growth-cards"])


@router.post("", dependencies=[Depends(require_origin)])
def create_growth_card_endpoint(
    payload: GrowthCardCreate,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    data, created = create_growth_card(db, auth.session_id, auth.user.id, payload)
    return success_response(data, request, status_code=201 if created else 200)


@router.get("")
def list_growth_cards_endpoint(
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    items = list_growth_cards(db, auth.user.id)
    return success_response({"items": items}, request)


@router.patch("/{card_id}", dependencies=[Depends(require_origin)])
def update_growth_card_endpoint(
    card_id: str,
    payload: GrowthCardUpdate,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    data = update_growth_card(db, auth.session_id, auth.user.id, card_id, payload)
    return success_response(data, request)


@router.delete("/{card_id}", dependencies=[Depends(require_origin)])
def delete_growth_card_endpoint(
    card_id: str,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthContext = Depends(current_user),
):
    delete_growth_card(db, auth.session_id, auth.user.id, card_id)
    return success_response({"id": card_id}, request)
