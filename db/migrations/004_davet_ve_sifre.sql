-- Proje 3 · CR-07, CR-11, CR-06: geçici şifre, yakın davet kodu, uzmanlık listesi.
-- Var olan veritabanına bir kez uygulanır (001–003'ten sonra):
--   mysql -u root -p --default-character-set=utf8mb4 diamondcode < db/migrations/004_davet_ve_sifre.sql
-- Yeni kurulumda gerekmez (db/schema.sql bu değişiklikleri içerir).

SET NAMES utf8mb4;

-- CR-07: yönetici geçici şifre verince kullanıcı ilk girişte şifresini değiştirir.
ALTER TABLE Users
  ADD COLUMN must_change_password TINYINT(1) NOT NULL DEFAULT 0 AFTER last_login_at;

-- CR-11: 6 haneli, 24 saat geçerli, tek kullanımlık davet kodu; izinler varsayılan kapalı.
CREATE TABLE IF NOT EXISTS CaregiverInvites (
  invite_id          INT AUTO_INCREMENT PRIMARY KEY,
  patient_id         INT NOT NULL,
  code               CHAR(6) NOT NULL,
  can_view_readings  TINYINT(1) NOT NULL DEFAULT 0,
  can_view_labs      TINYINT(1) NOT NULL DEFAULT 0,
  can_receive_alerts TINYINT(1) NOT NULL DEFAULT 0,
  can_enter_readings TINYINT(1) NOT NULL DEFAULT 0,
  status             ENUM('ACTIVE','USED','CANCELLED') NOT NULL DEFAULT 'ACTIVE',
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at         DATETIME NOT NULL,
  used_at            DATETIME NULL,
  used_by_user_id    INT NULL,
  cancelled_at       DATETIME NULL,
  CONSTRAINT fk_ci_patient FOREIGN KEY (patient_id)      REFERENCES Patients(patient_id),
  CONSTRAINT fk_ci_user    FOREIGN KEY (used_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT chk_ci_code   CHECK (code REGEXP '^[0-9]{6}$'),
  CONSTRAINT chk_ci_expiry CHECK (expires_at > created_at AND expires_at <= created_at + INTERVAL 24 HOUR),
  CONSTRAINT chk_ci_used   CHECK ((status = 'USED') = (used_at IS NOT NULL) AND (used_at IS NULL) = (used_by_user_id IS NULL)),
  CONSTRAINT chk_ci_cancel CHECK ((status = 'CANCELLED') = (cancelled_at IS NOT NULL)),
  INDEX idx_ci_code_status (code, status),
  INDEX idx_ci_patient_status (patient_id, status)
) ENGINE=InnoDB;

-- CR-06: serbest metinle yazılmış uzmanlıkları hazır listedeki yazıma çevir
-- (liste: backend/app/services/responsible_doctor.py · SPECIALTIES).
UPDATE Doctors SET specialty = 'Dahiliye'        WHERE LOWER(TRIM(specialty)) IN ('dahiliye','iç hastalıkları','ic hastaliklari');
UPDATE Doctors SET specialty = 'Kardiyoloji'     WHERE LOWER(TRIM(specialty)) IN ('kardiyoloji','kardiyolog');
UPDATE Doctors SET specialty = 'Endokrinoloji'   WHERE LOWER(TRIM(specialty)) IN ('endokrinoloji','endokrin');
UPDATE Doctors SET specialty = 'Nefroloji'       WHERE LOWER(TRIM(specialty)) IN ('nefroloji');
UPDATE Doctors SET specialty = 'Geriatri'        WHERE LOWER(TRIM(specialty)) IN ('geriatri');
UPDATE Doctors SET specialty = 'Aile Hekimliği'  WHERE LOWER(TRIM(specialty)) IN ('aile hekimliği','aile hekimligi','aile hekimi');
