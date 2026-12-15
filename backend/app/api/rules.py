"""Kural yönetimi (DC-D1).

GET  /api/rules                      -> kuralları listele
POST /api/rules                      -> yeni kural oluştur (DRAFT)
POST /api/rules/{rule_id}/validate   -> klinik onay (DRAFT -> CLINICALLY_VALIDATED)
POST /api/rules/{rule_id}/activate   -> devreye al (CLINICALLY_VALIDATED -> ACTIVE)
POST /api/rules/{rule_id}/retire     -> emekliye ayır (-> RETIRED)
POST /api/rules/{rule_id}/versions   -> kuralı değiştir: yeni sürüm (DRAFT) oluşturur (FR-27, BR-16)

Kurallar (Toplantı 1, karar 9-10-12):
- Yalnızca DOKTOR kural oluşturur, onaylar ve aktifleştirir. YÖNETİCİ kuralları okur ve
  devre dışı bırakır (FR-27, BR-26 "O, devre dışı bırakma", UC-17); oluşturamaz, onaylayamaz.
  Diğer roller 403 alır ve AuditLogs'a ACCESS_DENIED yazılır.
- Kurallar koda sabit yazılmaz; AlertRules tablosuna kayıt olarak girilir.
- Yaşam döngüsü: DRAFT -> CLINICALLY_VALIDATED -> ACTIVE -> RETIRED.
  Aşama atlanamaz (DRAFT -> ACTIVE reddedilir). Yalnızca ACTIVE kural uyarı üretir
  (kural motoru, BR-13).
- Klinik onayda onaylayan doktor ve kaynak bilgisi zorunludur. Kuralı yazan doktor
  kendi kuralını onaylayabilir.
- MVP'de yalnızca THRESHOLD ve TREND türleri oluşturulabilir.
- Hastaya özel kural (patient_id dolu) yalnızca o hastaya ATANMIŞ doktor tarafından
  oluşturulur ve yönetilir. Sistem geneli kuralı (patient_id boş) her doktor yönetir.
- Sürümleme (FR-27, BR-16): mevcut kural düzenlenmez; değişiklik aynı ad ve hasta için
  sürüm numarası bir artırılmış yeni bir DRAFT kayıt oluşturur ve aynı onay akışından geçer.
  Yeni sürüm ACTIVE olunca eski ACTIVE sürüm otomatik RETIRED olur. Eski uyarılar
  üretildikleri sürüme bağlı kalır (Alerts.rule_version). Aynı kuralın onay bekleyen
  ikinci bir sürümü açılamaz.
- Her kural değişikliği AuditLogs'a yazılır (RULE_CREATED, RULE_VERSION_CREATED,
  RULE_VALIDATED, RULE_ACTIVATED, RULE_RETIRED). details alanına sağlık verisi yazılmaz.
"""
import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action
from app.services.rule_engine import InvalidRuleParams, check_threshold, trend_size

router = APIRouter(prefix="/rules", tags=["rules"])

ReadingType = Literal["GLUCOSE", "BP", "HEART_RATE", "SPO2", "TEMPERATURE", "WEIGHT"]
RuleKind = Literal["THRESHOLD", "TREND"]  # MVP kapsamı
Severity = Literal["INFO", "WARNING", "URGENT"]
ApprovalStatus = Literal["DRAFT", "CLINICALLY_VALIDATED", "ACTIVE", "RETIRED"]

MAX_TREND_N = 10


def check_params(rule_kind: str, reading_type: str, p: dict) -> None:
    """condition_params, kural motorunun anlayacağı biçimde mi? Değilse ValueError."""
    try:
        if rule_kind == "THRESHOLD":
            if set(p) - {"operator", "value", "field"}:
                raise InvalidRuleParams("Eşik kuralı yalnızca operator, value ve field alır.")
            if isinstance(p.get("value"), bool) or not isinstance(p.get("value"), (int, float)):
                raise InvalidRuleParams("Eşik değeri (value) sayı olmalıdır.")
            check_threshold(0, p)
            field = p.get("field", "primary")
            if field not in ("primary", "systolic", "diastolic"):
                raise InvalidRuleParams("field yalnızca primary, systolic veya diastolic olabilir.")
            if field != "primary" and reading_type != "BP":
                raise InvalidRuleParams("systolic / diastolic alanı yalnızca tansiyon (BP) kuralında kullanılır.")
        else:  # TREND
            if set(p) - {"n", "direction", "field"}:
                raise InvalidRuleParams("Trend kuralı yalnızca n, direction ve field alır.")
            if trend_size(p) > MAX_TREND_N:
                raise InvalidRuleParams(f"Trend kuralında n en fazla {MAX_TREND_N} olabilir.")
    except InvalidRuleParams as exc:
        raise ValueError(f"Geçersiz kural koşulu: {exc}") from exc


# ---------------------------------------------------------------- şemalar
class RuleCreate(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    reading_type: ReadingType
    rule_kind: RuleKind
    condition_params: dict
    severity: Severity
    patient_id: int | None = Field(default=None, gt=0)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Kural adı en az 3 karakter olmalıdır.")
        return v

    @model_validator(mode="after")
    def _check_params(self):
        """condition_params, kural motorunun anlayacağı biçimde mi? (motorla aynı kontrol)"""
        check_params(self.rule_kind, self.reading_type, self.condition_params)
        return self


class RuleVersionCreate(BaseModel):
    """Yeni sürümde koşul ve önem derecesi değişebilir; ad, ölçüm türü ve kural türü aynı kalır."""
    condition_params: dict
    severity: Severity




class ValidateRequest(BaseModel):
    source_reference: str = Field(min_length=3, max_length=300)

    @field_validator("source_reference")
    @classmethod
    def _strip_source(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 3:
            raise ValueError("Kaynak bilgisi zorunludur (en az 3 karakter).")
        return v


class RuleOut(BaseModel):
    rule_id: int
    patient_id: int | None
    name: str
    reading_type: str
    rule_kind: str
    condition_params: dict
    severity: str
    approval_status: str
    source_reference: str | None
    version: int
    created_by_user_id: int
    created_by_name: str
    approved_by_user_id: int | None
    approved_by_name: str | None
    created_at: datetime
    approved_at: datetime | None


# ---------------------------------------------------------------- yardımcılar
_SELECT = """
    SELECT ar.rule_id, ar.patient_id, ar.name, ar.reading_type, ar.rule_kind,
           ar.condition_params, ar.severity, ar.approval_status, ar.source_reference,
           ar.version, ar.created_by_user_id, cu.full_name AS created_by_name,
           ar.approved_by_user_id, au.full_name AS approved_by_name,
           ar.created_at, ar.approved_at
    FROM AlertRules ar
    JOIN Users cu ON cu.user_id = ar.created_by_user_id
    LEFT JOIN Users au ON au.user_id = ar.approved_by_user_id
"""

# Doktorun yönetebildiği kurallar: sistem geneli + atandığı hastalara özel olanlar.
_DOCTOR_SCOPE = """
    (ar.patient_id IS NULL OR EXISTS (
        SELECT 1 FROM PatientAssignments pa
        WHERE pa.patient_id = ar.patient_id AND pa.assignee_user_id = :uid
          AND pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE'))
"""


def _to_out(row) -> RuleOut:
    data = dict(row)
    params = data["condition_params"]
    if isinstance(params, (str, bytes)):
        data["condition_params"] = json.loads(params)
    return RuleOut(**data)


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _is_assigned_doctor(db: Session, doctor_user_id: int, patient_id: int) -> bool:
    return db.execute(
        text(
            """
            SELECT 1 FROM PatientAssignments
            WHERE patient_id = :pid AND assignee_user_id = :uid
              AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'
            """
        ),
        {"pid": patient_id, "uid": doctor_user_id},
    ).first() is not None


def _deny(db: Session, request: Request, user: CurrentUser, patient_id: int | None, reason: str) -> HTTPException:
    """Atanmamış doktorun hastaya özel kurala erişimi: 403 + ACCESS_DENIED kaydı (BR-31)."""
    log_action(
        db, "ACCESS_DENIED", "DENIED", user_id=user.user_id, patient_id=patient_id,
        entity_type="AlertRules", ip_address=_ip(request),
        details=f"{request.method} {request.url.path} ({reason})",
    )
    db.commit()
    return HTTPException(status.HTTP_403_FORBIDDEN, "Bu hastanın kuralları için yetkiniz yok.")


def _get_rule_for_update(db: Session, request: Request, user: CurrentUser, rule_id: int):
    row = db.execute(
        text("SELECT rule_id, patient_id, approval_status FROM AlertRules WHERE rule_id = :id FOR UPDATE"),
        {"id": rule_id},
    ).mappings().first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kural bulunamadı.")
    if row["patient_id"] is not None and not _is_assigned_doctor(db, user.user_id, row["patient_id"]):
        raise _deny(db, request, user, row["patient_id"], "atanmamış doktor")
    return row


def _load(db: Session, rule_id: int) -> RuleOut:
    row = db.execute(text(_SELECT + " WHERE ar.rule_id = :id"), {"id": rule_id}).mappings().first()
    return _to_out(row)


# ---------------------------------------------------------------- uç noktalar
@router.get("", response_model=list[RuleOut])
def list_rules(
    approval_status: ApprovalStatus | None = Query(default=None),
    reading_type: ReadingType | None = Query(default=None),
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR, Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Doktor: sistem geneli + atandığı hastalara özel kurallar. Yönetici: tüm kurallar (BR-26 "O")."""
    where = [_DOCTOR_SCOPE] if doctor.role == Role.DOKTOR else ["1 = 1"]
    params: dict = {"uid": doctor.user_id}
    if approval_status:
        where.append("ar.approval_status = :st")
        params["st"] = approval_status
    if reading_type:
        where.append("ar.reading_type = :rt")
        params["rt"] = reading_type
    rows = db.execute(
        text(_SELECT + " WHERE " + " AND ".join(where) + " ORDER BY ar.rule_id DESC"), params
    ).mappings().all()
    return [_to_out(r) for r in rows]


@router.post("", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(
    body: RuleCreate,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Yeni kural her zaman DRAFT ve sürüm 1 olarak açılır."""
    if body.patient_id is not None:
        exists = db.execute(
            text("SELECT 1 FROM Patients WHERE patient_id = :pid"), {"pid": body.patient_id}
        ).first()
        if exists is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Hasta bulunamadı.")
        if not _is_assigned_doctor(db, doctor.user_id, body.patient_id):
            raise _deny(db, request, doctor, body.patient_id, "atanmamış doktor")

    # UNIQUE(patient_id, name, version) NULL patient_id'de çalışmaz; aynı adı burada denetleriz.
    duplicate = db.execute(
        text("SELECT 1 FROM AlertRules WHERE name = :name AND patient_id <=> :pid"),
        {"name": body.name, "pid": body.patient_id},
    ).first()
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, "Aynı adla bir kural zaten var.")

    result = db.execute(
        text(
            """
            INSERT INTO AlertRules
                (patient_id, created_by_user_id, name, reading_type, rule_kind,
                 condition_params, severity, approval_status, version)
            VALUES (:pid, :uid, :name, :rtype, :kind, :params, :sev, 'DRAFT', 1)
            """
        ),
        {
            "pid": body.patient_id, "uid": doctor.user_id, "name": body.name,
            "rtype": body.reading_type, "kind": body.rule_kind,
            "params": json.dumps(body.condition_params), "sev": body.severity,
        },
    )
    rule_id = result.lastrowid
    log_action(
        db, "RULE_CREATED", "SUCCESS", user_id=doctor.user_id, patient_id=body.patient_id,
        entity_type="AlertRules", entity_id=rule_id, ip_address=_ip(request),
        details=f"{body.reading_type} {body.rule_kind} {body.severity} -> DRAFT",
    )
    db.commit()
    return _load(db, rule_id)


@router.post("/{rule_id}/validate", response_model=RuleOut)
def validate_rule(
    rule_id: int,
    body: ValidateRequest,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Klinik onay: onaylayan doktor ve kaynak bilgisi kaydedilir."""
    rule = _get_rule_for_update(db, request, doctor, rule_id)
    if rule["approval_status"] != "DRAFT":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Yalnızca taslak (DRAFT) kural onaylanabilir; bu kural {rule['approval_status']}.",
        )
    db.execute(
        text(
            """
            UPDATE AlertRules
            SET approval_status = 'CLINICALLY_VALIDATED', approved_by_user_id = :uid,
                source_reference = :src, approved_at = UTC_TIMESTAMP()
            WHERE rule_id = :id
            """
        ),
        {"uid": doctor.user_id, "src": body.source_reference, "id": rule_id},
    )
    log_action(
        db, "RULE_VALIDATED", "SUCCESS", user_id=doctor.user_id, patient_id=rule["patient_id"],
        entity_type="AlertRules", entity_id=rule_id, ip_address=_ip(request),
        details="DRAFT -> CLINICALLY_VALIDATED",
    )
    db.commit()
    return _load(db, rule_id)


@router.post("/{rule_id}/activate", response_model=RuleOut)
def activate_rule(
    rule_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """Yalnızca klinik onaylı kural devreye alınır; taslaktan doğrudan ACTIVE olmaz."""
    rule = _get_rule_for_update(db, request, doctor, rule_id)
    if rule["approval_status"] != "CLINICALLY_VALIDATED":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Kural önce klinik olarak onaylanmalıdır (CLINICALLY_VALIDATED); "
            f"bu kural {rule['approval_status']}.",
        )
    # BR-16: aynı kuralın (ad + hasta) önceki ACTIVE sürümü kullanımdan kalkar.
    info = db.execute(
        text("SELECT name, patient_id, version FROM AlertRules WHERE rule_id = :id"), {"id": rule_id}
    ).mappings().first()
    older = db.execute(
        text(
            "SELECT rule_id, version FROM AlertRules WHERE name = :n AND patient_id <=> :p "
            "AND approval_status = 'ACTIVE' AND rule_id <> :id"
        ),
        {"n": info["name"], "p": info["patient_id"], "id": rule_id},
    ).mappings().all()
    for o in older:
        db.execute(text("UPDATE AlertRules SET approval_status = 'RETIRED' WHERE rule_id = :id"), {"id": o["rule_id"]})
        log_action(
            db, "RULE_RETIRED", "SUCCESS", user_id=doctor.user_id, patient_id=rule["patient_id"],
            entity_type="AlertRules", entity_id=o["rule_id"], ip_address=_ip(request),
            details=f"ACTIVE -> RETIRED (yerine sürüm {info['version']} devreye alındı)",
        )
    db.execute(text("UPDATE AlertRules SET approval_status = 'ACTIVE' WHERE rule_id = :id"), {"id": rule_id})
    log_action(
        db, "RULE_ACTIVATED", "SUCCESS", user_id=doctor.user_id, patient_id=rule["patient_id"],
        entity_type="AlertRules", entity_id=rule_id, ip_address=_ip(request),
        details="CLINICALLY_VALIDATED -> ACTIVE",
    )
    db.commit()
    return _load(db, rule_id)


@router.post("/{rule_id}/retire", response_model=RuleOut)
def retire_rule(
    rule_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR, Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Kuralı kullanımdan kaldırır (devre dışı bırakma). Silinmez; mevcut uyarılar kurala bağlı kalır.

    Doktor (hastaya özel kuralda atanmış olmalı) veya yönetici (her kural) yapabilir.
    """
    if doctor.role == Role.YONETICI:
        rule = db.execute(
            text("SELECT rule_id, patient_id, approval_status FROM AlertRules WHERE rule_id = :id FOR UPDATE"),
            {"id": rule_id},
        ).mappings().first()
        if rule is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Kural bulunamadı.")
    else:
        rule = _get_rule_for_update(db, request, doctor, rule_id)
    if rule["approval_status"] == "RETIRED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Kural zaten emekliye ayrılmış (RETIRED).")
    db.execute(text("UPDATE AlertRules SET approval_status = 'RETIRED' WHERE rule_id = :id"), {"id": rule_id})
    log_action(
        db, "RULE_RETIRED", "SUCCESS", user_id=doctor.user_id, patient_id=rule["patient_id"],
        entity_type="AlertRules", entity_id=rule_id, ip_address=_ip(request),
        details=f"{rule['approval_status']} -> RETIRED" + (" (yönetici)" if doctor.role == Role.YONETICI else ""),
    )
    db.commit()
    return _load(db, rule_id)


@router.post("/{rule_id}/versions", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_version(
    rule_id: int,
    body: RuleVersionCreate,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    """FR-27/BR-16: kural değişikliği yeni sürüm (DRAFT) oluşturur; eski sürüm değişmez."""
    base = _get_rule_for_update(db, request, doctor, rule_id)
    src = db.execute(
        text("SELECT name, patient_id, reading_type, rule_kind FROM AlertRules WHERE rule_id = :id"),
        {"id": rule_id},
    ).mappings().first()
    try:
        check_params(src["rule_kind"], src["reading_type"], body.condition_params)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    pending = db.execute(
        text(
            "SELECT 1 FROM AlertRules WHERE name = :n AND patient_id <=> :p "
            "AND approval_status IN ('DRAFT','CLINICALLY_VALIDATED') LIMIT 1"
        ),
        {"n": src["name"], "p": src["patient_id"]},
    ).first()
    if pending:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Bu kuralın onay bekleyen bir sürümü zaten var. Önce onu onaylayın veya kullanımdan kaldırın.",
        )
    next_version = db.execute(
        text("SELECT MAX(version) + 1 FROM AlertRules WHERE name = :n AND patient_id <=> :p"),
        {"n": src["name"], "p": src["patient_id"]},
    ).scalar()
    result = db.execute(
        text(
            """
            INSERT INTO AlertRules
                (patient_id, created_by_user_id, name, reading_type, rule_kind,
                 condition_params, severity, approval_status, version)
            VALUES (:pid, :uid, :name, :rtype, :kind, :params, :sev, 'DRAFT', :ver)
            """
        ),
        {
            "pid": src["patient_id"], "uid": doctor.user_id, "name": src["name"],
            "rtype": src["reading_type"], "kind": src["rule_kind"],
            "params": json.dumps(body.condition_params), "sev": body.severity, "ver": next_version,
        },
    )
    new_id = result.lastrowid
    log_action(
        db, "RULE_VERSION_CREATED", "SUCCESS", user_id=doctor.user_id, patient_id=base["patient_id"],
        entity_type="AlertRules", entity_id=new_id, ip_address=_ip(request),
        details=f"kural #{rule_id} -> sürüm {next_version} (DRAFT)",
    )
    db.commit()
    return _load(db, new_id)
