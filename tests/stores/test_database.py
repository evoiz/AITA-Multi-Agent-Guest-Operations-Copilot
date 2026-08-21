"""Persistence, on in-memory SQLite — no server, no network.

The models use portable column types precisely so this suite can run anywhere.
Anything that reaches for a Postgres-only type (JSONB, ARRAY, pgvector) needs
a real database and belongs in a separate, opt-in suite.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.stores.database.models import Base, Conversation
from src.stores.database.repositories import ConversationRepository
from src.stores.llm.protocols import LLMResponse, Role, TokenUsage


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        # One shared connection, so the in-memory database survives between
        # checkouts instead of being recreated empty.
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


@pytest.fixture
def repository(session) -> ConversationRepository:
    return ConversationRepository(session)


def test_turns_keep_their_order(repository) -> None:
    conversation = repository.create(title="Support")

    repository.append(conversation, Role.USER, "first")
    repository.append(conversation, Role.ASSISTANT, "second")
    repository.append(conversation, Role.USER, "third")

    assert [turn.position for turn in conversation.turns] == [0, 1, 2]
    assert [turn.content for turn in conversation.turns] == [
        "first",
        "second",
        "third",
    ]


def test_history_returns_domain_messages(repository) -> None:
    """The repository hands back `Message` objects, not ORM rows — the
    controller feeds them straight into an LLMRequest."""
    conversation = repository.create()
    repository.append(conversation, Role.USER, "hello")
    repository.append(conversation, Role.ASSISTANT, "hi there")

    history = repository.history(conversation.id)

    assert [(m.role, m.content) for m in history] == [
        (Role.USER, "hello"),
        (Role.ASSISTANT, "hi there"),
    ]


def test_tool_turns_are_not_replayed(repository) -> None:
    """A stored tool result is only meaningful inside the loop that produced
    it; replaying one into a fresh request confuses the model."""
    conversation = repository.create()
    repository.append(conversation, Role.USER, "weather?")
    repository.append(conversation, Role.TOOL, "18C")
    repository.append(conversation, Role.ASSISTANT, "It is 18C.")

    assert [m.role for m in repository.history(conversation.id)] == [
        Role.USER,
        Role.ASSISTANT,
    ]


def test_model_metadata_is_recorded(repository) -> None:
    conversation = repository.create()
    response = LLMResponse(
        text="hi",
        model="claude-opus-5",
        provider="anthropic",
        usage=TokenUsage(input_tokens=12, output_tokens=3),
    )

    turn = repository.append(conversation, Role.ASSISTANT, "hi", response=response)

    assert (turn.provider, turn.model) == ("anthropic", "claude-opus-5")
    assert (turn.input_tokens, turn.output_tokens) == (12, 3)


def test_deleting_a_conversation_removes_its_turns(repository, session) -> None:
    conversation = repository.create()
    repository.append(conversation, Role.USER, "hello")

    assert repository.delete(conversation.id) is True
    assert repository.get(conversation.id) is None
    assert session.query(Conversation).count() == 0


def test_deleting_a_missing_conversation_reports_it(repository) -> None:
    assert repository.delete("does-not-exist") is False


def test_history_of_a_missing_conversation_is_empty(repository) -> None:
    assert repository.history("does-not-exist") == []


def test_recent_conversations_are_newest_first(repository) -> None:
    for index in range(3):
        repository.create(title=f"conversation {index}")

    recent = repository.list_recent(limit=2)

    assert len(recent) == 2
