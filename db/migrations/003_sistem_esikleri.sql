-- Proje 3 · CR-10: genel kurallar sistem eşiğidir; kurulumla gelen eşik aktif olur.
-- Var olan veritabanına bir kez uygulanır (şema değişikliği yoktur):
--   mysql -u root -p diamondcode < db/migrations/003_sistem_esikleri.sql
-- Değer müşteriyle kararlaştırılan TEST değeridir (klinik değildir).

SET NAMES utf8mb4;

UPDATE AlertRules
SET approval_status = 'ACTIVE',
    approved_by_user_id = COALESCE(approved_by_user_id, created_by_user_id),
    approved_at = COALESCE(approved_at, UTC_TIMESTAMP()),
    source_reference = COALESCE(source_reference, 'TEST KURALI - klinik değildir')
WHERE patient_id IS NULL AND name = 'TEST - Kan şekeri yüksek eşik' AND version = 1
  AND approval_status IN ('DRAFT', 'CLINICALLY_VALIDATED');
