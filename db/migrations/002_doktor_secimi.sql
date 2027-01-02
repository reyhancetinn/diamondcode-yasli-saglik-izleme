-- Proje 3 · CR-05, CR-06: takip talebi (hasta doktorunu seçer) ve takip alanı.
-- Var olan veritabanına bir kez uygulanır:
--   mysql -u root -p diamondcode < db/migrations/002_doktor_secimi.sql
-- Yeni kurulumda gerekmez (db/schema.sql bu değişiklikleri içerir).

ALTER TABLE Patients
  ADD COLUMN follow_up_area ENUM('DIYABET','HIPERTANSIYON','KALP','GENEL') NULL AFTER emergency_contact_phone;

CREATE TABLE IF NOT EXISTS DoctorRequests (
  request_id        INT AUTO_INCREMENT PRIMARY KEY,
  patient_id        INT NOT NULL,
  doctor_user_id    INT NOT NULL,
  follow_up_area    ENUM('DIYABET','HIPERTANSIYON','KALP','GENEL') NULL,
  patient_note      VARCHAR(300) NULL,
  status            ENUM('PENDING','ACCEPTED','REJECTED','CANCELLED') NOT NULL DEFAULT 'PENDING',
  response_note     VARCHAR(300) NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  responded_at      DATETIME NULL,
  CONSTRAINT fk_dr_patient FOREIGN KEY (patient_id)     REFERENCES Patients(patient_id),
  CONSTRAINT fk_dr_doctor  FOREIGN KEY (doctor_user_id) REFERENCES Users(user_id),
  INDEX idx_dr_doctor_status (doctor_user_id, status),
  INDEX idx_dr_patient_status (patient_id, status)
) ENGINE=InnoDB;

-- Tek sorumlu doktor: birden fazla aktif doktor ataması olan hastalarda en yenisi kalır.
UPDATE PatientAssignments pa
JOIN (
  SELECT patient_id, MAX(assignment_id) AS keep_id FROM PatientAssignments
  WHERE assignment_type = 'DOCTOR' AND status = 'ACTIVE'
  GROUP BY patient_id HAVING COUNT(*) > 1
) k ON k.patient_id = pa.patient_id
SET pa.status = 'ENDED', pa.end_date = UTC_DATE()
WHERE pa.assignment_type = 'DOCTOR' AND pa.status = 'ACTIVE' AND pa.assignment_id <> k.keep_id;
