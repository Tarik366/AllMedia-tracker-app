![Static Badge](https://img.shields.io/badge/Kod-AI/Vibecoding-red?style=for-the-badge)
# Medya Günlüğü

Oynadığın oyunları, izlediğin filmleri, dizileri, animeleri ve okuduğun mangaları, kitapları tek bir yerel masaüstü uygulamasında takip etmeni sağlayan; HowLongToBeat tarzı kişisel medya günlüğü, Yıl Sonu Tier List ve The Game Awards tarzı Yılın Ödülleri uygulaması.

Tamamen bilgisayarında yerel olarak çalışır, **ekstra paket kurulumu gerektirmez** (sadece Python 3.10+ yeterlidir) ve tüm verilerini yerel bir SQLite veritabanında güvenle saklar.

---

## Özellikler

- 6 Ayrı Kategori:  Oyunlar,  Filmler,  Diziler,  Animeler,  Mangalar,  Kitaplar
- Detaylı Takip (HLTB Tarzı): Durumlar (*Devam Ediyor, Bitirdim, Planlıyorum, Beklemede, Bıraktım*), başlangıç/bitiş tarihleri, otomatik gün hesabı, saat/bölüm/sayfa ilerleme çubuğu, 0–10 puanlama, favoriler ve kişisel notlar.
- Kapak Görselleri (Online + Offline):
  - Steam, iTunes, TVMaze, Jikan (Anime/Manga) ve Open Library üzerinden tek tıkla otomatik kapak ve bilgi arama.
  - Seçilen kapaklar otomatik olarak yerel `data/covers/` klasörüne önbelleklenir.
  - PC'den resim seçme, `Ctrl+V` ile görsel yapıştırma veya URL girme desteği; kapak yoksa kategoriye özel otomatik afiş oluşturulur.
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

### Terminalden Çalıştırma (Windows / macOS / Linux)
```bash
python app.py --mode app      # Masaüstü uygulama penceresi
python app.py --mode browser  # Varsayılan tarayıcı sekmesi
python app.py --mode server   # Sadece yerel sunucu (http://127.0.0.1:47821)
```

---

##  Gizlilik ve Veriler

Uygulama ilk açıldığında veritabanını (`data/media_tracker.db`) ve kapak önbelleğini (`data/covers/`) otomatik olarak oluşturur. `data/` klasörü `.gitignore` içinde yer aldığı için kişisel kayıtlarınız GitHub'a yüklenmez; tamamen kendi bilgisayarınızda kalır.
