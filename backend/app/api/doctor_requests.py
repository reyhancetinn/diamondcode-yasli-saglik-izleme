"""Doktor seçimi / takip talebi (Proje 3: CR-05, CR-06; D9, Y2, #6).

Hasta (HASTA):
    GET  /api/doctor-requests/options?area=   -> takip alanı, sorumlu doktor, bekleyen talep, doktor listesi
    PUT  /api/doctor-requests/area            -> takip alanını kaydet (Diyabet / Hipertansiyon / Kalp / Genel)
    POST /api/doctor-requests                 -> doktora takip talebi gönder
    POST /api/doctor-requests/{id}/cancel     -> bekleyen talebini geri çek
Doktor (DOKTOR):
    POST /api/doctor-requests/{id}/accept     -> kabul et: tek sorumlu doktor olur
    POST /api/doctor-requests/{id}/reject     -> gerekçeyle reddet
İkisi:
    GET  /api/doctor-requests?status=         -> hasta kendi taleplerini, doktor kendisine gelenleri görür

Kurallar:
- Önceden doktoru yalnızca yönetici atıyordu; hasta doktorunu bilmiyordu. Artık olağan
  yol budur; yönetici ataması istisnai durumlar için kalır.
- Hastanın aynı anda tek bekleyen talebi olur; yenisi için öncekini geri çekmelidir.
- Doktor kabul edince hastanın TEK sorumlu doktoru olur; önceki doktorun ataması sonlanır
  ve o doktor hastanın verisini göremez (responsible_doctor.make_responsible).
- Doktor listesi, hastanın takip alanına uygun uzmanlıktakilerle sınırlanır (CR-06);
  "Tüm doktorlar" seçeneği de vardır. Yalnızca aktif doktor hesapları listelenir.
- Talep kabul edilmeden doktor hastanın hiçbir sağlık verisini görmez. Talebin
  listesinde doktora yalnızca ad, yaş, takip alanı ve hastanın notu gösterilir.
- Tüm adımlar AuditLogs'a yazılır (DOCTOR_REQUEST_*); notlar loglanmaz.
"""
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Role, get_current_user, require_role
from app.db.session import get_db
from app.services.audit import log_action
from app.services.responsible_doctor import (
    AREA_SPECIALTIES,
    FOLLOW_UP_AREAS,
    make_responsible,
    specialty_matches,
)

router = APIRouter(prefix="/doctor-requests", tags=["doctor-requests"])

Area = Literal["DIYABET", "HIPERTANSIYON", "KALP", "GENEL"]
RequestStatus = Literal["PENDING", "ACCEPTED", "REJECTED", "CANCELLED"]


# ---------------------------------------------------------------- şemalar
class AreaIn(BaseModel):
    follow_up_area: Area


class RequestCreate(BaseModel):
    doctor_user_id: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=300)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class DoctorChoice(BaseModel):
    doctor_user_id: int
    full_name: str
    specialty: str
    institution: str | None
    matches_area: bool


class AreaOption(BaseModel):
    code: str
    label: str
    specialties: list[str]


class DoctorRequestOut(BaseModel):
    request_id: int
    patient_id: int
    patient_name: str
    patient_age: int
    doctor_user_id: int
    doctor_name: str
    specialty: str | None
    follow_up_area: str | None
    follow_up_area_label: str | None
    patient_note: str | None
    status: RequestStatus
    response_note: str | None
    created_at: datetime
    responded_at: datetime | None


class ResponsibleDoctor(BaseModel):
    doctor_user_id: int
    full_name: str
    specialty: str | None
    institution: str | None
    phone: str | None
    since: date


class ChooseOptions(BaseModel):
    follow_up_area: str | None
    areas: list[AreaOption]
    current_doctor: ResponsibleDoctor | None
    pending_request: DoctorRequestOut | None
    last_answer: DoctorRequestOut | None
    doctors: list[DoctorChoice]


# ---------------------------------------------------------------- yardımcılar
def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _own_patient_id(db: Session, user: CurrentUser) -> int:
    pid = db.execute(text("SELECT patient_id FROM Patients WHERE user_id = :uid"), {"uid": user.user_id}).scalar()
    if pid is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Hasta kaydınız bulunamadı.")
    return pid


def _age(birth: date) -> int:
    t = date.today()
    return t.year - birth.year - ((t.month, t.day) < (birth.month, birth.day))


_SELECT = """
    SELECT dr.request_id, dr.patient_id, pu.full_name AS patient_name, p.birth_date,
           dr.doctor_user_id, du.full_name AS doctor_name, d.specialty,
           dr.follow_up_area, dr.patient_note, dr.status, dr.response_note, dr.created_at, dr.responded_at
    FROM DoctorRequests dr
    JOIN Patients p  ON p.patient_id = dr.patient_id
    JOIN Users pu    ON pu.user_id = p.user_id
    JOIN Users du    ON du.user_id = dr.doctor_user_id
    LEFT JOIN Doctors d ON d.user_id = dr.doctor_user_id
"""


def _out(r) -> DoctorRequestOut:
    return DoctorRequestOut(
        **{k: r[k] for k in ("request_id", "patient_id", "patient_name", "doctor_user_id", "doctor_name",
                             "specialty", "follow_up_area", "patient_note", "status", "response_note",
                             "created_at", "responded_at")},
        patient_age=_age(r["birth_date"]),
        follow_up_area_label=FOLLOW_UP_AREAS.get(r["follow_up_area"]) if r["follow_up_area"] else None,
    )


def _load(db: Session, request_id: int) -> DoctorRequestOut:
    return _out(db.execute(text(_SELECT + " WHERE dr.request_id = :id"), {"id": request_id}).mappings().one())


def _for_doctor(db: Session, request_id: int, doctor: CurrentUser, request: Request):
    row = db.execute(
        text("SELECT request_id, patient_id, doctor_user_id, status FROM DoctorRequests WHERE request_id = :id FOR UPDATE"),
        {"id": request_id},
    ).mappings().first()
    if row is None or row["doctor_user_id"] != doctor.user_id:
        log_action(db, "ACCESS_DENIED", "DENIED", user_id=doctor.user_id, entity_type="DoctorRequests",
                   entity_id=request_id, ip_address=_ip(request),
                   details=f"{request.method} {request.url.path} (talep bu doktora değil)")
        db.commit()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Talep bulunamadı.")
    if row["status"] != "PENDING":
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu talep zaten yanıtlanmış.")
    return row


# ---------------------------------------------------------------- hasta
@router.get("/options", response_model=ChooseOptions)
def choose_options(
    area: Area | None = Query(default=None, description="Verilmezse hastanın kayıtlı takip alanı"),
    all_doctors: bool = Query(default=False, alias="tumu"),
    patient: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    pid = _own_patient_id(db, patient)
    saved = db.execute(text("SELECT follow_up_area FROM Patients WHERE patient_id = :pid"), {"pid": pid}).scalar()
    area = area or saved

    cur = db.execute(
        text(
            """
            SELECT u.user_id AS doctor_user_id, u.full_name, d.specialty, d.institution, u.phone,
                   pa.start_date AS since
            FROM PatientAssignments pa
            JOIN Users u ON u.user_id = pa.assignee_user_id
            LEFT JOIN Doctors d ON d.user_id = u.user_id
            WHERE pa.patient_id = :pid AND pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE'
            ORDER BY pa.start_date DESC, pa.assignment_id DESC LIMIT 1
            """
        ),
        {"pid": pid},
    ).mappings().first()
    pending = db.execute(
        text(_SELECT + " WHERE dr.patient_id = :pid AND dr.status = 'PENDING' ORDER BY dr.request_id DESC LIMIT 1"),
        {"pid": pid},
    ).mappings().first()
    last = db.execute(
        text(_SELECT + " WHERE dr.patient_id = :pid AND dr.status IN ('ACCEPTED', 'REJECTED') "
                       "ORDER BY dr.responded_at DESC, dr.request_id DESC LIMIT 1"),
        {"pid": pid},
    ).mappings().first()

    rows = db.execute(
        text(
            """
            SELECT u.user_id AS doctor_user_id, u.full_name, d.specialty, d.institution
            FROM Doctors d JOIN Users u ON u.user_id = d.user_id
            JOIN Roles r ON r.role_id = u.role_id
            WHERE u.is_active = 1 AND r.role_name = 'DOKTOR'
            ORDER BY u.full_name
            """
        )
    ).mappings().all()
    doctors = [DoctorChoice(**r, matches_area=specialty_matches(area, r["specialty"])) for r in rows]
    if area and not all_doctors:
        doctors = [d for d in doctors if d.matches_area]

    return ChooseOptions(
        follow_up_area=area,
        areas=[AreaOption(code=c, label=label, specialties=AREA_SPECIALTIES[c]) for c, label in FOLLOW_UP_AREAS.items()],
        current_doctor=ResponsibleDoctor(**cur) if cur else None,
        pending_request=_out(pending) if pending else None,
        last_answer=_out(last) if last else None,
        doctors=doctors,
    )


@router.put("/area", status_code=status.HTTP_204_NO_CONTENT)
def set_area(
    body: AreaIn,
    patient: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    pid = _own_patient_id(db, patient)
    db.execute(text("UPDATE Patients SET follow_up_area = :a WHERE patient_id = :pid"),
               {"a": body.follow_up_area, "pid": pid})
    log_action(db, "FOLLOW_UP_AREA_SET", "SUCCESS", user_id=patient.user_id, patient_id=pid,
               entity_type="Patients", entity_id=pid)
    db.commit()


@router.post("", response_model=DoctorRequestOut, status_code=status.HTTP_201_CREATED)
def create_request(
    body: RequestCreate,
    request: Request,
    patient: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    pid = _own_patient_id(db, patient)
    doctor = db.execute(
        text("""SELECT u.user_id, u.is_active, r.role_name FROM Users u
                JOIN Roles r ON r.role_id = u.role_id WHERE u.user_id = :uid"""),
        {"uid": body.doctor_user_id},
    ).mappings().first()
    if doctor is None or doctor["role_name"] != Role.DOKTOR or not doctor["is_active"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Seçilen kişi aktif bir doktor değil.")

    already = db.execute(
        text("""SELECT 1 FROM PatientAssignments WHERE patient_id = :pid AND assignee_user_id = :uid
                AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'"""),
        {"pid": pid, "uid": body.doctor_user_id},
    ).first()
    if already:
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu doktor zaten sizin doktorunuz.")
    pending = db.execute(
        text("SELECT 1 FROM DoctorRequests WHERE patient_id = :pid AND status = 'PENDING' FOR UPDATE"),
        {"pid": pid},
    ).first()
    if pending:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Yanıt bekleyen bir talebiniz var. Yenisi için önce onu geri çekin.")

    area = db.execute(text("SELECT follow_up_area FROM Patients WHERE patient_id = :pid"), {"pid": pid}).scalar()
    note = (body.note or "").strip() or None
    request_id = db.execute(
        text("""INSERT INTO DoctorRequests (patient_id, doctor_user_id, follow_up_area, patient_note)
                VALUES (:pid, :uid, :area, :note)"""),
        {"pid": pid, "uid": body.doctor_user_id, "area": area, "note": note},
    ).lastrowid
    log_action(db, "DOCTOR_REQUEST_CREATED", "SUCCESS", user_id=patient.user_id, patient_id=pid,
               entity_type="DoctorRequests", entity_id=request_id, ip_address=_ip(request),
               details=f"doktor user_id={body.doctor_user_id}")
    db.commit()
    return _load(db, request_id)


@router.post("/{request_id}/cancel", response_model=DoctorRequestOut)
def cancel_request(
    request_id: int,
    request: Request,
    patient: CurrentUser = Depends(require_role(Role.HASTA)),
    db: Session = Depends(get_db),
):
    pid = _own_patient_id(db, patient)
    row = db.execute(
        text("SELECT patient_id, status FROM DoctorRequests WHERE request_id = :id FOR UPDATE"), {"id": request_id},
    ).mappings().first()
    if row is None or row["patient_id"] != pid:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Talep bulunamadı.")
    if row["status"] != "PENDING":
        raise HTTPException(status.HTTP_409_CONFLICT, "Yalnızca yanıt bekleyen talep geri çekilebilir.")
    db.execute(text("UPDATE DoctorRequests SET status = 'CANCELLED', responded_at = UTC_TIMESTAMP() "
                    "WHERE request_id = :id"), {"id": request_id})
    log_action(db, "DOCTOR_REQUEST_CANCELLED", "SUCCESS", user_id=patient.user_id, patient_id=pid,
               entity_type="DoctorRequests", entity_id=request_id, ip_address=_ip(request))
    db.commit()
    return _load(db, request_id)


# ---------------------------------------------------------------- liste (hasta ve doktor)
@router.get("", response_model=list[DoctorRequestOut])
def list_requests(
    status_filter: RequestStatus | None = Query(default=None, alias="status"),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role == Role.DOKTOR:
        where, params = "dr.doctor_user_id = :uid", {"uid": user.user_id}
    elif user.role == Role.HASTA:
        where, params = "dr.patient_id = :pid", {"pid": _own_patient_id(db, user)}
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu işlem için yetkiniz yok.")
    if status_filter:
        where += " AND dr.status = :st"
        params["st"] = status_filter
    rows = db.execute(
        text(_SELECT + f" WHERE {where} ORDER BY dr.status = 'PENDING' DESC, dr.created_at DESC, dr.request_id DESC"),
        params,
    ).mappings().all()
    return [_out(r) for r in rows]


# ---------------------------------------------------------------- doktor
@router.post("/{request_id}/accept", response_model=DoctorRequestOut)
def accept_request(
    request_id: int,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    row = _for_doctor(db, request_id, doctor, request)
    make_responsible(db, row["patient_id"], doctor.user_id, doctor.user_id, ip=_ip(request),
                     reason=f"takip talebi #{request_id} kabul edildi")
    db.execute(text("UPDATE DoctorRequests SET status = 'ACCEPTED', responded_at = UTC_TIMESTAMP() "
                    "WHERE request_id = :id"), {"id": request_id})
    log_action(db, "DOCTOR_REQUEST_ACCEPTED", "SUCCESS", user_id=doctor.user_id, patient_id=row["patient_id"],
               entity_type="DoctorRequests", entity_id=request_id, ip_address=_ip(request))
    db.commit()
    return _load(db, request_id)


@router.post("/{request_id}/reject", response_model=DoctorRequestOut)
def reject_request(
    request_id: int,
    body: RejectIn,
    request: Request,
    doctor: CurrentUser = Depends(require_role(Role.DOKTOR)),
    db: Session = Depends(get_db),
):
    row = _for_doctor(db, request_id, doctor, request)
    db.execute(
        text("UPDATE DoctorRequests SET status = 'REJECTED', response_note = :note, responded_at = UTC_TIMESTAMP() "
             "WHERE request_id = :id"),
        {"note": body.reason.strip(), "id": request_id},
    )
    log_action(db, "DOCTOR_REQUEST_REJECTED", "SUCCESS", user_id=doctor.user_id, patient_id=row["patient_id"],
               entity_type="DoctorRequests", entity_id=request_id, ip_address=_ip(request))
    db.commit()
    return _load(db, request_id)
