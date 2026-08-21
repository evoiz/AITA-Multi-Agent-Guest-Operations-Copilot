"""Boundaries with the outside world: LLM vendors, storage, external APIs.

A store may be imported by controllers and tasks. A store must never import a
controller or a route — that direction is what keeps this layer replaceable
and testable without a running application.
"""
