"""Aprobación humana (HITL).

Toda salida de impacto se emite como borrador con una ApprovalRequest. El canal concreto
(Teams, Slack, Step Functions, Workflows, Logic Apps) se implementa en cada caso; aquí
queda el contrato común y el registro auditable de la decisión.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class Decision(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


class ApprovalRequest(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    case: str
    artifact_uri: str
    summary: str
    risk_flags: list[str] = Field(default_factory=list)
    approver_role: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decision: Decision = Decision.pending
    decided_by: str | None = None
    decided_at: datetime | None = None
    comment: str | None = None

    def decide(self, decision: Decision, by: str, comment: str | None = None) -> "ApprovalRequest":
        if self.decision != Decision.pending:
            raise ValueError("La solicitud ya fue decidida; cree una nueva versión del borrador.")
        return self.model_copy(
            update={"decision": decision, "decided_by": by, "decided_at": datetime.now(timezone.utc), "comment": comment}
        )
