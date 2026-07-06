"""Poll and Option models — the core domain entities for voting."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import String, DateTime, Text, Integer, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.user import User

# Valid poll status transitions
VALID_TRANSITIONS_DICT = {
    "draft": ["active"],
    "active": ["closed"],
    "closed": [],  # terminal state
}

VALID_STATUS_SET = set(VALID_TRANSITIONS_DICT.keys())


class Poll(Base):
    __tablename__ = "polls"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    closes_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    creator_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id"), nullable=False
    )

    # Relationships
    options: Mapped[list["Option"]] = relationship(
        "Option", back_populates="poll", cascade="all, delete-orphan", order_by="Option.position"
    )
    creator: Mapped["User"] = relationship("User", foreign_keys=[creator_id], lazy="select")

    def check_can_transition_to(self, new_status: str) -> bool:
        """Check if a status transition is valid.

        Args:
            new_status: The target status to transition to

        Returns:
            True if the transition is allowed, False otherwise
        """
        return new_status in VALID_TRANSITIONS_DICT.get(self.status, [])

    def check_is_voteable(self) -> bool:
        """Check if this poll is currently accepting votes.

        Returns:
            True if poll is active and not expired, False otherwise
        """
        if self.status != "active":
            return False
        if self.closes_at and datetime.now(timezone.utc) >= self.closes_at:
            return False
        return True

    def to_dict(self, is_include_options: bool = True) -> dict:
        """Serialize to dict.

        Args:
            is_include_options: Whether to include options in output
        """
        poll_snapshot_dict = {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "closes_at": self.closes_at.isoformat() if self.closes_at else None,
            "creator_id": self.creator_id,
            "creator_name": self.creator.display_name if self.creator else None,
        }
        if is_include_options and self.options:
            poll_snapshot_dict["options"] = [opt.to_dict() for opt in self.options]
        return poll_snapshot_dict


class Option(Base):
    __tablename__ = "options"
    __table_args__ = (UniqueConstraint("poll_id", "position", name="uq_option_position"),)

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    poll_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("polls.id", ondelete="CASCADE"), nullable=False
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    # Relationships
    poll: Mapped["Poll"] = relationship("Poll", back_populates="options")

    def to_dict(self) -> dict:
        """Serialize to dict."""
        return {
            "id": self.id,
            "poll_id": self.poll_id,
            "label": self.label,
            "position": self.position,
        }
