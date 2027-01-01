"""Proje 3 şema değişiklikleri (migration 004): geçici şifre ve yakın davet kodu.

CR-07: Users.must_change_password
CR-11: CaregiverInvites — 6 haneli, 24 saat geçerli, tek kullanımlık; izinler varsayılan kapalı.
Kurallar veritabanı kısıtlarıyla da korunur; uygulama hatası olsa bile bozuk kayıt yazılamaz.
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

PATIENT_ID = 1      # seed: hasta@demo.local
CAREGIVER_USER = 4  # seed: bakici@demo.local


def _insert_invite(db, code="482913", hours=24, **extra):
    cols = {"patient_id": PATIENT_ID, "code": code, **extra}
    names = ", ".join(cols)
    params = ", ".join(f":{k}" for k in cols)
    db.execute(
        text(
            f"INSERT INTO CaregiverInvites ({names}, created_at, expires_at) "
            f"VALUES ({params}, UTC_TIMESTAMP(), UTC_TIMESTAMP() + INTERVAL {hours} HOUR)"
        ),
        cols,
    )
    return db.execute(text("SELECT LAST_INSERT_ID()")).scalar()


def _rejected(db, fn):
    """Kısıt ihlali beklenen işlemi savepoint içinde dener; dış işlem bozulmaz."""
    sp = db.begin_nested()
    with pytest.raises(DBAPIError):
        fn()
    sp.rollback()


def test_must_change_password_defaults_to_zero(db):
    rows = db.execute(text("SELECT must_change_password FROM Users")).scalars().all()
    assert rows and all(v == 0 for v in rows)


def test_must_change_password_can_be_set(db):
    db.execute(text("UPDATE Users SET must_change_password = 1 WHERE user_id = 3"))
    assert db.execute(text("SELECT must_change_password FROM Users WHERE user_id = 3")).scalar() == 1


def test_invite_defaults_active_and_all_permissions_off(db):
    invite_id = _insert_invite(db)
    row = db.execute(
        text("SELECT * FROM CaregiverInvites WHERE invite_id = :i"), {"i": invite_id}
    ).mappings().one()
    assert row["status"] == "ACTIVE"
    assert (row["can_view_readings"], row["can_view_labs"],
            row["can_receive_alerts"], row["can_enter_readings"]) == (0, 0, 0, 0)
    assert row["used_at"] is None and row["used_by_user_id"] is None


def test_invite_has_no_ecg_permission(db):
    cols = db.execute(text("SHOW COLUMNS FROM CaregiverInvites")).scalars().all()
    assert "can_view_ecg" not in cols


def test_invite_longer_than_24_hours_rejected(db):
    _rejected(db, lambda: _insert_invite(db, hours=25))


def test_invite_already_expired_rejected(db):
    _rejected(db, lambda: _insert_invite(db, hours=0))


@pytest.mark.parametrize("code", ["12345", "1234567", "12a456", "ABCDEF"])
def test_invite_code_must_be_six_digits(db, code):
    _rejected(db, lambda: _insert_invite(db, code=code))


def test_invite_used_requires_user_and_time(db):
    invite_id = _insert_invite(db)
    _rejected(db, lambda: db.execute(
        text("UPDATE CaregiverInvites SET status = 'USED' WHERE invite_id = :i"), {"i": invite_id}
    ))
    db.execute(
        text("UPDATE CaregiverInvites SET status = 'USED', used_at = UTC_TIMESTAMP(), "
             "used_by_user_id = :u WHERE invite_id = :i"),
        {"u": CAREGIVER_USER, "i": invite_id},
    )
    assert db.execute(
        text("SELECT status FROM CaregiverInvites WHERE invite_id = :i"), {"i": invite_id}
    ).scalar() == "USED"


def test_invite_cannot_have_user_while_active(db):
    _rejected(db, lambda: _insert_invite(db, used_by_user_id=CAREGIVER_USER))


def test_invite_cancel_requires_time(db):
    invite_id = _insert_invite(db)
    _rejected(db, lambda: db.execute(
        text("UPDATE CaregiverInvites SET status = 'CANCELLED' WHERE invite_id = :i"), {"i": invite_id}
    ))
    db.execute(
        text("UPDATE CaregiverInvites SET status = 'CANCELLED', cancelled_at = UTC_TIMESTAMP() "
             "WHERE invite_id = :i"),
        {"i": invite_id},
    )
