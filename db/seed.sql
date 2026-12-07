-- =====================================================================
--  DiamondCode - Örnek (seed) veri  |  MySQL 8  |  DC-02
--  Amaç: çekirdek döngüyü (ölçüm -> kural -> uyarı -> inceleme) ve
--  rol/yetki yapısını DEMO'da gösterebilmek.
--
--  UYARI: Buradaki eşik/kural değerleri KLİNİK DEĞİLDİR, yalnızca test
--  amaçlıdır (SRS ilkesi: eşikler doktor onaylı kuraldan gelir).
--  password_hash alanları "Demo1234!" için üretilmiş GERÇEK bcrypt hash'idir
--  (dört hesap da aynı). Üretimde kendi kayıt akışınızla değiştirebilirsiniz.
-- =====================================================================
SET NAMES utf8mb4;
USE diamondcode;
SET time_zone = '+00:00';

-- Roller --------------------------------------------------------------
INSERT INTO Roles (role_id, role_name, description) VALUES
  (1,'HASTA',   'Kendi sağlık kayıtlarına erişen kullanıcı'),
  (2,'DOKTOR',  'Atanmış hastaları izleyen hekim'),
  (3,'BAKICI',  'Hastanın yetkilendirdiği yakın/bakıcı'),
  (4,'YONETICI','Hesap/rol/atama/yapılandırma yöneticisi');

-- Demo1234! için bcrypt hash (dört hesap da aynı):
INSERT INTO Users (user_id, role_id, email, password_hash, full_name, is_active, mfa_enabled) VALUES
  (1,4,'admin@demo.local',  '$2b$12$TaSk4nIITzzhAIJr5v.CNusud0h4TFALye8DcwpVKExwk38U2hB92','Sistem Yöneticisi',1,0),
  (2,2,'doktor@demo.local', '$2b$12$TaSk4nIITzzhAIJr5v.CNusud0h4TFALye8DcwpVKExwk38U2hB92','Dr. Demo Hekim',   1,0),
  (3,1,'hasta@demo.local',  '$2b$12$TaSk4nIITzzhAIJr5v.CNusud0h4TFALye8DcwpVKExwk38U2hB92','Demo Hasta',       1,0),
  (4,3,'bakici@demo.local', '$2b$12$TaSk4nIITzzhAIJr5v.CNusud0h4TFALye8DcwpVKExwk38U2hB92','Demo Bakıcı',      1,0);

-- Profil tabloları ----------------------------------------------------
INSERT INTO Patients (patient_id, user_id, birth_date, gender, height_cm, kvkk_consent_at, ai_external_consent) VALUES
  (1, 3, '1948-03-02', 'K', 162.0, '2026-12-01 09:00:00', 0);

INSERT INTO Doctors (doctor_id, user_id, license_no, specialty, institution) VALUES
  (1, 2, 'DR-0001', 'Dahiliye', 'Demo Hastanesi');

-- Atamalar (Akış 1 ve 3): doktor atandı, bakıcıya kapsamlı izin verildi
INSERT INTO PatientAssignments
  (assignment_id, patient_id, assignee_user_id, granted_by_user_id, assignment_type,
   can_view_readings, can_view_ecg, can_view_labs, can_receive_alerts, can_enter_readings, status, start_date) VALUES
  (1, 1, 2, 1, 'DOCTOR',   1,1,1,1,0,'ACTIVE','2026-12-02'),   -- yöneticinin atadığı doktor
  (2, 1, 4, 3, 'CAREGIVER',1,0,0,1,1,'ACTIVE','2026-12-02');    -- hastanın yetkilendirdiği bakıcı

-- Test kuralları (Akış 2) --------------------------------------------
-- KLİNİK DEĞİLDİR - yalnızca demo. AKTİF kural: kan şekeri >= 250 -> WARNING
INSERT INTO AlertRules
  (rule_id, patient_id, created_by_user_id, approved_by_user_id, name, reading_type, rule_kind,
   condition_params, severity, approval_status, source_reference, version, approved_at) VALUES
  (1, NULL, 2, 2, 'TEST - Kan şekeri yüksek eşik', 'GLUCOSE', 'THRESHOLD',
   JSON_OBJECT('operator','>=','value',250), 'WARNING', 'ACTIVE',
   'TEST KURALI - klinik değildir (demo)', 1, '2026-12-02 10:00:00');

-- Taslak kural (lifecycle örneği, tetiklemez): tansiyon artış trendi
INSERT INTO AlertRules
  (rule_id, patient_id, created_by_user_id, name, reading_type, rule_kind,
   condition_params, severity, approval_status, version) VALUES
  (2, NULL, 2, 'TEST - Tansiyon artış trendi', 'BP', 'TREND',
   JSON_OBJECT('n',3,'direction','increasing'), 'INFO', 'DRAFT', 1);

-- Ölçümler (patient 1, hasta kendisi girdi) --------------------------
-- NOT: 260'lık tetikleyici ölçüm ve örnek Alerts kaydı BİLİNÇLİ olarak
-- eklenmedi. Demoda 260 CANLI girilecek, kural motoru uyarıyı o an üretecek.
-- (Seed'de zaten açık uyarı olursa BR-18 gereği motor yeni uyarı açmaz,
--  yalnızca sayacı artırır; o zaman "uyarı oluştu" anı demoda gösterilemez.)
INSERT INTO HealthReadings
  (reading_id, patient_id, entered_by_user_id, reading_type, value_primary, unit, measured_at, source, context_tag, status) VALUES
  (1, 1, 3, 'GLUCOSE', 110.00, 'mg/dL', '2026-12-04 07:30:00', 'MANUAL', 'aclik', 'ACTIVE'),
  (2, 1, 3, 'GLUCOSE', 180.00, 'mg/dL', '2026-12-05 07:30:00', 'MANUAL', 'aclik', 'ACTIVE');

-- Örnek tansiyon ölçümü (yapısal: sistolik>diyastolik) ---------------
INSERT INTO HealthReadings
  (reading_id, patient_id, entered_by_user_id, reading_type, value_primary, value_secondary, unit, measured_at, source, status) VALUES
  (3, 1, 3, 'BP', 134.00, 86.00, 'mmHg', '2026-12-06 08:00:00', 'MANUAL', 'ACTIVE');

-- Denetim günlüğü örneği ---------------------------------------------
INSERT INTO AuditLogs (user_id, patient_id, action_type, entity_type, entity_id, outcome, details) VALUES
  (3, 1, 'READING_CREATE', 'HealthReadings', 2, 'SUCCESS', 'Ölçüm eklendi (demo seed)');
