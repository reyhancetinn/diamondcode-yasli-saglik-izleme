"""Denetim kaydı (AuditLogs) ortak fonksiyonu (DC-07, BR-31).

Kritik işlemler bu fonksiyonla kaydedilir. Diamond Code'un Toplantı 1 notuna
göre en az şu olaylar loglanmalıdır:
    LOGIN, ASSIGNMENT_*, READING_VOID, RULE_*, ACCESS_DENIED

Kullanım:
    from app.services.audit import log_action
    log_action(db, "READING_VOID", "SUCCESS", user_id=user.user_id,
               patient_id=patient_id, entity_type="HealthReadings", entity_id=reading_id)
    db.commit()   # kaydı kalıcı yapmak çağıranın işidir

ÖNEMLİ: `details` alanına sağlık verisi (ölçüm değeri, tanı vb.) YAZILMAZ.
"""
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

Outcome = Literal["SUCCESS", "DENIED", "FAILURE"]

_INSERT = text(
    """
    INSERT INTO AuditLogs
        (user_id, patient_id, action_type, entity_type, entity_id, outcome, ip_address, details)
    VALUES
        (:user_id, :patient_id, :action_type, :entity_type, :entity_id, :outcome, :ip_address, :details)
    """
)


def log_action(
    db: Session,
    action_type: str,
    outcome: Outcome,
    *,
    user_id: int | None = None,
    patient_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
    ip_address: str | None = None,
    details: str | None = None,
) -> None:
    """AuditLogs tablosuna bir satır ekler (commit etmez)."""
    db.execute(
        _INSERT,
        {
            "user_id": user_id,
            "patient_id": patient_id,
            "action_type": action_type[:50],
            "entity_type": entity_type[:40] if entity_type else None,
            "entity_id": entity_id,
            "outcome": outcome,
            "ip_address": ip_address[:45] if ip_address else None,
            "details": details[:500] if details else None,
        },
    )
