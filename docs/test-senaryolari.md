# Test Senaryoları ve Hata Kayıtları

Yönerge Bölüm 5 ("Test, Hata Takibi ve Müşteri Kabulü") ve rapor bölüm 8 ile 10 için ortak kayıt.

- En az 6 senaryo; olumlu ve olumsuz durumlar birlikte.
- En az bir **yetkisiz rol** testi ve en az bir **geçersiz veri** testi (aşağıda 🔒 ve ⚠️ ile işaretli).
- **Otomatik** testler her PR'da GitHub Actions (CI) ile MySQL 8 üzerinde çalışır. `Sonuç` sütunu son CI çalışmasını gösterir.

**Tür:** ✅ olumlu · ❌ olumsuz · 🔒 yetkisiz rol · ⚠️ geçersiz veri

---

## Test senaryoları

| Kod | Senaryo | Beklenen sonuç | Tür | SRS | Doğrulama | İş / PR | Sonuç |
|---|---|---|---|---|---|---|---|
| TC-01 | Geçerli bilgilerle ve KVKK onayıyla hasta kaydı | Hesap **pasif** açılır; KVKK onay zamanı ve denetim kaydı yazılır | ✅ | FR-01 | `test_auth.py::test_register_patient_creates_inactive_account` + tarayıcı | #3 / PR #26, #27 | Başarılı |
| TC-02 | KVKK onayı verilmeden kayıt | Kayıt reddedilir; "KVKK aydınlatma metnini onaylamanız gerekir" | ⚠️ | FR-01 | `test_auth.py::test_register_without_kvkk_consent_is_rejected` + tarayıcı | #3 / PR #26, #27 | Başarılı |
| TC-03 | Kayıt ekranında "Yönetici" rolü talep etme | Kayıt reddedilir (yönetici rolü kayıtla alınamaz) | 🔒 ⚠️ | FR-01, BR-26 | `test_auth.py::test_admin_role_cannot_be_requested` | #3 / PR #26 | Başarılı |
| TC-04 | Ruhsat numarası olmadan doktor kaydı | Kayıt reddedilir | ⚠️ | FR-09 | `test_auth.py::test_doctor_without_license_is_rejected` | #3 / PR #26 | Başarılı |
| TC-05 | Aynı e-posta veya aynı ruhsat no ile ikinci kayıt | Kayıt reddedilir (409) | ❌ | FR-01, FR-09 | `test_auth.py::test_duplicate_email_is_rejected`, `test_duplicate_license_is_rejected` | #3 / PR #26 | Başarılı |
| TC-06 | Yönetici onayı bekleyen hesapla giriş | Giriş reddedilir; "Hesabınız yönetici onayı bekliyor" | ❌ | FR-01 | `test_auth.py::test_inactive_account_cannot_login` + tarayıcı | #3 / PR #26, #27 | Başarılı |
| TC-07 | Aktif hesapla doğru e-posta ve şifreyle giriş | 30 dk geçerli oturum açılır; role göre menü görünür; giriş denetim kaydına yazılır | ✅ | FR-04, FR-05 | `test_auth.py::test_login_success_returns_token_and_me_works` + tarayıcı | #3, #5 / PR #26, #27 | Başarılı |
| TC-08 | 5 kez yanlış şifre girilmesi | Hesap 15 dk kilitlenir; kilitliyken doğru şifre de kabul edilmez | ❌ | FR-04 | `test_auth.py::test_five_wrong_passwords_lock_account` | #3 / PR #26 | Başarılı |
| TC-09 | Süresi dolmuş, sahte imzalı veya bozuk oturum belirteciyle istek | İstek reddedilir (401) | ❌ ⚠️ | FR-05 | `test_deps.py::test_expired_token_returns_401`, `test_security.py::test_token_signed_with_other_secret_is_rejected` | #4 / PR #25 | Başarılı |
| TC-10 | Bakıcının yalnızca doktora açık bir işlemi denemesi | Erişim engellenir (403); deneme denetim kaydına `ACCESS_DENIED` olarak yazılır | 🔒 | BR-26, BR-31 | `test_deps.py::test_wrong_role_returns_403_and_is_audited` | #4 / PR #25 | Başarılı |
| TC-11 | Yöneticinin bekleyen hesabı onaylaması | Hesap aktif olur, kullanıcı giriş yapabilir; denetim kaydı yazılır | ✅ | FR-01 | `test_admin_users.py::test_approve_activates_account_and_user_can_login` + tarayıcı | #11 / PR #30 | Başarılı |
| TC-12 | Yöneticinin kayıt talebini reddetmesi | Hesap pasif kalır, listeden çıkar; girişte "Kayıt talebiniz reddedildi" | ❌ | FR-01 | `test_admin_users.py::test_reject_keeps_account_inactive_and_hides_it` + tarayıcı | #11 / PR #30 | Başarılı |
| TC-13 | Hasta, doktor veya bakıcının hesap onay ekranını açması | Erişim engellenir (403 / "Yetkiniz yok") | 🔒 | BR-26 | `test_admin_users.py::test_non_admin_roles_are_forbidden` + tarayıcı | #11 / PR #30 | Başarılı |
| TC-14 | Yönetici onay listesinde sağlık verisi | Listede doğum tarihi, boy, cinsiyet, ölçüm gibi sağlık verisi bulunmaz | ❌ | BR-27 | `test_admin_users.py::test_pending_list_contains_no_health_data` | #11 / PR #30 | Başarılı |
| TC-15 | Aktif "kan şekeri ≥ 250 → WARNING" kuralı varken 260 mg/dL ölçüm | WARNING uyarısı oluşur; kural sürümü, tetikleyen ölçüm ve kanıt kaydedilir | ✅ | FR-28, FR-29 | `test_rule_engine.py::test_threshold_creates_alert_with_required_fields` | #13 / PR #29 | Başarılı |
| TC-16 | Aynı kural varken 240 mg/dL ölçüm | Uyarı oluşmaz | ❌ | FR-28 | `test_rule_engine.py::test_threshold_not_met_creates_no_alert` | #13 / PR #29 | Başarılı |
| TC-17 | Taslak (DRAFT), onaylı ama aktif olmayan veya emekli (RETIRED) kural | Hiçbir ölçümde uyarı üretmez | ❌ | BR-13, FR-27 | `test_rule_engine.py::test_only_active_rules_produce_alerts` | #13 / PR #29 | Başarılı |
| TC-18 | Trend kuralı (N=3, artış): [100, 105, 111] ve [100, 105, 103] | İlkinde uyarı oluşur (3 ölçüm kanıt olarak yazılır), ikincisinde oluşmaz | ✅ ❌ | FR-24, FR-29 | `test_rule_engine.py::test_check_trend_matches_srs_examples`, `test_trend_increasing_creates_alert_with_all_evidence`, `test_trend_not_strictly_increasing_creates_no_alert` | #13 / PR #29 | Başarılı |
| TC-19 | Aynı kural 3 kez tetiklenir; ardından uyarı kapatılıp tekrar tetiklenir | Tek uyarı açılır, sayaç 3 olur; kapatıldıktan sonraki tetikleme yeni uyarı açar | ✅ | FR-30, BR-18 | `test_rule_engine.py::test_three_triggers_make_one_alert_with_counter_three`, `test_new_alert_after_resolved` | #13 / PR #29 | Başarılı |
| TC-20 | İptal edilmiş (VOIDED) ölçüm | Kural değerlendirmesine ve trend hesabına katılmaz | ❌ | FR-20 | `test_rule_engine.py::test_voided_reading_is_not_evaluated`, `test_trend_skips_voided_readings` | #13 / PR #29 | Başarılı |
| TC-21 | Hastaya özel ≥ 200 kuralı ve genel ≥ 250 kuralı birlikte | Yalnızca hastaya özel kural çalışır, genel kural uyarı üretmez | ✅ | BR-17 | `test_rule_engine.py::test_patient_specific_rule_overrides_global_rule_of_same_kind` | #13 / PR #29 | Başarılı |
| TC-22 | URGENT önem derecesindeki uyarı | Mesajda "müdahale garantisi vermez" ifadesi yer alır | ✅ | BR-15 | `test_rule_engine.py::test_urgent_message_contains_disclaimer` | #13 / PR #29 | Başarılı |
| TC-23 | Kayıtta cinsiyet olarak "KADIN" gönderilmesi | Reddedilir; yalnızca `K` / `E` kabul edilir | ⚠️ | — | `test_admin_users.py::test_gender_accepts_only_k_or_e` | #11 / PR #30 | Başarılı |
| TC-24 | Hasta kendisi, atanmış doktor veya ölçüm girme izinli bakıcı ölçüm ekler | Ölçüm kaydedilir (201) | ✅ | FR-13, FR-14 | `test_readings.py::test_patient_can_add_own_reading`, `test_assigned_doctor_can_add_reading`, `test_caregiver_with_permission_can_add` | #14 / PR #34 | Başarılı |
| TC-25 | İzinsiz bakıcı, atanmamış doktor veya yönetici ölçüm eklemeye çalışır | Erişim engellenir (403); yönetici sağlık verisine giremez | 🔒 | BR-26, BR-27 | `test_readings.py::test_caregiver_without_permission_cannot_add`, `test_unassigned_doctor_cannot_add`, `test_admin_cannot_add_reading` | #14 / PR #34 | Başarılı |
| TC-26 | Oturum belirteci olmadan veya var olmayan hasta için ölçüm ekleme | 401 / 404 | ❌ | FR-05 | `test_readings.py::test_add_without_token_is_401`, `test_unknown_patient_is_404` | #14 / PR #34 | Başarılı |
| TC-27 | Geçersiz ölçüm: SpO₂=120, tansiyonda diyastolik eksik, sistolik ≤ diyastolik, BP dışı türde ikincil değer, türle uyumsuz birim | Her biri reddedilir (422) | ⚠️ | FR-15 | `test_readings.py::test_spo2_above_100_is_rejected`, `test_bp_requires_diastolic`, `test_bp_systolic_must_exceed_diastolic`, `test_non_bp_rejects_secondary_value`, `test_wrong_unit_is_rejected` | #14 / PR #34 | Başarılı |
| TC-28 | Geçerli tansiyon (sistolik + diyastolik) girilmesi | Kaydedilir; iki değer birlikte saklanır | ✅ | FR-14 | `test_readings.py::test_valid_bp_is_accepted` | #14 / PR #34 | Başarılı |
| TC-29 | Kan şekeri `mmol/L` biriminde girilmesi | mg/dL'ye çevrilir (× 18,016) ve mg/dL saklanır (10 → 180,16) | ✅ | FR-16 | `test_readings.py::test_glucose_mmol_is_converted_to_mgdl` | #14 / PR #34 | Başarılı |
| TC-30 | Aktif "kan şekeri ≥ 250 → WARNING" kuralı varken 260 ve 120 ölçüm | 260'ta WARNING uyarısı yanıtta döner; 120'de uyarı oluşmaz | ✅ ❌ | FR-28, FR-29 | `test_readings.py::test_reading_triggers_active_threshold_alert`, `test_normal_reading_triggers_no_alert` | #14 / PR #34 | Başarılı |
| TC-31 | Ölçüm listeleme | Hasta ve atanmış doktor görür; atanmamış doktor ve ölçüm görme izni olmayan bakıcı göremez (403) | ✅ 🔒 | FR-17 | `test_readings.py::test_patient_sees_own_readings`, `test_assigned_doctor_sees_readings`, `test_unassigned_doctor_cannot_list`, `test_caregiver_without_view_cannot_list` | #14 / PR #34 | Başarılı |
| TC-32 | Ölçüm iptali | Hasta/atanmış doktor gerekçeyle iptal eder (VOIDED, denetim kaydı); gerekçesiz iptal 422; bakıcı iptal edemez (403); zaten iptal 409; var olmayan ölçüm 404 | ✅ ⚠️ 🔒 ❌ | FR-20, BR-31 | `test_readings.py::test_patient_can_void_with_reason`, `test_assigned_doctor_can_void`, `test_void_without_reason_is_rejected`, `test_caregiver_cannot_void`, `test_double_void_is_conflict`, `test_void_unknown_reading_is_404` | #14 / PR #34 | Başarılı |
| TC-33 | Gelecek tarihli ölçüm zamanı; şimdiki/geçmiş zaman (hata H-03) | Gelecek reddedilir (422); şimdi ve geçmiş kabul edilir (201) | ⚠️ ✅ | FR-14 | `test_readings.py::test_future_measured_at_is_rejected`, `test_now_measured_at_is_accepted` | #36 / PR #37 | Başarılı |
| TC-34 | Erişilebilir hasta listesi (`/patients/accessible`) | Hasta yalnızca kendini; atanmış doktor atandığı hastayı; görüntüleme izinli bakıcı ilgili hastayı görür; atanmamış doktor ve yönetici boş liste; belirteçsiz 401 | ✅ 🔒 ❌ | BR-26, BR-27 | `test_patients.py::test_patient_sees_only_self`, `test_assigned_doctor_sees_assigned_patient`, `test_caregiver_sees_patient_with_view_permission`, `test_unassigned_doctor_sees_none`, `test_admin_sees_none`, `test_requires_login` | #14 / PR #34 | Başarılı |
| TC-35 | Atanmış doktor laboratuvar sonucu ekler (isteğe bağlı alanlar olmadan da) | Kaydedilir (201); `LAB_CREATE` denetim kaydı yazılır | ✅ | FR-38 | `test_labs.py::test_assigned_doctor_can_create`, `test_optional_fields_can_be_omitted` | #15 / PR #35 | Başarılı |
| TC-36 | Hasta, bakıcı, atanmamış doktor veya yönetici laboratuvar sonucu eklemeye çalışır | Erişim engellenir (403); sonucu yalnızca atanmış doktor girer | 🔒 | FR-38, BR-26 | `test_labs.py::test_patient_cannot_create`, `test_caregiver_cannot_create`, `test_unassigned_doctor_cannot_create`, `test_admin_cannot_create` | #15 / PR #35 | Başarılı |
| TC-37 | Geçersiz laboratuvar verisi: referans alt > üst, gelecek numune tarihi, boş test adı; belirteçsiz/var olmayan hasta | 422 ile reddedilir; 401 / 404 | ⚠️ ❌ | FR-38 | `test_labs.py::test_reference_range_low_above_high_is_rejected`, `test_future_collection_date_is_rejected`, `test_empty_test_name_is_rejected`, `test_create_without_token_is_401`, `test_create_unknown_patient_is_404` | #15 / PR #35 | Başarılı |
| TC-38 | Laboratuvar listeleme | Hasta, atanmış doktor ve laboratuvar görme izinli bakıcı görür; izinsiz bakıcı, atanmamış doktor ve yönetici göremez (403); belirteçsiz 401 | ✅ 🔒 ❌ | FR-39 | `test_labs.py::test_assigned_doctor_can_list_and_sees_created`, `test_patient_can_list`, `test_caregiver_with_lab_permission_can_list`, `test_caregiver_without_lab_permission_cannot_list`, `test_unassigned_doctor_cannot_list`, `test_admin_cannot_list`, `test_list_without_token_is_401` | #15 / PR #35 | Başarılı |
| TC-39 | Doktorun yeni kan şekeri eşik kuralı oluşturması | Kural **DRAFT** ve sürüm 1 olarak açılır; denetim kaydına `RULE_CREATED` yazılır | ✅ | FR-27 | `test_rules.py::test_doctor_creates_rule_as_draft` | D1 | Başarılı |
| TC-40 | Hasta, bakıcı veya yöneticinin kural oluşturması / durum değiştirmesi | Erişim engellenir (403); `ACCESS_DENIED` yazılır | 🔒 | BR-26, BR-31 | `test_rules.py::test_only_doctor_can_create_rule`, `test_only_doctor_can_change_rule_status` | D1 | Başarılı |
| TC-41 | Geçersiz kural koşulu (ör. `=>` operatörü, sayı olmayan eşik, n=1 trend, MVP dışı tür) | Kural reddedilir (422) | ⚠️ | FR-27 | `test_rules.py::test_invalid_rule_data_is_rejected` | D1 | Başarılı |
| TC-42 | Kaynak bilgisi olmadan klinik onay | Onay reddedilir (422) | ⚠️ | BR-13 | `test_rules.py::test_validate_without_source_is_rejected` | D1 | Başarılı |
| TC-43 | DRAFT kuralı doğrudan ACTIVE yapma | Reddedilir (409); kural DRAFT kalır | ❌ | BR-13 | `test_rules.py::test_draft_cannot_be_activated_directly` | D1 | Başarılı |
| TC-44 | DRAFT → CLINICALLY_VALIDATED → ACTIVE → RETIRED | Her geçiş başarılı; onaylayan doktor, kaynak ve zaman kaydedilir; her adım denetim kaydına yazılır | ✅ | BR-13, BR-31 | `test_rules.py::test_full_lifecycle_draft_validated_active_retired` | D1 | Başarılı |
| TC-45 | Hastaya atanmamış doktorun o hastaya özel kural oluşturması / onaylaması | Erişim engellenir (403); kural listesinde de görünmez | 🔒 | BR-26 | `test_rules.py::test_unassigned_doctor_cannot_create_patient_rule`, `test_unassigned_doctor_cannot_manage_patient_rule` | D1 | Başarılı |
| TC-46 | Aynı kural DRAFT, onaylı ve ACTIVE iken 200+ kan şekeri ölçümü | Yalnızca ACTIVE iken uyarı oluşur | ✅ ❌ | BR-13, FR-27 | `test_rules.py::test_only_activated_rule_produces_alert` | D1 | Başarılı |
| TC-47 | Hasta, uyarı izinli bakıcı ve atanmış doktorun uyarı listesi | Üçü de uyarıyı görür; atanmamış doktor ve izinsiz bakıcı görmez | ✅ 🔒 | FR-31, BR-26 | `test_alerts.py::test_related_users_see_the_alert`, `test_unassigned_doctor_does_not_see_alert`, `test_caregiver_without_alert_permission_does_not_see_alert` | DC-13 | Başarılı |
| TC-48 | Yöneticinin uyarı listesini açması | Erişim engellenir (403); `ACCESS_DENIED` yazılır | 🔒 | BR-27, BR-31 | `test_alerts.py::test_admin_cannot_see_alerts` | DC-13 | Başarılı |
| TC-49 | NOTIFIED → ACKNOWLEDGED → UNDER_REVIEW → RESOLVED | Her geçiş başarılı; kim/ne zaman alanları dolar; her adım denetim kaydına yazılır, kayda not yazılmaz | ✅ | FR-32–FR-34, BR-31 | `test_alerts.py::test_full_flow_records_who_and_when` | DC-13 | Başarılı |
| TC-50 | NOTIFIED uyarıyı doğrudan kapatma / incelemeye alma | Reddedilir (409); aşama atlanamaz | ❌ | BR-19 | `test_alerts.py::test_notified_cannot_jump_to_resolved`, `test_new_alert_cannot_be_acknowledged` | DC-13 | Başarılı |
| TC-51 | Hasta, bakıcı veya yöneticinin uyarıyı incelemeye alması / kapatması | Erişim engellenir (403) | 🔒 | FR-34, BR-26 | `test_alerts.py::test_only_doctor_can_review_and_resolve`, `test_unassigned_doctor_cannot_touch_alert` | DC-13 | Başarılı |
| TC-52 | Notsuz veya boş notla uyarı kapatma | Reddedilir (422) | ⚠️ | FR-34 | `test_alerts.py::test_resolve_requires_note` | DC-13 | Başarılı |
| TC-53 | Demo akışı: kural aktif → 260 ölçüm → uyarı → bakıcı gördü → doktor inceledi ve kapattı | Uyarı NOTIFIED oluşur ve sırayla RESOLVED olur | ✅ | FR-27, FR-31–FR-34 | `test_alerts.py::test_demo_flow_from_reading_to_resolved` | DC-13 | Başarılı |
| TC-54 | Yöneticinin hastaya doktor ataması | Atama ACTIVE oluşur; doktor hastanın ölçümlerini görmeye başlar; `ASSIGNMENT_CREATED` yazılır | ✅ | FR-10, BR-26 | `test_assignments.py::test_admin_assigns_doctor`, `test_newly_assigned_doctor_can_see_patient_data` | DC-14 | Başarılı |
| TC-55 | Doktor, hasta veya bakıcının atama yapması / sonlandırması / listelemesi | Erişim engellenir (403); `ACCESS_DENIED` yazılır | 🔒 | FR-10, BR-26 | `test_assignments.py::test_only_admin_can_assign`, `test_only_admin_can_end_or_list` | DC-14 | Başarılı |
| TC-56 | Geçersiz atama: olmayan hasta, doktor olmayan kullanıcı, onay bekleyen hasta, pasif doktor, aynı atama ikinci kez | Reddedilir (404 / 422 / 409) | ⚠️ | FR-10 | `test_assignments.py::test_invalid_assignment_is_rejected`, `test_malformed_body_is_rejected`, `test_inactive_doctor_cannot_be_assigned`, `test_duplicate_active_assignment_is_rejected` | DC-14 | Başarılı |
| TC-57 | Atamanın sonlandırılması | Atama ENDED olur; doktor hastanın ölçüm, laboratuvar ve uyarılarını artık göremez (403); `ASSIGNMENT_ENDED` yazılır | ✅ 🔒 | FR-12, BR-26 | `test_assignments.py::test_end_assignment_removes_doctor_access` | DC-14 | Başarılı |
| TC-58 | Hasta, bakıcıyı kayıtlı e-posta adresiyle arar | Aktif bakıcı bulunur (ad ve e-posta döner); büyük/küçük harf ve boşluk fark etmez | ✅ | FR-11 | `test_caregivers.py::test_patient_finds_active_caregiver_by_email`, `test_search_ignores_case_and_spaces` | E1 / PR #40 | Başarılı |
| TC-59 | Hasta; doktor, hasta, yönetici, pasif veya kayıtsız e-posta arar | Bulunmaz (404); yalnızca aktif BAKICI hesapları çıkar | ❌ | FR-11 | `test_caregivers.py::test_search_does_not_find_non_caregivers`, `test_search_does_not_find_inactive_caregiver` | E1 / PR #40 | Başarılı |
| TC-60 | Bakıcı, doktor veya yönetici bakıcı arar / izin verir / izin değiştirir / geri alır | Erişim engellenir (403) | 🔒 | BR-24, BR-26 | `test_caregivers.py::test_search_forbidden_for_other_roles`, `test_grant_forbidden_for_other_roles`, `test_patch_forbidden_for_other_roles`, `test_revoke_forbidden_for_other_roles` | E1 / PR #40 | Başarılı |
| TC-61 | Bakıcıya izin verilirken hiçbir izin işaretlenmez | Kayıt açılır, beş izin de kapalıdır; izni veren hasta olarak kaydedilir; denetim kaydı yazılır | ✅ | BR-24 | `test_caregivers.py::test_grant_defaults_all_permissions_off` | E1 / PR #40 | Başarılı |
| TC-62 | Aynı bakıcıya ikinci kez izin verme; doktor, hasta veya pasif hesaba izin verme | Reddedilir (409 / 404) | ❌ | FR-11 | `test_caregivers.py::test_grant_twice_to_same_caregiver_is_conflict`, `test_grant_only_to_active_caregiver_accounts` | E1 / PR #40 | Başarılı |
| TC-63 | İzin verirken bakıcı kimliği eksik veya hatalı; izin değiştirirken boş gövde | Reddedilir (422) | ⚠️ | FR-11 | `test_caregivers.py::test_grant_invalid_body_is_rejected`, `test_patch_empty_body_is_rejected`, `test_patch_invalid_value_is_rejected` | E1 / PR #40 | Başarılı |
| TC-64 | Hasta bakıcının izinlerinden birkaçını değiştirir | Yalnızca gönderilen izinler değişir, diğerleri aynı kalır; denetim kaydı yazılır | ✅ | FR-11 | `test_caregivers.py::test_patch_changes_only_given_permissions` | E1 / PR #40 | Başarılı |
| TC-65 | Hasta, başka hastanın bakıcı iznini değiştirmeye veya geri almaya çalışır | 403; izin değişmez; deneme `ACCESS_DENIED` olarak denetim kaydına yazılır | 🔒 | BR-26, BR-31 | `test_caregivers.py::test_patch_other_patients_assignment_is_403_and_audited`, `test_revoke_other_patients_assignment_is_403` | E1 / PR #40 | Başarılı |
| TC-66 | Hasta, doktor atamasını değiştirmeye veya sonlandırmaya çalışır | Reddedilir (403); doktor ataması yalnızca yöneticiye aittir | 🔒 | BR-22, BR-24 | `test_caregivers.py::test_patient_cannot_touch_doctor_assignment` | E1 / PR #40 | Başarılı |
| TC-67 | Hasta bakıcının iznini geri alır | Atama `ENDED` olur, kayıt silinmez; bakıcı o hastanın ölçümlerine hemen erişemez; ikinci geri alma 409 | ✅ | FR-11, FR-12, BR-23 | `test_caregivers.py::test_revoke_ends_assignment_and_keeps_history`, `test_revoked_caregiver_loses_access_immediately`, `test_revoke_twice_is_conflict_and_edit_after_revoke_is_conflict` | E1 / PR #40 | Başarılı |
| TC-68 | Bakıcı kendi hasta listesini açar | Yalnızca kendisine izin veren hastalar ve izinleri döner; ölçüm, laboratuvar gibi sağlık verisi dönmez | ✅ | FR-42 | `test_caregivers.py::test_caregiver_sees_own_patients_with_permissions`, `test_caregiver_response_has_no_health_data` | E2 / PR #40 | Başarılı |
| TC-69 | Hasta, doktor veya yönetici bakıcı panelinin uç noktasını açar | Erişim engellenir (403) | 🔒 | BR-26 | `test_caregivers.py::test_caregiver_patients_forbidden_for_other_roles` | E2 / PR #40 | Başarılı |
| TC-70 | Hasta, doktor veya bakıcı yönetici panelinin uç noktasını açar | Erişim engellenir (403); deneme `ACCESS_DENIED` olarak denetim kaydına yazılır | 🔒 | FR-43, BR-26, BR-31 | `test_admin_dashboard.py::test_non_admin_roles_are_forbidden`, `test_forbidden_attempt_is_audited` | B3 / PR #40 | Başarılı |
| TC-71 | Yönetici paneli açılır; ardından bekleyen bir hesap onaylanır | Role göre aktif kullanıcı sayıları ve bekleyen hesap sayısı doğru gelir; onaydan sonra bekleyen azalır, hasta sayısı artar | ✅ | FR-43 | `test_admin_dashboard.py::test_counts_match_seed`, `test_approving_pending_account_updates_counts` | B3 / PR #40 | Başarılı |
| TC-72 | Yanlış şifreyle, bilinmeyen e-postayla veya onaysız hesapla giriş denenir | Deneme panelde sayılır ve "son başarısız girişler" listesinde görünür; başarılı giriş sayılmaz; 24 saatten eski deneme 24 saatlik sayıya girmez | ❌ | FR-43, BR-31 | `test_admin_dashboard.py::test_failed_login_is_counted_and_listed`, `test_unknown_email_attempt_is_listed_without_account`, `test_pending_account_login_is_listed_as_denied`, `test_old_failures_are_not_in_24h_count_but_stay_in_recent_list` | B3 / PR #40 | Başarılı |
| TC-73 | Sistemde açık uyarı ve ölçüm varken yönetici paneli açılır | Yanıtta yalnızca kararlaştırılan alanlar bulunur; uyarı sayısı ve sağlık verisi yoktur; yedek tarihi uydurulmaz | ❌ | FR-43, BR-27 | `test_admin_dashboard.py::test_response_has_only_agreed_fields_and_no_health_data`, `test_backup_status_is_honest_and_does_not_invent_a_date` | B3 / PR #40 | Başarılı |
| TC-74 | Hasta panelini açar | Altı ölçüm türünün son değeri, seçilen türün son 7 günlük grafiği ve açık uyarılar görünür; sorumluluk notu her zaman görünür | ✅ | FR-40 | Tarayıcıda elle deneme (arayüz işi) | G1 / PR #40 | Başarılı |
| TC-75 | Doktor panelini açar | Yalnızca kendisine aktif atanmış hastalar listelenir; atanmamış doktorun listesi boştur; atama sonlanınca hasta panelden düşer | ✅ 🔒 | FR-41, BR-26 | `test_doctor_dashboard.py::test_doctor_sees_assigned_patient`, `test_unassigned_doctor_sees_no_patients`, `test_ended_assignment_drops_patient` + tarayıcı | DC-15 | Başarılı |
| TC-76 | Hasta, bakıcı veya yöneticinin doktor panelini açması | Erişim engellenir (403); `ACCESS_DENIED` yazılır | 🔒 | FR-41, BR-31 | `test_doctor_dashboard.py::test_only_doctor_can_open_dashboard` | DC-15 | Başarılı |
| TC-77 | Hastanın açık, acil, incelemesi bekleyen ve kapatılmış uyarıları varken panel | Kapatılanlar sayılmaz; acil ve "incelemenizi bekleyen" ayrı sayılır; son ölçüm iptal edilmiş ölçümü göstermez | ✅ | FR-41, FR-42 | `test_doctor_dashboard.py::test_alert_counts`, `test_last_reading_ignores_voided` | DC-15 | Başarılı |
| TC-78 | Kural ekranında doktor kural oluşturur; boş ad / eşik ve kaynaksız onay denenir; sonra onaylayıp aktifleştirir | Hatalı alanlar formda kırmızı mesajla gösterilir; kural Taslak → Klinik onaylı → Aktif olur; hasta "Kurallar" sayfasında "Yetkiniz yok" görür | ✅ ⚠️ 🔒 | FR-27, BR-13 | Tarayıcıda elle deneme (Playwright ile de çalıştırıldı) | DC-12 | Başarılı |
| TC-79 | Uyarı Merkezi uçtan uca: 260 ölçüm → bakıcı "Gördüm" → doktor "İncelemeye al" → notsuz kapatma denemesi → notla kapatma | Her adımda durum ve kim/ne zaman bilgisi ekranda güncellenir; notsuz kapatma formda engellenir; kapatılan uyarı "Tümü" filtresinde doktor notuyla görünür | ✅ ⚠️ | FR-31–FR-34 | Tarayıcıda elle deneme (Playwright ile de çalıştırıldı) | DC-13 | Başarılı |
| TC-80 | Yönetici "Doktor atamaları" ekranından ikinci doktoru hastaya atar ve atamayı sonlandırır | Atama tabloda Aktif görünür; sonlandırınca onay sorulur ve atama "Sonlandı" olur | ✅ | FR-10, FR-12 | Tarayıcıda elle deneme (Playwright ile de çalıştırıldı) | DC-14 | Başarılı |

> **Kural motoru kod kapsamı (NFR-28):** `app/services/rule_engine.py` için %98 (hedef ≥ %80).

---

## Uçtan uca demo provası

**Tarih:** 14.12.2026 · **Ortam:** `main` dalının son hâli (PR #41 sonrası), MySQL 8, `db/schema.sql` + `db/seed.sql` ile temiz veritabanı, Chrome. Tüm adımlar **arayüzden**, tıklanarak yapıldı (API kısayolu yok).

| Adım | Kim | Ekranda yapılan | Beklenen | Sonuç |
|---|---|---|---|---|
| 1 | Doktor | **Kurallar** → taslak kuralda "Klinik onay ver" → kaynak yazılır → "Onayla" → "Aktifleştir" | Kural Taslak → Klinik onaylı → Aktif olur | Başarılı |
| 2 | Hasta | **Ölçümler** → kan şekeri 260 mg/dL girilir | Ölçüm kaydedilir, uyarı oluşur | Başarılı |
| 3 | Hasta | **Uyarılar** | Uyarı listede görünür | Başarılı |
| 4 | Bakıcı | **Uyarılar** → "Gördüm" | Uyarı "Görüldü" olur; gören bakıcı ve zaman yazılır | Başarılı |
| 5 | Doktor | **Panelim** | "1 açık uyarı", "1 incelemenizi bekleyen" görünür | Başarılı |
| 6 | Doktor | **Uyarılar** → "İncelemeye al" → "Not yazıp kapat" → not → "Kapat" | Uyarı "Kapatıldı" olur; kapatan doktor ve not görünür | Başarılı |
| 7 | Yönetici | **Doktor atamaları** | Aktif atama listelenir | Başarılı |
| 8 | Yönetici | **Uyarılar** adresi | Sağlık verisi / uyarı görünmez (BR-27) | Başarılı |

Sayfalarda JavaScript hatası görülmedi. Backend testleri: **310/310** geçti; frontend tip kontrolü ve lint temiz.

> Demo notu: Seed'de iki taslak kural var. 260 girişinde "Uyarı" seviyesini göstermek için **"TEST - Kan şekeri yüksek eşik (≥ 250)"** kuralı aktifleştirilmelidir.

---

## Bulunan ve düzeltilen hatalar

| Kod | Hata | Nasıl bulundu | Düzeltme | Tekrar test |
|---|---|---|---|---|
| H-01 | Zaman damgaları bilgisayarın yerel saatiyle (Türkiye, +03:00) kaydediliyordu; SRS tüm zamanların UTC saklanmasını istiyor (BR-05) | DC-06 tarayıcı denemesinde kayıt saatleri 3 saat kaymış göründü | Veritabanı bağlantısının saat dilimi `+00:00` yapıldı (PR #30) | `test_admin_users.py::test_timestamps_are_stored_in_utc` · Başarılı |
| H-02 | Cinsiyet iki farklı biçimde saklanıyordu (seed `K`, kayıt formu `KADIN`) | Kod incelemesi | Form ve backend yalnızca `K` / `E` kabul ediyor (PR #30) | TC-23 · Başarılı |
| H-03 | Ölçüm eklerken gelecek tarihli `measured_at` kabul ediliyordu; laboratuvarda (`collected_at`) kontrol varken ölçümde eksikti | Ekip denemesinde yarının tarihiyle ölçüm girilerek bulundu (#36) | `measured_at`, şimdiki andan (5 dk tolerans) ileriyse 422 ile reddediliyor | `test_readings.py::test_future_measured_at_is_rejected` · Başarılı |

---

## Yeni test eklerken

1. Kendi modülünün testini `backend/tests/test_<modül>.py` dosyasına yaz.
2. Bu tabloya **sıradaki boş koddan** (TC-24, TC-25 …) satır ekle. Her satırda SRS gereksinimi, test fonksiyonunun adı ve issue/PR numarası olsun.
3. Her uç nokta için en az bir 🔒 yetkisiz rol ve bir ⚠️ geçersiz veri senaryosu olmalı.
4. PR açıklamasının "Nasıl test edildi?" kısmına TC kodlarını yaz.
5. Test sırasında bir hata bulursan GitHub'da **hata** şablonuyla issue aç; düzeltince buradaki hata tablosuna ekle ve tekrar test ettiğin testi yaz.
