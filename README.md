![Static Badge](https://img.shields.io/badge/Kod-AI/Vibecoding-red?style=for-the-badge)
# Medya Günlüğü

Bu proje bir kişin tammen keyifine hizmet etmek için ai tarafından geliştirlmiş bir kişsiel araçtır profosyonel bir iddada bulunmaz.

Oynadığın oyunları, izlediğin filmleri, dizileri, animeleri ve okuduğun mangaları, kitapları tek bir yerel masaüstü uygulamasında takip etmeni sağlayan; HowLongToBeat tarzı kişisel medya günlüğü, Yıl Sonu Tier List ve The Game Awards tarzı Yılın Ödülleri uygulaması.

Tamamen bilgisayarında yerel olarak çalışır, **ekstra paket kurulumu gerektirmez** (sadece Python 3.10+ yeterlidir) ve tüm verilerini yerel bir SQLite veritabanında güvenle saklar.

---

## Özellikler

<<<<<<< HEAD
- 6 Ayrı Kategori:  Oyunlar,  Filmler,  Diziler,  Animeler,  Mangalar,  Kitaplar
- Detaylı Takip (HLTB Tarzı): Durumlar (*Devam Ediyor, Bitirdim, Planlıyorum, Beklemede, Bıraktım*), başlangıç/bitiş tarihleri, otomatik gün hesabı, saat/bölüm/sayfa ilerleme çubuğu, 0–10 puanlama, favoriler ve kişisel notlar.
- Kapak Görselleri (Online + Offline):
  - Steam, iTunes, TVMaze, Jikan (Anime/Manga) ve Open Library üzerinden tek tıkla otomatik kapak ve bilgi arama.
=======
- **6 Ayrı Kategori:**  Oyunlar,  Filmler,  Diziler,  Animeler,  Mangalar,  Kitaplar
- **Detaylı Takip (HLTB Tarzı):** Durumlar (*Devam Ediyor, Bitirdim, Planlıyorum, Beklemede, Bıraktım*), başlangıç/bitiş tarihleri, otomatik gün hesabı, saat/bölüm/sayfa ilerleme çubuğu, 0–10 puanlama, favoriler ve kişisel notlar.
- **Kapak Görselleri (Dikey Öncelikli · Online + Offline):**
  - Steam dikey kütüphane afişleri + Wikipedia kutu kapakları, Google Books + Open Library, iTunes + Wikipedia afişleri, TVMaze ve Jikan (Anime/Manga) üzerinden dikey (`yükseklik > genişlik`) kapakları öncelikli olarak arar.
>>>>>>> ff46f80 (feat: add MAL sync, WebView2 desktop widget, custom search, vertical covers, episode heatmap, YouTube archive & GIF vault)
  - Seçilen kapaklar otomatik olarak yerel `data/covers/` klasörüne önbelleklenir.
  - PC'den resim seçme, `Ctrl+V` ile görsel yapıştırma veya URL girme desteği; kapak yoksa kategoriye özel otomatik afiş oluşturulur.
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

##  Kurulum ve Çalıştırma

### Gereksinimler
- **Python 3.10 veya üzeri** (herhangi bir `pip install` gerekmez, sadece Python standart kütüphanelerini kullanır)

### Windows'ta Başlatma
- **Masaüstü penceresi modu (önerilen):** `Baslat.bat` veya `Baslat_Sessiz.vbs` dosyasına çift tıklayın.
- **Normal tarayıcı sekmesi modu:** `Tarayicida_Ac.bat` dosyasına çift tıklayın.
- **Masaüstü Widget:** `Widget_Baslat.bat` dosyasına çift tıklayın (eksikse `pywebview` paketini otomatik kurar; kurulamazsa kompakt Edge pencere yedeğiyle açar). Kurulum sonrası sessiz başlatmak için `Widget_Baslat_Sessiz.vbs` kullanabilirsiniz.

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
