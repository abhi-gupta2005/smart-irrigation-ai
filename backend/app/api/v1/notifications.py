"""/api/v1/notifications – in-app alerts."""
from __future__ import annotations

import uuid
from typing import List

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User
from app.repositories.operations_repository import NotificationRepository
from app.schemas.operations import NotificationOut, UnreadCount
from app.security.deps import get_current_user

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=List[NotificationOut])
def list_notifications(unread_only: bool = Query(False), limit: int = Query(50, ge=1, le=200),
                       offset: int = Query(0, ge=0), user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    return NotificationRepository(db).list_for_user(user.id, unread_only, limit, offset)


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return UnreadCount(unread=NotificationRepository(db).unread_count(user.id))


@router.post("/read-all", response_model=UnreadCount)
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    NotificationRepository(db).mark_all_read(user.id)
    db.commit()
    return UnreadCount(unread=0)


@router.post("/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: uuid.UUID, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    notification = NotificationRepository(db).get_owned(notification_id, user.id)
    notification.is_read = True
    db.commit()
    return notification


@router.delete("/{notification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_notification(notification_id: uuid.UUID, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    repo = NotificationRepository(db)
    repo.delete(repo.get_owned(notification_id, user.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
