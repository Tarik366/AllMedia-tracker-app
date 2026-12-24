# 📱 Medya Günlüğü — Android Portu (Chaquopy Gömülü Python + WebView)

Bu klasör, **Medya Günlüğü**'nün tüm `backend/`, `static/` ve dahili `plugins/` kodlarını **%100 çevrimdışı** çalışan tek bir Android `.apk` paketine derleyen resmi **Chaquopy (Python 3.12)** projesidir.

## Nasıl Çalışır?
- Derleme sırasında `syncMedyaSources` Gradle görevi üst klasördeki `../backend`, `../static` ve `../plugins` dosyalarını otomatik kopyalar (kod tekrarı yoktur).
- Uygulama telefonda açılınca `MainActivity.kt`, gömülü Python sunucusunu telefonun dahili deposunda (`filesDir/data/media_tracker.db`) yerel `127.0.0.1` portu üstünde başlatır ve donanım hızlandırmalı Android WebView'a bağlar.
- **Android Native Özellikler:** Alt gezinme çubuğu, donanım geri tuşu yönetimi, galeri/dosya yükleme, Chrome Custom Tabs ile harici link açma ve **Paylaş → Medya Günlüğü** (YouTube / GIF / NovelUpdates linklerini doğrudan uygulamaya gönderme).
- **PC ↔ Android Eşitleme:** Ayarlar → Yedekleme → **Bulut Yedekleme** (Google Drive, WebDAV, GitHub Gist) veya JSON dışa/içe aktarım ile iki cihaz arasında %100 aynı formatta senkronize olur.

---

## Seçenek 1 — Sıfır Kurulumla GitHub Actions Üzerinden `.apk` Al (Önerilen)
Bilgisayarına Android Studio kurmadan doğrudan `.apk` almak için:
1. `medya-takip-github` deposunu GitHub'a push'la.
2. GitHub'da **Actions → Build Android APK (Chaquopy)** iş akışını aç.
3. **Run workflow** butonuna tıkla (~4–6 dk).
4. İşlem bitince **Artifacts** kısmından **`MedyaGunlugu-Android-APK`** dosyasını indirip telefonuna kur!

## Seçenek 2 — Android Studio ile Yerelde Derle
1. **Android Studio** (SDK 35 + JDK 17) ile bu `android/` klasörünü aç.
2. **Build → Build Bundle(s) / APK(s) → Build APK(s)** seç.
3. Üretilen APK yolu: `android/app/build/outputs/apk/debug/app-debug.apk`.
