"""Doktor ataması (DC-14).

GET  /api/admin/assignments                       -> doktor atamalarını listele
GET  /api/admin/assignments/options               -> atama formu için hasta ve doktor listesi
POST /api/admin/assignments                       -> hastaya doktor ata
POST /api/admin/assignments/{assignment_id}/end   -> atamayı sonlandır (status = ENDED)

Kurallar (SRS FR-10, FR-12, BR-26; Diamond Code notu):
- Doktor atamasını YALNIZCA yönetici yapar ve sonlandırır; diğer roller 403 alır.
- Atanan doktor hastanın ölçüm, EKG, laboratuvar ve uyarılarını görür (seed'deki
  doktor atamasıyla aynı izinler).
- Atama sonlanınca doktor hastanın verisini göremez: tüm erişim kontrolleri
  yalnızca status = 'ACTIVE' atamalara bakar.
- Yönetici bu ekranda yalnızca ad / e-posta görür, sağlık verisi görmez (BR-27).
- Atama işlemleri AuditLogs'a yazılır (ASSIGNMENT_CREATED, ASSIGNMENT_ENDED).
- Bakıcı izinleri bu modülün işi değildir (onları hasta verir, DC-16).
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, require_role
from app.db.session import get_db
from app.services.audit import log_action

router = APIRouter(prefix="/admin/assignments", tags=["admin"])


# ---------------------------------------------------------------- şemalar
class AssignmentCreate(BaseModel):
    patient_id: int = Field(gt=0)
    doctor_user_id: int = Field(gt=0)


class AssignmentOut(BaseModel):
    assignment_id: int
    patient_id: int
    patient_name: str
    doctor_user_id: int
    doctor_name: str
    specialty: str | None
    status: str
    start_date: date
    end_date: date | None
    granted_by_name: str


class PatientOption(BaseModel):
    patient_id: int
    full_name: str
    email: str


class DoctorOption(BaseModel):
    doctor_user_id: int
    full_name: str
    specialty: str | None
    institution: str | None


class AssignmentOptions(BaseModel):
    patients: list[PatientOption]
    doctors: list[DoctorOption]


# ---------------------------------------------------------------- yardımcılar
_SELECT = """
    SELECT pa.assignment_id, pa.patient_id, pu.full_name AS patient_name,
           pa.assignee_user_id AS doctor_user_id, du.full_name AS doctor_name, d.specialty,
           pa.status, pa.start_date, pa.end_date, gu.full_name AS granted_by_name
    FROM PatientAssignments pa
    JOIN Patients p  ON p.patient_id = pa.patient_id
    JOIN Users pu    ON pu.user_id = p.user_id
    JOIN Users du    ON du.user_id = pa.assignee_user_id
    LEFT JOIN Doctors d ON d.user_id = pa.assignee_user_id
    JOIN Users gu    ON gu.user_id = pa.granted_by_user_id
    WHERE pa.assignment_type = 'DOCTOR'
"""


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _load(db: Session, assignment_id: int) -> AssignmentOut:
    row = db.execute(text(_SELECT + " AND pa.assignment_id = :id"), {"id": assignment_id}).mappings().first()
    return AssignmentOut(**row)


# ---------------------------------------------------------------- uç noktalar
@router.get("", response_model=list[AssignmentOut])
def list_assignments(
    only_active: bool = Query(default=True),
    patient_id: int | None = Query(default=None, gt=0),
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    sql = _SELECT
    params: dict = {}
    if only_active:
        sql += " AND pa.status = 'ACTIVE'"
    if patient_id:
        sql += " AND pa.patient_id = :pid"
        params["pid"] = patient_id
    sql += " ORDER BY pa.status = 'ENDED', pu.full_name, pa.assignment_id DESC"
    return [AssignmentOut(**r) for r in db.execute(text(sql), params).mappings().all()]


@router.get("/options", response_model=AssignmentOptions)
def assignment_options(
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    """Formdaki açılır listeler: aktif hesaplı hastalar ve doktorlar."""
    patients = db.execute(
        text(
            """
            SELECT p.patient_id, u.full_name, u.email FROM Patients p
            JOIN Users u ON u.user_id = p.user_id
            WHERE u.is_active = 1 ORDER BY u.full_name
            """
        )
    ).mappings().all()
    doctors = db.execute(
        text(
            """
            SELECT u.user_id AS doctor_user_id, u.full_name, d.specialty, d.institution
            FROM Users u JOIN Roles r ON r.role_id = u.role_id
            LEFT JOIN Doctors d ON d.user_id = u.user_id
            WHERE r.role_name = 'DOKTOR' AND u.is_active = 1 ORDER BY u.full_name
            """
        )
    ).mappings().all()
    return AssignmentOptions(
        patients=[PatientOption(**p) for p in patients],
        doctors=[DoctorOption(**d) for d in doctors],
    )


@router.post("", response_model=AssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(
    body: AssignmentCreate,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    patient = db.execute(
        text("""SELECT p.patient_id, u.is_active FROM Patients p JOIN Users u ON u.user_id = p.user_id
                WHERE p.patient_id = :pid"""),
        {"pid": body.patient_id},
    ).mappings().first()
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hasta bulunamadı.")
    if not patient["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Hastanın hesabı henüz onaylanmamış.")

    doctor = db.execute(
        text("""SELECT u.user_id, u.is_active, r.role_name FROM Users u
                JOIN Roles r ON r.role_id = u.role_id WHERE u.user_id = :uid"""),
        {"uid": body.doctor_user_id},
    ).mappings().first()
    if doctor is None or doctor["role_name"] != Role.DOKTOR:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen kullanıcı bir doktor değil.")
    if not doctor["is_active"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Doktorun hesabı aktif değil.")

    active = db.execute(
        text("""SELECT 1 FROM PatientAssignments WHERE patient_id = :pid AND assignee_user_id = :uid
                AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"""),
        {"pid": body.patient_id, "uid": body.doctor_user_id},
    ).first()
    if active:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu doktor bu hastaya zaten atanmış.")

    # Aynı gün sonlandırılıp yeniden atanırsa UNIQUE(patient, assignee, type, start_date)
    # çakışır; o durumda bugünkü kaydı yeniden etkinleştiririz.
    today_row = db.execute(
        text("""SELECT assignment_id FROM PatientAssignments WHERE patient_id = :pid
                AND assignee_user_id = :uid AND assignment_type = 'DOCTOR' AND start_date = UTC_DATE()"""),
        {"pid": body.patient_id, "uid": body.doctor_user_id},
    ).first()
    if today_row:
        assignment_id = today_row[0]
        db.execute(
            text("""UPDATE PatientAssignments SET status = 'ACTIVE', end_date = NULL,
                    granted_by_user_id = :admin WHERE assignment_id = :id"""),
            {"admin": admin.user_id, "id": assignment_id},
        )
    else:
        assignment_id = db.execute(
            text(
                """
                INSERT INTO PatientAssignments
                    (patient_id, assignee_user_id, granted_by_user_id, assignment_type,
                     can_view_readings, can_view_ecg, can_view_labs, can_receive_alerts,
                     can_enter_readings, status, start_date)
                VALUES (:pid, :uid, :admin, 'DOCTOR', 1, 1, 1, 1, 0, 'ACTIVE', UTC_DATE())
                """
            ),
            {"pid": body.patient_id, "uid": body.doctor_user_id, "admin": admin.user_id},
        ).lastrowid

    log_action(
        db, "ASSIGNMENT_CREATED", "SUCCESS", user_id=admin.user_id, patient_id=body.patient_id,
        entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
        details=f"doktor user_id={body.doctor_user_id}",
    )
    db.commit()
    return _load(db, assignment_id)


@router.post("/{assignment_id}/end", response_model=AssignmentOut)
def end_assignment(
    assignment_id: int,
    request: Request,
    admin: CurrentUser = Depends(require_role(Role.YONETICI)),
    db: Session = Depends(get_db),
):
    row = db.execute(
        text("""SELECT assignment_id, patient_id, assignee_user_id, assignment_type, status
                FROM PatientAssignments WHERE assignment_id = :id FOR UPDATE"""),
        {"id": assignment_id},
    ).mappings().first()
    if row is None or row["assignment_type"] != "DOCTOR":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doktor ataması bulunamadı.")
    if row["status"] == "ENDED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu atama zaten sonlandırılmış.")

    db.execute(
        text("""UPDATE PatientAssignments SET status = 'ENDED', end_date = UTC_DATE()
                WHERE assignment_id = :id"""),
        {"id": assignment_id},
    )
    log_action(
        db, "ASSIGNMENT_ENDED", "SUCCESS", user_id=admin.user_id, patient_id=row["patient_id"],
        entity_type="PatientAssignments", entity_id=assignment_id, ip_address=_ip(request),
        details=f"doktor user_id={row['assignee_user_id']}",
    )
    db.commit()
    return _load(db, assignment_id)
