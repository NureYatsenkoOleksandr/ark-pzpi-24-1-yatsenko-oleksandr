"""Custody journal stored as a hash chain.

Each entry contains a SHA-256 hash of its own content and of the previous hash,
so changing any old entry breaks all the entries after it.
"""

import hashlib
import json
from datetime import UTC

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JournalEntry, Shipment, User, utcnow

GENESIS_HASH = "0" * 64


def entry_hash(entry: JournalEntry) -> str:
    """Hash all fields of the entry, including the hash of the previous one."""
    created_at = entry.created_at.astimezone(UTC).isoformat(timespec="microseconds")
    content = [
        entry.shipment_id,
        entry.seq,
        entry.action,
        entry.actor_id,
        entry.payload,
        created_at,
        entry.prev_hash,
    ]
    encoded = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def append(db: Session, shipment: Shipment, actor: User, action: str, **payload) -> JournalEntry:
    """Add an entry. The caller must hold the shipment lock (see lock_shipment)."""
    last = db.scalar(
        select(JournalEntry)
        .where(JournalEntry.shipment_id == shipment.id)
        .order_by(JournalEntry.seq.desc())
        .limit(1)
    )
    entry = JournalEntry(
        shipment_id=shipment.id,
        seq=last.seq + 1 if last else 1,
        action=action,
        actor_id=actor.id,
        payload=payload,
        created_at=utcnow(),
        prev_hash=last.hash if last else GENESIS_HASH,
    )
    entry.hash = entry_hash(entry)
    db.add(entry)
    db.flush()
    return entry


def entries(db: Session, shipment_id: int) -> list[JournalEntry]:
    query = select(JournalEntry).where(JournalEntry.shipment_id == shipment_id)
    return list(db.scalars(query.order_by(JournalEntry.seq)))


def first_broken_seq(items: list[JournalEntry]) -> int | None:
    """Return the number of the first damaged entry, or None if the chain is intact."""
    prev_hash = GENESIS_HASH
    for expected_seq, entry in enumerate(items, start=1):
        is_linked = entry.seq == expected_seq and entry.prev_hash == prev_hash
        if not is_linked or entry.hash != entry_hash(entry):
            return expected_seq
        prev_hash = entry.hash
    return None
