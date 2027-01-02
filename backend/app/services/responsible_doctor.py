"""Tek sorumlu doktor (Proje 3, CR-05) ve takip alanına uygun uzmanlıklar (CR-06).

Her hastanın aynı anda tek bir ACTIVE doktor ataması olur; uyarıyı kimin ele alacağı
böylece bellidir. Yeni doktor sorumlu olunca öncekinin ataması sonlandırılır
(ASSIGNMENT_ENDED, "yeni sorumlu doktor") ve eski doktor hastanın verisini göremez.
Hem yöneticinin ataması (assignments.py) hem hastanın takip talebinin doktor
tarafından kabulü (doctor_requests.py) bu fonksiyonu kullanır.
"""
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.audit import log_action

# Hastanın takip alanı -> uygun doktor uzmanlıkları.
# Müşteriyle (Diamond Code) değişiklik tutanağında kararlaştırılan eşleme; klinik bir
# yönlendirme değil, yalnızca listeyi daraltır. Hasta "tüm doktorlar"ı da görebilir.
FOLLOW_UP_AREAS: dict[str, str] = {
    "DIYABET": "Diyabet",
    "HIPERTANSIYON": "Hipertansiyon",
    "KALP": "Kalp hastalığı",
    "GENEL": "Genel takip",
}

AREA_SPECIALTIES: dict[str, list[str]] = {
    "DIYABET": ["Endokrinoloji", "Dahiliye"],
    "HIPERTANSIYON": ["Kardiyoloji", "Dahiliye", "Nefroloji"],
    "KALP": ["Kardiyoloji"],
    "GENEL": ["Dahiliye", "Geriatri", "Aile Hekimliği"],
}

# Doktor kaydında uzmanlık bu listeden seçilmelidir (CR-06); eski serbest metinler de eşleşir.
SPECIALTIES = sorted({s for specs in AREA_SPECIALTIES.values() for s in specs})


def specialty_matches(area: str | None, specialty: str | None) -> bool:
    if not area or not specialty:
        return False
    wanted = {s.casefold() for s in AREA_SPECIALTIES.get(area, [])}
    return specialty.strip().casefold() in wanted


def release_reviews_of_ended_doctor(db: Session, patient_id: int, doctor_user_id: int,
                                    by_user_id: int | None = None, ip: str | None = None,
                                    reason: str = "") -> int:
    """Ataması biten doktorun "ele aldığı" uyarıları boşa çıkarır; çıkarılan uyarı sayısını döner.

    Doktorun ataması bitince (hasta doktor değiştirir, yönetici doktoru askıya alır ya da atamayı
    sonlandırır) o doktorun UNDER_REVIEW durumundaki uyarıları kimsede kalmamalı. Uyarı
    ACKNOWLEDGED'a döner ve reviewed_by/at boşaltılır; yeni sorumlu doktorun panelinde
    "Ele almanızı bekleyen" olarak görünür. Her uyarı için ALERT_REVIEW_RELEASED yazılır.
    Commit çağıranındır. Birden fazla yerden (doktor değişimi, askıya alma) aynı fonksiyon
    çağrılsın diye tek yerde tutulur.
    """
    ids = [r[0] for r in db.execute(
        text("""SELECT alert_id FROM Alerts WHERE patient_id = :pid AND status = 'UNDER_REVIEW'
                AND reviewed_by_user_id = :uid FOR UPDATE"""),
        {"pid": patient_id, "uid": doctor_user_id},
    ).all()]
    for alert_id in ids:
        db.execute(
            text("""UPDATE Alerts SET status = 'ACKNOWLEDGED', reviewed_by_user_id = NULL, reviewed_at = NULL
                    WHERE alert_id = :id"""),
            {"id": alert_id},
        )
        log_action(db, "ALERT_REVIEW_RELEASED", "SUCCESS", user_id=by_user_id, patient_id=patient_id,
                   entity_type="Alerts", entity_id=alert_id, ip_address=ip,
                   details=f"UNDER_REVIEW -> ACKNOWLEDGED; doktor user_id={doctor_user_id} artık sorumlu değil"
                           + (f"; {reason}" if reason else ""))
    return len(ids)


def make_responsible(db: Session, patient_id: int, doctor_user_id: int, granted_by: int,
                     ip: str | None = None, reason: str = "") -> int:
    """Doktoru hastanın tek sorumlu doktoru yapar; assignment_id döner. Commit çağıranındır."""
    previous = db.execute(
        text("""SELECT assignment_id, assignee_user_id FROM PatientAssignments
                WHERE patient_id = :pid AND assignment_type = 'DOCTOR' AND status = 'ACTIVE'
                  AND assignee_user_id <> :uid FOR UPDATE"""),
        {"pid": patient_id, "uid": doctor_user_id},
    ).all()
    for assignment_id, old_doctor in previous:
        db.execute(
            text("UPDATE PatientAssignments SET status = 'ENDED', end_date = UTC_DATE() WHERE assignment_id = :id"),
            {"id": assignment_id},
        )
        log_action(db, "ASSIGNMENT_ENDED", "SUCCESS", user_id=granted_by, patient_id=patient_id,
                   entity_type="PatientAssignments", entity_id=assignment_id, ip_address=ip,
                   details=f"doktor user_id={old_doctor}; yeni sorumlu doktor user_id={doctor_user_id}")
        release_reviews_of_ended_doctor(db, patient_id, old_doctor, by_user_id=granted_by, ip=ip,
                                        reason=f"yeni sorumlu doktor user_id={doctor_user_id}")

    # Aynı gün sonlandırılıp yeniden atanırsa UNIQUE(patient, assignee, type, start_date)
    # çakışır; o durumda bugünkü kayıt yeniden etkinleştirilir.
    today_row = db.execute(
        text("""SELECT assignment_id FROM PatientAssignments WHERE patient_id = :pid
                AND assignee_user_id = :uid AND assignment_type = 'DOCTOR' AND start_date = UTC_DATE()"""),
        {"pid": patient_id, "uid": doctor_user_id},
    ).first()
    if today_row:
        assignment_id = today_row[0]
        db.execute(
            text("""UPDATE PatientAssignments SET status = 'ACTIVE', end_date = NULL,
                    granted_by_user_id = :by WHERE assignment_id = :id"""),
            {"by": granted_by, "id": assignment_id},
        )
    else:
        assignment_id = db.execute(
            text(
                """
                INSERT INTO PatientAssignments
                    (patient_id, assignee_user_id, granted_by_user_id, assignment_type,
                     can_view_readings, can_view_ecg, can_view_labs, can_receive_alerts,
                     can_enter_readings, status, start_date)
                VALUES (:pid, :uid, :by, 'DOCTOR', 1, 1, 1, 1, 0, 'ACTIVE', UTC_DATE())
                """
            ),
            {"pid": patient_id, "uid": doctor_user_id, "by": granted_by},
        ).lastrowid
    log_action(db, "ASSIGNMENT_CREATED", "SUCCESS", user_id=granted_by, patient_id=patient_id,
               entity_type="PatientAssignments", entity_id=assignment_id, ip_address=ip,
               details=f"doktor user_id={doctor_user_id}{'; ' + reason if reason else ''}")
    return assignment_id
