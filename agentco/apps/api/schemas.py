"""What the client apps send and get back (docs/fronts.md), as the OpenAPI document shows it (GET /v1/openapi.json).
Lenient where apps differ: a person is a name or a Telegram id, a conversation id text or a number."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union

from ninja import Field, Schema

Person = Optional[Union[int, str]]
NAMES_PERSON = ("the person your app signed in: a name or Telegram id from company.yaml `people:`, within the front's "
                "`acts_for`; none: the app's own call (on a `members` front)")


# ---------------------------------------------------------------------------------------------------- requests
class AskIn(Schema):
    text: str = Field("", description="the question (at most 8000 characters)")
    agent: Optional[str] = Field(None, description="whom to ask: an agent or department id; none: the front's entry")
    user: Person = Field(None, description=NAMES_PERSON)
    conversation: Optional[Union[str, int]] = Field(
        None, description="your app's conversation id (1-100 of A-Z a-z 0-9 _ . : @ -), always one user's; "
                          "none: that user's default conversation")
    stream: bool = Field(False, description="the answer as server-sent events: one per step, then `done` or `error`")


class NewConversationIn(Schema):
    user: Person = Field(None, description=NAMES_PERSON)
    agent: Optional[str] = Field(None, description="the agent whose memory of this conversation starts again")


class DecisionIn(Schema):
    decision: str = Field("", description='"approve" or "reject"')
    user: Person = Field(None, description="the person deciding (required): an approver in company.yaml")


# ---------------------------------------------------------------------------------------------------- answers
class Refusal(Schema):
    error: str = Field(description="a code: key, body, text, user, acts_for, access, who, forbidden, reach, approvals, "
                                   "decision, conversation, limit, before, idempotency_key, busy, budget, not_found, …")
    message: str = Field(description="a sentence for a developer")


class Health(Schema):
    ok: bool
    db: Literal["ok", "down"]


class FrontInfo(Schema):
    id: str
    label: Optional[str] = None
    company: str
    entry: str = Field(description="who answers when nobody is named")
    access: Optional[str] = Field(None, description='"members" (the people listed) or "owner"')
    departments: List[str]


class AgentInfo(Schema):
    id: str
    name: str
    persona: Optional[str] = None
    role: str = ""
    department: str


class Agents(Schema):
    entry: Optional[str] = Field(None, description="who answers this person when nobody is named")
    agents: List[AgentInfo]


class Answer(Schema):
    run: Optional[str] = Field(None, description="this answer's run id (also in the streamed events)")
    agent: str
    answer: str
    steps: Optional[int] = None
    tools: Optional[List[str]] = Field(None, description="the tools used, in order")
    cost_usd: Optional[float] = None
    media: List[Dict[str, Any]] = Field(default_factory=list, description="pictures and videos made while answering: "
                                        "{kind, url}, or {kind, ref} fetched with GET /v1/media/<ref>")
    conversation: Optional[Union[str, int]] = None
    message_id: Optional[int] = None
    replayed: Optional[bool] = Field(None, description="true: the answer to an earlier request with this "
                                                       "Idempotency-Key (header Idempotent-Replayed: true)")


class Message(Schema):
    id: int
    at: str = Field(description="ISO time")
    from_: Literal["agent", "user"] = Field(alias="from")
    sender: Optional[str] = None
    status: str
    text: Optional[str] = None
    media: Optional[List[Dict[str, Any]]] = None


class History(Schema):
    conversation: str
    agent: str
    messages: List[Message] = Field(description="newest first")
    next: Optional[str] = Field(None, description="the `before` of the next page; none: no more")


class NewConversation(Schema):
    conversation: str
    agent: str
    reset: bool


class Deleted(Schema):
    conversation: str
    deleted: int


class ApprovalInfo(Schema):
    id: int
    ts: Optional[Any] = None
    agent: Optional[str] = None
    approver: Optional[str] = None
    action: Optional[str] = None
    amount_uzs: Optional[int] = None
    reason: Optional[str] = None


class Approvals(Schema):
    approvals: List[ApprovalInfo]


class Decided(Schema):
    id: int
    decision: Literal["approve", "reject"]
    message: str
    media: List[Dict[str, Any]] = Field(default_factory=list)
