"""Generic repository. Every query that returns user data is scoped by owner id,
which is how user-level data isolation is enforced in the application layer
(database/rls_policies.sql adds row-level security for direct Supabase access)."""
from __future__ import annotations

import uuid
from typing import Generic, Optional, Type, TypeVar

from sqlalchemy.orm import Session

from app.services.errors import NotFoundError

T = TypeVar("T")


class Repository(Generic[T]):
    model: Type[T]
    label = "Resource"

    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, obj_id: uuid.UUID) -> Optional[T]:
        return self.db.get(self.model, obj_id)

    def add(self, obj: T) -> T:
        self.db.add(obj)
        self.db.flush()
        return obj

    def delete(self, obj: T) -> None:
        self.db.delete(obj)
        self.db.flush()

    def _or_404(self, obj: Optional[T]) -> T:
        # 404 (not 403) so that the existence of other users' resources is not revealed.
        if obj is None:
            raise NotFoundError(f"{self.label} not found")
        return obj
