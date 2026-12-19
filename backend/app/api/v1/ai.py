from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.api.deps import get_current_session_and_user
from app.core.csrf import CSRF_PURPOSE_AUTHENTICATED, validate_origin_and_csrf
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.identity import SessionRecord, User
from app.schemas.ai import (
    AIConversationCreate,
    AIConversationDetail,
    AIConversationListResponse,
    AIConversationOut,
    AISendMessageRequest,
    AISendMessageResponse,
    AIMessageOut,
)
from app.services import ai_runtime_service

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])


def _current_actor(current: tuple[SessionRecord, User]) -> User:
    return current[1]


def _csrf_for_authenticated_mutation(request: Request, current: tuple[SessionRecord, User]) -> None:
    session, _user = current
    validate_origin_and_csrf(
        request,
        expected_purpose=CSRF_PURPOSE_AUTHENTICATED,
        current_session_id=session.id,
    )


@router.post("/conversations", response_model=AIConversationOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: AIConversationCreate,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _actor: User = Depends(require_permission(Permission.AI_CHAT_INTERNAL_ACCESS)),
):
    _csrf_for_authenticated_mutation(request, current)
    return ai_runtime_service.create_conversation(db, actor=_current_actor(current), agent_key=payload.agent_key, title=payload.title)


@router.get("/conversations", response_model=AIConversationListResponse)
def list_conversations(
    db: Session = Depends(get_db),
    _current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    actor: User = Depends(require_permission(Permission.AI_CHAT_INTERNAL_ACCESS)),
    limit: int = 50,
):
    items = ai_runtime_service.list_conversations(db, actor=actor, limit=limit)
    return AIConversationListResponse(status="ok", items=items)


@router.get("/conversations/{conversation_id}", response_model=AIConversationDetail)
def get_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    _current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    actor: User = Depends(require_permission(Permission.AI_CHAT_INTERNAL_ACCESS)),
):
    conv, messages = ai_runtime_service.get_conversation_detail(db, actor=actor, conversation_id=conversation_id)
    return AIConversationDetail(conversation=conv, messages=messages)


@router.post("/conversations/{conversation_id}/messages", response_model=AISendMessageResponse)
def send_message(
    conversation_id: UUID,
    payload: AISendMessageRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _actor: User = Depends(require_permission(Permission.AI_CHAT_INTERNAL_ACCESS)),
):
    _csrf_for_authenticated_mutation(request, current)
    try:
        result = ai_runtime_service.send_message(
            db,
            actor=_current_actor(current),
            conversation_id=conversation_id,
            content=payload.content,
        )
    except HTTPException:
        raise
    except Exception:
        # Never leak internals/provider secrets.
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="AI request failed.")

    return AISendMessageResponse(
        status="ok",
        conversation=result["conversation"],
        user_message=result["user_message"],
        assistant_message=result["assistant_message"],
        usage=result["usage"],
        budget=result["budget"],
    )
