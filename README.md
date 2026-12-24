![Static Badge](https://img.shields.io/badge/Kod-AI/Vibecoding-red?style=for-the-badge)
# Medya Günlüğü

Bu proje bir kişin tamamen keyifine hizmet etmek için ai tarafından geliştirlmiş bir kişsiel araçtır profosyonel bir iddada bulunmaz.

Oynadığın oyunları, izlediğin filmleri, dizileri, animeleri ve okuduğun mangaları, kitapları tek bir yerel masaüstü uygulamasında takip etmeni sağlayan; HowLongToBeat tarzı kişisel medya günlüğü, Yıl Sonu Tier List ve The Game Awards tarzı Yılın Ödülleri uygulaması.

Tamamen bilgisayarında yerel olarak çalışır, **ekstra paket kurulumu gerektirmez** (sadece Python 3.10+ yeterlidir) ve tüm verilerini yerel bir SQLite veritabanında güvenle saklar.

---

## Özellikler

- **6 Ayrı Kategori:** Oyunlar, Filmler, Diziler, Animeler, Mangalar, Kitaplar
- **Detaylı Takip (HLTB Tarzı):** Durumlar (*Devam Ediyor, Bitirdim, Planlıyorum, Beklemede, Bıraktım*), başlangıç/bitiş tarihleri, otomatik gün hesabı, saat/bölüm/sayfa ilerleme çubuğu, 0–10 puanlama, favoriler ve kişisel notlar.
- **Kapak Görselleri (Dikey Öncelikli · Online + Offline):**
  - Steam dikey kütüphane afişleri (`library_capsule_2x`) + SteamGridDB + Wikipedia kutu kapakları, Google Books + Open Library, iTunes + TMDB, TVMaze, AniList ve Jikan (Anime/Manga) üzerinden dikey (`yükseklik > genişlik`) kapakları öncelikli olarak arar.
  - Seçilen kapaklar otomatik olarak yerel `data/covers/` klasörüne önbelleklenir.
  - PC'den resim seçme, `Ctrl+V` ile görsel yapıştırma veya URL girme desteği; kapak yoksa kategoriye özel otomatik afiş oluşturulur.
- **MyAnimeList Senkronizasyon & Aktarım (Mihon Tarzı API v2 + API'siz Mod):** Tek tıkla Resmi MAL API v2 OAuth2 (sabit yerel callback portu `127.0.0.1:47829/callback`, 2 yönlü Anime & Manga eşitlemesi), API key'siz kullanıcı adı çekimi ve resmi `.xml` / `.xml.gz` içe & dışa aktarım.
- **2 Katmanlı Eklenti Sistemi (JSON Kozmetik + Python Özellik):** Kodsuz `.json` temaları + uygulama içi Görsel Tema Oluşturucu (hazır *Sakura Bloom* ve *Cyber Neon/CRT* temalarıyla) ve kanca/API/UI destekli Python eklentileri (hazır *Otomatik Aktivite Günlüğü* eklentisiyle).
- **Sistem Günlüğü & Hata Teşhisi:** Otomatik gizli veri maskelemeli döngüsel `data/logs/app.log`, Ayarlar'da canlı log görüntüleyici ve tek tık indirilebilir `.txt` hata raporu.
- **Takvim & Yıllık Aktivite Isı Haritası (GitHub Tarzı):** 53 haftalık yeşil tüketim yoğunluğu ısı haritası (seri & en yoğun gün istatistikleriyle), interaktif aylık takvim, yaklaşan oyun/film/dizi/anime çıkışları için geri sayım hatırlatıcıları (çıkış günü tek tıkla kütüphaneye alma) + otomatik backlog ve bölüm yayın tarihi entegrasyonu.
- **Bölüm Puanlama & Isı Haritası (SeriesGraph / IMDb Tarzı):** Diziler ve Animeler için sezon/bölüm bazlı renkli puan ısı haritası, ücretsiz kaynaklar (AniList / Jikan / TVMaze) veya opsiyonel **TMDB API Key** ile Türkçe bölüm isimleri, yayın tarihi, süre ve Filler/Recap etiketi çekme + paylaşılabilir **PNG Isı Haritası** indirme.
- **YouTube Arşivi (16:9 Thumbnail & Zaman Damgaları):** YouTube linki yapıştırınca API key gerekmeden başlık, kanal adı ve HD 16:9 thumbnail'i yerel önbelleğe alma; 0–10 puanlama, etiketler, notlarda tıklanabilir `04:20` zaman damgaları ve Yıl Sonu Tier List / Ödüller desteği.
- **GIF Kasası (Yerel Önbellek & Performans Modu):** PC'den `.gif`/`.webp` yükleme, `Ctrl+V` yapıştırma veya GIF/Tenor/Giphy URL'sini yerelde saklama; etiket/arama, tek tıkla kopyala/indir ve çok sayıda GIF'te CPU dostu **Üzerine Gelince Oynat (Performans Modu)**.
- **Kategoriye Özel Arama Motorları:** Her kategori için `%s` yer tutuculu özel arama linkleri (örn. Manga için `https://mangadex.org/titles?q=%s`) tanımlayıp herhangi bir kayıttan tek tıkla tarayıcıda arama yapma.
- **MyAnimeList Senkronizasyon & Aktarım (API Key Gerekmez):** Herkese açık MAL kullanıcı adıyla tek tıkla (dikey kapaklı) Anime/Manga listesi çekme veya resmi MAL `.xml` / `.xml.gz` export dosyasını yükleme; tekrar aktarımda çift kayıt oluşturmadan akıllı güncelleme ve eksik kapak tamamlama.
- **Masaüstü Widget (WebView2):** Çerçevesiz, sürüklenebilir, şeffaflık ve "Her Zaman Üstte" ayarlı modern masaüstü widget'ı. Ana uygulama kapalıyken bile çalışır; kategori bazlı **Devam Edenler (Progress)**, **Backlog** ve **Özet** görünümleri sunar, tek tıkla `+1`, `✅ Bitir`, `▶ Başlat` ve `🔎 Ara` yapılabilir.
- **  Yıl Sonu Tier List:** Yıla ve kategoriye göre sürükle-bırak (veya tek tıkla) S/A/B/C/D/F sıralama, puana göre otomatik dizme ve **yüksek çözünürlüklü PNG indir** özelliği.
- ** Yılın Ödülleri (Game Awards Tarzı):** Kendi ödül başlıklarını (*Yılın Oyunu, En İyi Müzik, En Büyük Sürpriz...*) oluşturma, hazır şablonlar, her başlığa **Kazanan + Adaylar** seçme, kısa not ekleme ve altın temalı **PNG Ödül Afişi** indirme.
- ** Yıl Özeti & İstatistikler:** Aylara göre bitirilenler grafiği, kategori dağılımı, toplam süreler ve en yüksek puanlı yapımlar.
- ** Yedekleme:** Tek tıkla tam JSON yedekleme/geri yükleme ve Excel uyumlu CSV dışa aktarma.

---

## Kurulum ve Çalıştırma

### 1) Hazır Windows Uygulaması (Python Gerektirmez — Önerilen)
GitHub **Releases** sayfasından doğrudan indirip çalıştırabilirsiniz:
- **Kurulum Sihirbazı (`MedyaGunlugu-Setup-Win64.exe`):** Klasik Windows kurulumu (Başlat Menüsü + Masaüstü kısayolu + opsiyonel Windows açılışında Widget). Verileriniz `%LocalAppData%\MedyaGunlugu\data\` altında güvenle saklanır.
- **Taşınabilir Sürüm (`MedyaGunlugu-Portable-Win64.zip`):** Arşivi herhangi bir klasöre veya USB'ye çıkarıp `MedyaGunlugu.exe` dosyasına çift tıklayın (tüm veriler klasör içindeki `data\` altında taşınır).

### 2) Kaynak Koddan Çalıştırma (Python 3.10+)
- **Masaüstü penceresi modu:** `Baslat.bat` veya `Baslat_Sessiz.vbs` dosyasına çift tıklayın.
- **Normal tarayıcı sekmesi modu:** `Tarayicida_Ac.bat` dosyasına çift tıklayın.
- **Masaüstü Widget:** `Widget_Baslat.bat` dosyasına çift tıklayın.
- **Kendi Release Paketini Derleme:**
  ```powershell
  pip install pywebview pyinstaller
  .\release\build_release.ps1
  ```

### Terminalden Çalıştırma (Windows / macOS / Linux)
```bash
python app.py --mode app      # Masaüstü uygulama penceresi
python app.py --mode browser  # Varsayılan tarayıcı sekmesi
python app.py --mode server   # Sadece yerel sunucu (http://127.0.0.1:47821)
python widget.py              # Masaüstü Widget (opsiyonel: pip install -r requirements-widget.txt)
python -m unittest discover -s tests -v  # Otomatik test paketini çalıştır
```

---

## 🧩 Proje Mimarisi (Modüler · Sıfır Build Aracı)

```text
├── app.py                   # İnce giriş noktası
├── widget.py                # WebView2 çerçevesiz masaüstü widget başlatıcısı
├── backend/
│   ├── config.py            # Sabitler, yollar ve varsayılan ayarlar
│   ├── db.py                # SQLite şeması, otomatik geçişler ve doğrulayıcılar
│   ├── media_utils.py       # Görsel boyut tespiti, kapak/GIF önbelleği, YouTube oEmbed
│   ├── router.py            # REST API yönlendirici ve statik dosya sunucusu
│   ├── launcher.py          # Masaüstü pencere (--app) ve port yönetimi
│   └── services/            # search.py, episodes.py, mal_sync.py, backup.py
├── static/
│   ├── index.html           # Ana uygulama kabuğu
│   ├── css/                 # base.css, library.css, features.css, archive.css
│   ├── js/                  # Yerel ES Modülleri (core, main, library, episodes, tierlist, awards, youtube, gifs, search_engines, settings, dashboard)
│   └── widget.{html,css,js} # Masaüstü widget arayüzü
└── tests/                   # Standart unittest uçtan uca test paketi
```

---

##  Gizlilik ve Veriler

Uygulama ilk açıldığında veritabanını (`data/media_tracker.db`) ve kapak önbelleğini (`data/covers/`) otomatik olarak oluşturur. `data/` klasörü `.gitignore` içinde yer aldığı için kişisel kayıtlarınız GitHub'a yüklenmez; tamamen kendi bilgisayarınızda kalır.
