-- Proje 3 – uyarı akışı (B3/D3). Var olan bir veritabanını günceller;
-- sıfırdan kurulumda gerekmez (db/schema.sql zaten içerir).
--   mysql -u root -p diamondcode < db/migrations/001_uyari_akisi.sql
ALTER TABLE Alerts
  ADD COLUMN resolution_action ENUM('PATIENT_CALLED','MEDICATION_ADJUSTED','APPOINTMENT_GIVEN',
                                    'REFERRED_EMERGENCY','FALSE_ALARM','OTHER',
                                    'READING_VOIDED') NULL AFTER review_note;
-- READING_VOIDED: uyarıyı tetikleyen ölçüm iptal edilince sistem kapatır (CR-12).
-- Bu dosyanın READING_VOIDED'sız eski hâlini çalıştırmış olanlar yalnızca şunu çalıştırır:
--   ALTER TABLE Alerts MODIFY COLUMN resolution_action ENUM('PATIENT_CALLED','MEDICATION_ADJUSTED',
--     'APPOINTMENT_GIVEN','REFERRED_EMERGENCY','FALSE_ALARM','OTHER','READING_VOIDED') NULL;

CREATE TABLE IF NOT EXISTS AlertSeen (
  alert_id  BIGINT NOT NULL,
  user_id   INT NOT NULL,
  seen_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (alert_id, user_id),
  CONSTRAINT fk_as_alert FOREIGN KEY (alert_id) REFERENCES Alerts(alert_id),
  CONSTRAINT fk_as_user  FOREIGN KEY (user_id)  REFERENCES Users(user_id)
) ENGINE=InnoDB;

-- Eski akışta hasta/bakıcı "Gördüm" deyince durum ACKNOWLEDGED olurdu.
-- O kişilerin "gördü" kaydını yeni tabloya taşı.
INSERT IGNORE INTO AlertSeen (alert_id, user_id, seen_at)
  SELECT alert_id, acknowledged_by_user_id, acknowledged_at FROM Alerts
  WHERE acknowledged_by_user_id IS NOT NULL AND acknowledged_at IS NOT NULL;
