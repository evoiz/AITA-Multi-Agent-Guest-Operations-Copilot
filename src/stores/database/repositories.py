"""Repositories: the seam between ORM rows and the rest of the application.

Controllers talk to a repository, never to a `Session` and never to a model
class. That keeps query construction in one place and, more importantly, keeps
SQLAlchemy out of the use-case layer — `history()` hands back
`stores.llm.protocols.Message` objects that go straight into an `LLMRequest`,
so nothing above this file knows the conversation came from Postgres.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.stores.database.models import ChatTurn, Conversation
from src.stores.llm.protocols import LLMResponse, Message, Role


class ConversationRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # -------------------------------------------------------------- reads

    def get(self, conversation_id: str) -> Conversation | None:
        return self.session.get(Conversation, conversation_id)

    def list_recent(self, limit: int = 20) -> list[Conversation]:
        statement = (
            select(Conversation)
            .order_by(Conversation.created_at.desc())
            .limit(limit)
        )
        return list(self.session.scalars(statement))

    def history(self, conversation_id: str) -> list[Message]:
        """Replay a conversation as domain messages, ready for an LLMRequest."""
        conversation = self.get(conversation_id)
        if conversation is None:
            return []
        return [
            Message(role=Role(turn.role), content=turn.content)
            for turn in conversation.turns
            # Tool turns are not replayed from storage: their results are only
            # meaningful inside the loop that produced them.
            if turn.role in {Role.USER.value, Role.ASSISTANT.value}
        ]

    # ------------------------------------------------------------- writes

    def create(self, title: str | None = None) -> Conversation:
        conversation = Conversation(title=title)
        self.session.add(conversation)
        self.session.flush()
        # flush, not commit: the caller owns the transaction boundary, but the
        # generated id is needed now.
        return conversation

    def append(
        self,
        conversation: Conversation,
        role: Role,
        content: str,
        response: LLMResponse | None = None,
    ) -> ChatTurn:
        """Append one turn, carrying the model metadata when there is any."""
        usage = response.usage if response else None
        turn = ChatTurn(
            conversation_id=conversation.id,
            position=len(conversation.turns),
            role=role.value,
            content=content,
            model=response.model if response else None,
            provider=response.provider if response else None,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
        )
        self.session.add(turn)
        conversation.turns.append(turn)
        self.session.flush()
        return turn

    def delete(self, conversation_id: str) -> bool:
        conversation = self.get(conversation_id)
        if conversation is None:
            return False
        self.session.delete(conversation)
        self.session.flush()
        return True
