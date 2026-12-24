# 🧩 Medya Günlüğü — Eklenti Geliştirme Rehberi

Medya Günlüğü **2 çeşit eklenti** destekler:
1. **JSON Eklentileri (`type: "cosmetic"`)** — Renk teması, duvar kağıdı, yazı tipi, kategori ikon/renkleri, ekstra ödül/arama şablonları ve özel CSS. Kod gerektirmez, tek `.json` dosyası olarak paylaşılabilir.
2. **Python Eklentileri (`type: "python"`)** — Olay kancaları (*hooks*), özel REST API uç noktaları, eklentiye özel ayarlar ve opsiyonel `ui.js` arayüz modülleri.

## Klasör Yapısı
- `plugins/` → Uygulama ile gelen dahili örnek eklentiler.
- `data/plugins/` → Senin oluşturduğun veya `.json` / `.zip` olarak yüklediğin kullanıcı eklentileri (`git pull` ile silinmez).

---

## 1) Kozmetik JSON Eklentisi Şablonu (`data/plugins/benim-temam.json`)

```json
{
  "id": "benim-temam",
  "name": "Benim Özel Temam",
  "version": "1.0.0",
  "author": "Adın",
  "icon": "🎨",
  "type": "cosmetic",
  "exclusive_theme": true,
  "description": "Kısa tema açıklaması",
  "theme": {
    "variables": {
      "--bg-base": "#0b1020",
      "--bg-elevated": "#121a30",
      "--bg-card": "#18223d",
      "--accent": "#38bdf8",
      "--accent-2": "#a855f7",
      "--text-main": "#f8fafc",
      "--radius-md": "12px"
    },
    "font_family": "'Inter', 'Segoe UI', sans-serif",
    "wallpaper_url": "",
    "wallpaper_opacity": 0.22
  },
  "categories": {
    "anime": { "icon": "🌸", "color": "#f472b6" }
  },
  "presets": {
    "award_templates": {
      "ozel_odul": {
        "label": "Özel Ödül Listem",
        "items": [
          { "icon": "👑", "title": "Yılın Favorisi" }
        ]
      }
    }
  },
  "custom_css": ".media-card:hover { transform: translateY(-4px); }"
}
```

---

## 2) Python Özellik Eklentisi Şablonu (`data/plugins/ornek-eklenti/`)

**`plugin.json`:**
```json
{
  "id": "ornek-eklenti",
  "name": "Örnek Python Eklentisi",
  "version": "1.0.0",
  "author": "Adın",
  "icon": "🐍",
  "type": "python",
  "entry": "main.py",
  "frontend_entry": "ui.js",
  "description": "Kayıt eklendiğinde özel işlem yapar.",
  "config_schema": [
    { "key": "enabled_note", "label": "Özel Mesaj", "type": "text", "default": "Merhaba!" }
  ]
}
```

**`main.py`:**
```python
def on_load(ctx):
    ctx.register_hook("entry_created", lambda entry, c: c.log(f"Eklendi: {entry['title']}"))
    ctx.register_route("GET", "/hello", lambda qs, body, c: {"ok": True, "count": len(c.list_entries())})
    ctx.add_action("hello", "Test Çalıştır", icon="⚡", method="GET", endpoint="/hello")

def on_unload(ctx):
    ctx.log("Eklenti kapatıldı.")
```

### Kullanılabilir Kancalar (*Hooks*)
- `entry_created(entry, ctx)`
- `entry_updated(entry, ctx)`
- `entry_deleted(entry_id, ctx)`
- `sync_completed(source, stats, ctx)`
- `search_results(category, query, results, ctx) -> list`

---

## 3) Gelişmiş Harici `style.css` & Vitrin Teması Mimarisi

Büyük ve kapsamlı temalarda CSS'i tek satıra sıkıştırmak yerine klasör tabanlı kozmetik eklenti oluşturabilirsin:

```
data/plugins/benim-retro-temam/
├── plugin.json      # "css_files": ["style.css"], "showcase": true
├── style.css        # 60 KB'a kadar tam kapsamlı özel CSS
└── assets/
    └── cursor.svg   # /api/plugins/<id>/assets/assets/cursor.svg olarak sunulur
```

### Temiz Kapsam & İpuçları
- Aktif kozmetik tema `body.pl-theme-<eklenti-id>` sınıfını otomatik alır; tüm kurallarını bu sınıfla başlattığında tema kapatıldığı anda sıfır stil artığı kalır.
- Animasyon/CRT titremesi kullanıyorsan `html[data-reduce-motion="1"]` ve `@media (prefers-reduced-motion: reduce)` kurallarına saygı göster.
- Ayarlar → Eklentiler'den **⬇️ JSON** tıklandığında harici `style.css` dosyası otomatik olarak tek-dosya `.json` içine gömülüp paylaşılabilir hale gelir.
- **Hazır Referans Şablonlar:** `plugins/pastel-90s-os/`, `plugins/win95-classic/`, `plugins/crt-p31-green/` ve `plugins/amber-mainframe/` klasörlerini inceleyerek 3B bevel pencereler, CRT tarama çizgileri, bölümlü ilerleme çubukları ve özel SVG imleçlerin nasıl yapıldığını görebilirsin.
