"""Boundaries with the outside world. Here, that is the database.

A store may be imported by controllers, services, and Temporal activities. A
store must never import a controller or a route — that direction is what keeps
this layer replaceable and testable without a running application.

The model boundary is not here: Google ADK owns it, behind `src/agents/`.
"""
