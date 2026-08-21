"""The relational boundary: engine, session lifecycle, models, repositories.

    from src.stores.database.session import get_session, session_scope
    from src.stores.database.repositories import CaseRepository

Reached through a narrow surface: callers take a repository; they do not
import a model class or build queries, so the schema can change without
touching the use-case layer.
"""
