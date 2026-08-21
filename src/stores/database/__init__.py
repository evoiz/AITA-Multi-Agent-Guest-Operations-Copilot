"""The relational boundary: engine, session lifecycle, models, repositories.

    from src.stores.database.session import get_session, session_scope
    from src.stores.database.repositories import ConversationRepository

Like the vendor boundaries, this one is reached through a narrow surface.
Controllers take a repository; they do not import a model class or build
queries, so the schema can change without touching the use-case layer.
"""
