from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

AgentKey = Literal["ran", "char", "racha"]
MessageRole = Literal["user", "assistant", "system"]


class AIConversationCreate(BaseModel):
    agent_key: AgentKey
    title: str | None = Field(default=None, max_length=200)


class AIConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    agent_key: str
    title: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class AIMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    correlation_id: UUID
    created_at: datetime


class AIConversationDetail(BaseModel):
    conversation: AIConversationOut
    messages: list[AIMessageOut]


class AIConversationListResponse(BaseModel):
    status: str = "ok"
    items: list[AIConversationOut]


class AISendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=8000)


class AISendMessageResponse(BaseModel):
    status: str = "ok"
    conversation: AIConversationOut
    user_message: AIMessageOut
    assistant_message: AIMessageOut
    usage: dict[str, object]
    budget: dict[str, object]
