"""Deterministic dedup key for guest-message ingestion.

The same (reservation, normalized message, optional client key) always maps
to the same key, so a retried webhook or a double-clicked submit cannot
create a second case. The unique constraint on guest_messages.dedup_key is
the backstop under races.
"""

import hashlib
import re


def compute_dedup_key(
    reservation_id: str, body: str, client_key: str | None = None
) -> str:
    normalized = re.sub(r"\s+", " ", body.strip().lower())
    material = "|".join([reservation_id, normalized, client_key or ""])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
