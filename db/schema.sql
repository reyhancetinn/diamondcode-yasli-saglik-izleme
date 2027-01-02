-- =====================================================================
--  DiamondCode - Akıllı Yaşlı Sağlığı İzleme ve Erken Uyarı Sistemi
--  Veritabanı şeması  |  MySQL 8  |  DC-02 (veritabanı)
--  Geliştirici: TreadLine  ·  Müşteri (SRS sahibi): Diamond Code
--
--  Not: SRS Bölüm 7'deki 12 tablo birebir korunmuştur. SRS'te öneri [Ö]
--  olarak geçen PostgreSQL yerine MySQL 8 kullanılır; veri modeli aynıdır.
--  Tüm zaman alanları UTC saklanır (BR-05), kullanıcıya Europe/Istanbul gösterilir.
--  ENUM ve CHECK kısıtları MySQL 8.0.16+ ile desteklenir.
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

CREATE DATABASE IF NOT EXISTS diamondcode
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE diamondcode;

-- Yeniden çalıştırılabilir olması için (geliştirme ortamı) ters sırada düşür:
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS AuditLogs, Reports, AlertSeen, Alerts, AlertRules, LaboratoryResults,
  ECGRecords, HealthReadings, PatientAssignments, Doctors, Patients, Users, Roles;
SET FOREIGN_KEY_CHECKS = 1;

-- 1) Roles ------------------------------------------------------------
CREATE TABLE Roles (
  role_id     INT AUTO_INCREMENT PRIMARY KEY,
  role_name   VARCHAR(30)  NOT NULL UNIQUE,      -- HASTA, DOKTOR, BAKICI, YONETICI
  description VARCHAR(200) NULL
) ENGINE=InnoDB;

-- 2) Users ------------------------------------------------------------
CREATE TABLE Users (
  user_id            INT AUTO_INCREMENT PRIMARY KEY,
  role_id            INT NOT NULL,
  email              VARCHAR(150) NOT NULL UNIQUE,
  password_hash      VARCHAR(255) NOT NULL,       -- tuzlu+yavaş özet (bcrypt/argon2); düz şifre saklanmaz
  full_name          VARCHAR(120) NOT NULL,
  phone              VARCHAR(20)  NULL,
  is_active          TINYINT(1)   NOT NULL DEFAULT 0,  -- yönetici onayı sonrası 1 (FR-01)
  mfa_enabled        TINYINT(1)   NOT NULL DEFAULT 0,  -- MVP'de kapalı; doktor/yönetici için ileride 1
  failed_login_count INT          NOT NULL DEFAULT 0,  -- kilitleme sayacı (FR-02)
  locked_until       DATETIME     NULL,
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_login_at      DATETIME     NULL,
  -- Proje 3 (CR-07): yönetici geçici şifre verince 1 olur; kullanıcı ilk girişte şifresini değiştirir.
  must_change_password TINYINT(1) NOT NULL DEFAULT 0,
  CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES Roles(role_id)
) ENGINE=InnoDB;

-- 3) Patients (Users ile 1-1) ----------------------------------------
CREATE TABLE Patients (
  patient_id              INT AUTO_INCREMENT PRIMARY KEY,
  user_id                 INT NOT NULL UNIQUE,
  identity_no_enc         VARBINARY(256) NULL,     -- uygulama düzeyinde şifreli (opsiyonel)
  birth_date              DATE NOT NULL,
  gender                  VARCHAR(10) NULL,
  height_cm               DECIMAL(5,1) NOT NULL,   -- BMI türetimi için (FR-21)
  emergency_contact_name  VARCHAR(120) NULL,
  emergency_contact_phone VARCHAR(20)  NULL,
  kvkk_consent_at         DATETIME NOT NULL,
  ai_external_consent     TINYINT(1) NOT NULL DEFAULT 0,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_patients_user FOREIGN KEY (user_id) REFERENCES Users(user_id),
  CONSTRAINT chk_patients_height CHECK (height_cm BETWEEN 100 AND 230)
) ENGINE=InnoDB;

-- 4) Doctors (Users ile 1-1) -----------------------------------------
CREATE TABLE Doctors (
  doctor_id   INT AUTO_INCREMENT PRIMARY KEY,
  user_id     INT NOT NULL UNIQUE,
  license_no  VARCHAR(30) NOT NULL UNIQUE,
  specialty   VARCHAR(80) NOT NULL,
  institution VARCHAR(120) NULL,
  CONSTRAINT fk_doctors_user FOREIGN KEY (user_id) REFERENCES Users(user_id)
) ENGINE=InnoDB;

-- Proje 3 (CR-11): hasta yakınını 6 haneli davet koduyla ekler.
-- Kod 24 saat geçerli ve tek kullanımlıktır; hasta süresi dolmadan iptal edebilir.
-- İzinleri kodu oluştururken hasta seçer; hepsi varsayılan olarak kapalıdır.
-- EKG izni yoktur (CR-11). Kod kullanılınca PatientAssignments'a CAREGIVER ataması yazılır.
DROP TABLE IF EXISTS CaregiverInvites;  -- başka tablo buna bağlı değil; yeniden kurulumda silinir
CREATE TABLE CaregiverInvites (
  invite_id          INT AUTO_INCREMENT PRIMARY KEY,
  patient_id         INT NOT NULL,
  code               CHAR(6) NOT NULL,                 -- 6 haneli sayı
  can_view_readings  TINYINT(1) NOT NULL DEFAULT 0,
  can_view_labs      TINYINT(1) NOT NULL DEFAULT 0,
  can_receive_alerts TINYINT(1) NOT NULL DEFAULT 0,
  can_enter_readings TINYINT(1) NOT NULL DEFAULT 0,
  status             ENUM('ACTIVE','USED','CANCELLED') NOT NULL DEFAULT 'ACTIVE',  -- süresi dolan: expires_at geçmiş ACTIVE
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at         DATETIME NOT NULL,
  used_at            DATETIME NULL,
  used_by_user_id    INT NULL,                         -- kodu kullanan yakın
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

-- 5) PatientAssignments (Hasta <-> Doktor/Bakıcı M:N + bakıcı izinleri)
CREATE TABLE PatientAssignments (
  assignment_id      INT AUTO_INCREMENT PRIMARY KEY,
  patient_id         INT NOT NULL,
  assignee_user_id   INT NOT NULL,     -- atanan doktor veya bakıcı
  granted_by_user_id INT NOT NULL,     -- atamayı/izni veren (yönetici ya da hasta)
  assignment_type    ENUM('DOCTOR','CAREGIVER') NOT NULL,
  can_view_readings  TINYINT(1) NOT NULL DEFAULT 0,
  can_view_ecg       TINYINT(1) NOT NULL DEFAULT 0,
  can_view_labs      TINYINT(1) NOT NULL DEFAULT 0,
  can_receive_alerts TINYINT(1) NOT NULL DEFAULT 0,
  can_enter_readings TINYINT(1) NOT NULL DEFAULT 0,
  status             ENUM('ACTIVE','ENDED') NOT NULL DEFAULT 'ACTIVE',
  start_date         DATE NOT NULL,
  end_date           DATE NULL,
  CONSTRAINT fk_pa_patient  FOREIGN KEY (patient_id)         REFERENCES Patients(patient_id),
  CONSTRAINT fk_pa_assignee FOREIGN KEY (assignee_user_id)   REFERENCES Users(user_id),
  CONSTRAINT fk_pa_granted  FOREIGN KEY (granted_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT uq_pa UNIQUE (patient_id, assignee_user_id, assignment_type, start_date),
  CONSTRAINT chk_pa_dates CHECK (end_date IS NULL OR end_date >= start_date)
) ENGINE=InnoDB;

-- 6) HealthReadings (altı ölçüm türü tek tabloda) --------------------
CREATE TABLE HealthReadings (
  reading_id         BIGINT AUTO_INCREMENT PRIMARY KEY,
  patient_id         INT NOT NULL,
  entered_by_user_id INT NOT NULL,
  related_reading_id BIGINT NULL,     -- ör. SpO2 ile eşlik eden nabız
  reading_type       ENUM('GLUCOSE','BP','HEART_RATE','SPO2','TEMPERATURE','WEIGHT') NOT NULL,
  value_primary      DECIMAL(7,2) NOT NULL,   -- BP için sistolik
  value_secondary    DECIMAL(7,2) NULL,       -- yalnızca BP için diyastolik
  unit               VARCHAR(15) NOT NULL,    -- mg/dL, mmHg, bpm, %, °C, kg
  measured_at        DATETIME NOT NULL,       -- UTC
  recorded_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  source             ENUM('MANUAL','DEVICE','IMPORT') NOT NULL DEFAULT 'MANUAL',
  device_identifier  VARCHAR(60) NULL,        -- DEVICE/IMPORT için zorunlu (uygulama kuralı)
  context_tag        VARCHAR(30) NULL,        -- ör. açlık/tokluk
  status             ENUM('ACTIVE','VOIDED') NOT NULL DEFAULT 'ACTIVE',
  void_reason        VARCHAR(200) NULL,
  CONSTRAINT fk_hr_patient FOREIGN KEY (patient_id)         REFERENCES Patients(patient_id),
  CONSTRAINT fk_hr_user    FOREIGN KEY (entered_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT fk_hr_related FOREIGN KEY (related_reading_id) REFERENCES HealthReadings(reading_id),
  -- Mükerrer denetimi (FR-18): device_identifier NULL olduğunda da çalışması için
  -- COALESCE ile fonksiyonel benzersiz anahtar (MySQL 8.0.13+).
  CONSTRAINT uq_hr UNIQUE (patient_id, reading_type, measured_at, source, (COALESCE(device_identifier,''))),
  CONSTRAINT chk_hr_bp CHECK (
    (reading_type = 'BP' AND value_secondary IS NOT NULL AND value_primary > value_secondary)
    OR (reading_type <> 'BP' AND value_secondary IS NULL)
  ),
  CONSTRAINT chk_hr_void   CHECK (status <> 'VOIDED' OR void_reason IS NOT NULL),        -- FR-20
  CONSTRAINT chk_hr_device CHECK (source = 'MANUAL' OR device_identifier IS NOT NULL)    -- BR-10
) ENGINE=InnoDB;
CREATE INDEX idx_hr_patient_type_time ON HealthReadings (patient_id, reading_type, measured_at);
-- Dönem bazlı geçmiş ve panelde son ölçüm için (NFR-12; yük testinde eklendi)
CREATE INDEX idx_hr_patient_time ON HealthReadings (patient_id, measured_at);

-- 7) ECGRecords (MVP'de ertelendi; model korundu) --------------------
CREATE TABLE ECGRecords (
  ecg_id              BIGINT AUTO_INCREMENT PRIMARY KEY,
  patient_id          INT NOT NULL,
  uploaded_by_user_id INT NOT NULL,
  reviewed_by_user_id INT NULL,
  recorded_at         DATETIME NOT NULL,
  duration_seconds    INT NULL,
  source              ENUM('MANUAL','DEVICE','IMPORT') NOT NULL DEFAULT 'MANUAL',
  device_identifier   VARCHAR(60) NULL,
  file_reference      VARCHAR(300) NOT NULL,   -- dosya veritabanı dışında saklanır
  file_format         VARCHAR(10) NOT NULL,
  file_checksum       CHAR(64) NOT NULL,       -- SHA-256
  review_status       ENUM('PENDING','REVIEWED') NOT NULL DEFAULT 'PENDING',
  reviewed_at         DATETIME NULL,
  interpretation_note TEXT NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ecg_patient FOREIGN KEY (patient_id)          REFERENCES Patients(patient_id),
  CONSTRAINT fk_ecg_up      FOREIGN KEY (uploaded_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT fk_ecg_rev     FOREIGN KEY (reviewed_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT chk_ecg_review CHECK (
    review_status <> 'REVIEWED'
    OR (reviewed_by_user_id IS NOT NULL AND reviewed_at IS NOT NULL AND interpretation_note IS NOT NULL)
  )
) ENGINE=InnoDB;

-- 8) LaboratoryResults (MVP'de ertelendi; model korundu) -------------
CREATE TABLE LaboratoryResults (
  lab_id              BIGINT AUTO_INCREMENT PRIMARY KEY,
  patient_id          INT NOT NULL,
  entered_by_user_id  INT NOT NULL,
  reviewed_by_user_id INT NULL,
  test_name           VARCHAR(60) NOT NULL,
  result_value        DECIMAL(10,3) NOT NULL,
  unit                VARCHAR(20) NOT NULL,
  collected_at        DATE NOT NULL,
  source              VARCHAR(120) NOT NULL,
  ref_range_low       DECIMAL(10,3) NULL,
  ref_range_high      DECIMAL(10,3) NULL,
  doctor_comment      TEXT NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_lab_patient FOREIGN KEY (patient_id)          REFERENCES Patients(patient_id),
  CONSTRAINT fk_lab_user    FOREIGN KEY (entered_by_user_id)  REFERENCES Users(user_id),
  CONSTRAINT fk_lab_rev     FOREIGN KEY (reviewed_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT chk_lab_range  CHECK (ref_range_low IS NULL OR ref_range_high IS NULL OR ref_range_low <= ref_range_high)
) ENGINE=InnoDB;
CREATE INDEX idx_lab_patient_test ON LaboratoryResults (patient_id, test_name, collected_at);

-- 9) AlertRules (deterministik, sürümlü, onaylı) ---------------------
CREATE TABLE AlertRules (
  rule_id             INT AUTO_INCREMENT PRIMARY KEY,
  patient_id          INT NULL,          -- NULL = sistem geneli; dolu = hasta özel (BR-17)
  created_by_user_id  INT NOT NULL,
  approved_by_user_id INT NULL,
  name                VARCHAR(100) NOT NULL,
  reading_type        ENUM('GLUCOSE','BP','HEART_RATE','SPO2','TEMPERATURE','WEIGHT') NOT NULL,
  rule_kind           ENUM('THRESHOLD','TREND','RATE_OF_CHANGE','MISSING_DATA','REPEATED_PATTERN') NOT NULL,
  condition_params    JSON NOT NULL,     -- {"operator":">=","value":250} / {"n":3,"direction":"increasing"} ...
  severity            ENUM('INFO','WARNING','URGENT') NOT NULL,
  approval_status     ENUM('DRAFT','CLINICALLY_VALIDATED','ACTIVE','RETIRED') NOT NULL DEFAULT 'DRAFT',
  source_reference    VARCHAR(300) NULL, -- ACTIVE için zorunlu
  version             INT NOT NULL DEFAULT 1,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  approved_at         DATETIME NULL,
  CONSTRAINT fk_ar_patient  FOREIGN KEY (patient_id)          REFERENCES Patients(patient_id),
  CONSTRAINT fk_ar_created  FOREIGN KEY (created_by_user_id)  REFERENCES Users(user_id),
  CONSTRAINT fk_ar_approved FOREIGN KEY (approved_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT uq_ar UNIQUE (patient_id, name, version),
  CONSTRAINT chk_ar_approval CHECK (
    approval_status NOT IN ('CLINICALLY_VALIDATED','ACTIVE')
    OR (approved_by_user_id IS NOT NULL AND source_reference IS NOT NULL)
  )
) ENGINE=InnoDB;

-- 10) Alerts (üretilen uyarılar + yaşam döngüsü + bildirim) ----------
CREATE TABLE Alerts (
  alert_id                BIGINT AUTO_INCREMENT PRIMARY KEY,
  patient_id              INT NOT NULL,
  rule_id                 INT NOT NULL,
  triggering_reading_id   BIGINT NULL,     -- MISSING_DATA için NULL
  evidence_reading_ids    JSON NULL,       -- TREND/RATE/PATTERN kanıt ölçüm kimlikleri; FK değildir (BR-14)
  acknowledged_by_user_id INT NULL,
  reviewed_by_user_id     INT NULL,
  rule_version            INT NOT NULL,    -- üretim anındaki sürüm (bilinçli yineleme)
  severity                ENUM('INFO','WARNING','URGENT') NOT NULL,
  status                  ENUM('NEW','NOTIFIED','ACKNOWLEDGED','UNDER_REVIEW','RESOLVED') NOT NULL DEFAULT 'NEW',
  message                 VARCHAR(500) NOT NULL,
  window_start            DATETIME NOT NULL,
  window_end              DATETIME NOT NULL,
  occurrence_count        INT NOT NULL DEFAULT 1,
  last_occurrence_at      DATETIME NOT NULL,
  escalation_level        INT NOT NULL DEFAULT 0,
  generated_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  notification_status     ENUM('PENDING','SENT','FAILED') NOT NULL DEFAULT 'PENDING',
  notified_at             DATETIME NULL,
  acknowledged_at         DATETIME NULL,
  reviewed_at             DATETIME NULL,
  review_note             TEXT NULL,
  -- Proje 3 (B3/D3): doktorun kapatırken seçtiği aksiyon
  resolution_action       ENUM('PATIENT_CALLED','MEDICATION_ADJUSTED','APPOINTMENT_GIVEN',
                               'REFERRED_EMERGENCY','FALSE_ALARM','OTHER',
                               'READING_VOIDED') NULL,  -- READING_VOIDED: tetikleyen ölçüm iptal edildi (sistem kapatır, CR-12)
  CONSTRAINT fk_al_patient FOREIGN KEY (patient_id)              REFERENCES Patients(patient_id),
  CONSTRAINT fk_al_rule    FOREIGN KEY (rule_id)                 REFERENCES AlertRules(rule_id),
  CONSTRAINT fk_al_trig    FOREIGN KEY (triggering_reading_id)   REFERENCES HealthReadings(reading_id),
  CONSTRAINT fk_al_ack     FOREIGN KEY (acknowledged_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT fk_al_rev     FOREIGN KEY (reviewed_by_user_id)     REFERENCES Users(user_id),
  CONSTRAINT chk_al_resolved CHECK (status <> 'RESOLVED' OR reviewed_by_user_id IS NOT NULL)  -- SRS 7.2.10
  -- BR-18: aynı hasta+kural için en fazla bir aktif (RESOLVED olmayan) uyarı -> uygulama katmanında denetlenir.
) ENGINE=InnoDB;
CREATE INDEX idx_al_patient_status ON Alerts (patient_id, status);

-- Proje 3 (B3/D3): "Gördüm" kişiye göre tutulur. Hasta veya bakıcının "Gördüm"ü
-- uyarının durumunu değiştirmez; doktorun listesinde uyarı "işlem bekliyor" kalır.
CREATE TABLE AlertSeen (
  alert_id  BIGINT NOT NULL,
  user_id   INT NOT NULL,
  seen_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (alert_id, user_id),
  CONSTRAINT fk_as_alert FOREIGN KEY (alert_id) REFERENCES Alerts(alert_id),
  CONSTRAINT fk_as_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)
) ENGINE=InnoDB;

-- 11) Reports (MVP'de temel; AI_SUMMARY ertelendi) ------------------
CREATE TABLE Reports (
  report_id           BIGINT AUTO_INCREMENT PRIMARY KEY,
  patient_id          INT NOT NULL,
  generated_by_user_id INT NOT NULL,
  report_type         ENUM('PERIODIC_SUMMARY','ALERT_HISTORY','LAB_COMPARISON','AI_SUMMARY') NOT NULL,
  period_start        DATE NOT NULL,
  period_end          DATE NOT NULL,
  generation_method   ENUM('SYSTEM','AI_ASSISTED') NOT NULL,
  source_record_count INT NOT NULL,
  ai_provider_label   VARCHAR(60) NULL,  -- AI_ASSISTED için zorunlu
  file_reference      VARCHAR(300) NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_rep_patient FOREIGN KEY (patient_id)           REFERENCES Patients(patient_id),
  CONSTRAINT fk_rep_user    FOREIGN KEY (generated_by_user_id) REFERENCES Users(user_id),
  CONSTRAINT chk_rep_period CHECK (period_end >= period_start),
  CONSTRAINT chk_rep_ai     CHECK (generation_method <> 'AI_ASSISTED' OR ai_provider_label IS NOT NULL)
) ENGINE=InnoDB;

-- 12) AuditLogs (salt-ekleme kaydı) ---------------------------------
CREATE TABLE AuditLogs (
  log_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
  user_id     INT NULL,      -- sistem olayında NULL
  patient_id  INT NULL,
  action_type VARCHAR(50) NOT NULL,   -- LOGIN, READING_CREATE, ALERT_REVIEW, AI_QUERY ...
  entity_type VARCHAR(40) NULL,
  entity_id   BIGINT NULL,
  outcome     ENUM('SUCCESS','DENIED','FAILURE') NOT NULL,
  ip_address  VARCHAR(45) NULL,
  details     VARCHAR(500) NULL,     -- sağlık verisi İÇERMEZ
  occurred_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_au_user    FOREIGN KEY (user_id)    REFERENCES Users(user_id),
  CONSTRAINT fk_au_patient FOREIGN KEY (patient_id) REFERENCES Patients(patient_id)
) ENGINE=InnoDB;
CREATE INDEX idx_au_patient_time ON AuditLogs (patient_id, occurred_at);
CREATE INDEX idx_au_user_time    ON AuditLogs (user_id, occurred_at);

-- =====================================================================
--  Salt-ekleme (append-only) güvencesi (FR-53 / BR-31)
--  AuditLogs satırları güncellenemez ve silinemez: veritabanı her girişimi
--  hata ile reddeder (uygulama kodundan da, Workbench'ten de).
--  Tek ifadelik tetikleyici olduğu için DELIMITER gerekmez.
--  Ek olarak üretimde uygulama kullanıcısına AuditLogs için UPDATE/DELETE
--  yetkisi verilmez:
--    REVOKE UPDATE, DELETE ON diamondcode.AuditLogs FROM 'diamondcode_app'@'%';
-- =====================================================================
CREATE TRIGGER trg_auditlogs_no_update BEFORE UPDATE ON AuditLogs
  FOR EACH ROW SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'AuditLogs salt eklemelidir: kayit guncellenemez (FR-53).';

CREATE TRIGGER trg_auditlogs_no_delete BEFORE DELETE ON AuditLogs
  FOR EACH ROW SIGNAL SQLSTATE '45000'
  SET MESSAGE_TEXT = 'AuditLogs salt eklemelidir: kayit silinemez (FR-53).';
