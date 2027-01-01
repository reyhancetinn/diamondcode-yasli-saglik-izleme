-- =====================================================================
--  DiamondCode - Örnek (seed) veri  |  MySQL 8  |  DC-02 + DC-11
--  Amaç: çekirdek döngüyü (ölçüm -> kural -> uyarı -> inceleme) ve
--  rol/yetki yapısını DEMO'da gösterebilmek.
--
--  UYARI: Buradaki eşik/kural değerleri KLİNİK DEĞİLDİR, yalnızca test
--  amaçlıdır (SRS ilkesi: eşikler doktor onaylı kuraldan gelir).
--  password_hash alanları "Demo1234!Demo" için üretilmiş GERÇEK bcrypt hash'idir
--  (tüm hesaplar aynı). Üretimde kendi kayıt akışınızla değiştirebilirsiniz.
--
--  DC-11 güncellemesi:
--   - Hiçbir hastaya atanmamış ikinci doktor (doktor2@demo.local) eklendi.
--   - Onay bekleyen örnek bir hesap (is_active = 0) eklendi.
--   - Test kurallarının İKİSİ de DRAFT: kan şekeri >= 250 -> WARNING ve
--     kan şekeri art arda 3 artış -> INFO. Demoda doktor bunları
--     DRAFT -> CLINICALLY_VALIDATED -> ACTIVE akışıyla onaylayıp aktifleştirir
--     (FR-27, BR-13). Seed'de AKTİF kural yoktur; "uyarı oluşma" anı canlı gösterilir.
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

-- Kullanıcılar --------------------------------------------------------
-- Demo1234!Demo için bcrypt hash (tüm hesaplar aynı).
-- user 1-4: aktif demo hesapları. user 5: ikinci (atanmamış) doktor.
-- user 6: onay bekleyen örnek hesap (is_active = 0, FR-01).
INSERT INTO Users (user_id, role_id, email, password_hash, full_name, is_active, mfa_enabled) VALUES
  (1,4,'admin@demo.local',   '$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Sistem Yöneticisi',  1,0),
  (2,2,'doktor@demo.local',  '$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Dr. Demo Hekim',     1,0),
  (3,1,'hasta@demo.local',   '$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Demo Hasta',         1,0),
  (4,3,'bakici@demo.local',  '$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Demo Bakıcı',        1,0),
  (5,2,'doktor2@demo.local', '$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Dr. İkinci Hekim',   1,0),
  (6,1,'bekleyen@demo.local','$2b$12$Ij.YYOEfsNDNKx7.RXC4Oufi2QMjnJTklOAGvl/ofDrz3q9iuUfNa','Onay Bekleyen Hasta',0,0);

-- Profil tabloları ----------------------------------------------------
-- patient 1: aktif demo hastası. patient 2: onay bekleyen hastanın profili
-- (kayıt akışı profili onaydan ÖNCE oluşturur; yönetici hesabı sonra aktifleştirir).
INSERT INTO Patients (patient_id, user_id, birth_date, gender, height_cm, kvkk_consent_at, ai_external_consent) VALUES
  (1, 3, '1948-03-02', 'K', 162.0, '2026-12-01 09:00:00', 0),
  (2, 6, '1951-11-20', 'E', 170.0, '2026-12-10 14:00:00', 0);

-- doctor 1: patient 1'e atanmış. doctor 2 (user 5): HİÇBİR hastaya atanmamış
-- (DC-11: atanmamış doktorun hasta verisine erişememe senaryosu için).
INSERT INTO Doctors (doctor_id, user_id, license_no, specialty, institution) VALUES
  (1, 2, 'DR-0001', 'Dahiliye', 'Demo Hastanesi'),
  (2, 5, 'DR-0002', 'Kardiyoloji', 'Demo Hastanesi');

-- Atamalar (Akış 1 ve 3): doktor 1 atandı, bakıcıya kapsamlı izin verildi.
-- doctor 2 bilinçli olarak atanmadı.
INSERT INTO PatientAssignments
  (assignment_id, patient_id, assignee_user_id, granted_by_user_id, assignment_type,
   can_view_readings, can_view_ecg, can_view_labs, can_receive_alerts, can_enter_readings, status, start_date) VALUES
  (1, 1, 2, 1, 'DOCTOR',   1,1,1,1,0,'ACTIVE','2026-12-02'),   -- yöneticinin atadığı doktor
  (2, 1, 4, 3, 'CAREGIVER',1,0,0,1,1,'ACTIVE','2026-12-02');    -- hastanın yetkilendirdiği bakıcı

-- Sistem eşikleri (Akış 2) -------------------------------------------
-- KLİNİK DEĞİLDİR - değerler müşteriyle kararlaştırılan TEST değerleridir; gerçek
-- kullanımda Diamond Code'un onayladığı klinik eşiklerle değiştirilir.
-- Proje 3 (CR-10): genel kurallar (patient_id boş) sistem eşiğidir; doktorlar değiştiremez.
-- Kurulumdan sonra uyarı çalışsın diye kural 1 ACTIVE gelir (onay + kaynak dolu).
-- Kural 2 (eğilim) DRAFT kalır. Doktor kendi hastasına özel sınırı hasta dosyasından yazar.
INSERT INTO AlertRules
  (rule_id, patient_id, created_by_user_id, name, reading_type, rule_kind,
   condition_params, severity, approval_status, source_reference, version, approved_by_user_id, approved_at) VALUES
  (1, NULL, 2, 'TEST - Kan şekeri yüksek eşik', 'GLUCOSE', 'THRESHOLD',
   JSON_OBJECT('operator','>=','value',250), 'WARNING', 'ACTIVE',
   'TEST KURALI - klinik değildir', 1, 2, UTC_TIMESTAMP()),
  (2, NULL, 2, 'TEST - Kan şekeri art arda artış', 'GLUCOSE', 'TREND',
   JSON_OBJECT('n',3,'direction','increasing'), 'INFO', 'DRAFT',
   'TEST KURALI - klinik değildir', 1, NULL, NULL);

-- Ölçümler (patient 1, hasta kendisi girdi) --------------------------
-- NOT: 260'lık tetikleyici ölçüm ve örnek Alerts kaydı BİLİNÇLİ olarak
-- eklenmedi. Demoda önce doktor kuralı aktifleştirir, sonra 260 CANLI girilir;
-- kural motoru uyarıyı o an üretir. (Seed'de açık uyarı olursa BR-18 gereği
-- motor yeni uyarı açmaz, yalnızca sayacı artırır; "uyarı oluştu" anı gösterilemez.)
-- Tarihler seed yüklendiği ana göredir: demo günü 7 günlük grafikte görünürler.
INSERT INTO HealthReadings
  (reading_id, patient_id, entered_by_user_id, reading_type, value_primary, unit, measured_at, source, context_tag, status) VALUES
  (1, 1, 3, 'GLUCOSE', 110.00, 'mg/dL', UTC_TIMESTAMP() - INTERVAL 3 DAY, 'MANUAL', 'aclik', 'ACTIVE'),
  (2, 1, 3, 'GLUCOSE', 180.00, 'mg/dL', UTC_TIMESTAMP() - INTERVAL 2 DAY, 'MANUAL', 'aclik', 'ACTIVE');

-- Örnek tansiyon ölçümü (yapısal: sistolik>diyastolik) ---------------
INSERT INTO HealthReadings
  (reading_id, patient_id, entered_by_user_id, reading_type, value_primary, value_secondary, unit, measured_at, source, status) VALUES
  (3, 1, 3, 'BP', 134.00, 86.00, 'mmHg', UTC_TIMESTAMP() - INTERVAL 1 DAY, 'MANUAL', 'ACTIVE');

-- Denetim günlüğü örneği ---------------------------------------------
INSERT INTO AuditLogs (user_id, patient_id, action_type, entity_type, entity_id, outcome, details) VALUES
  (3, 1, 'READING_CREATE', 'HealthReadings', 2, 'SUCCESS', 'Ölçüm eklendi (demo seed)');
