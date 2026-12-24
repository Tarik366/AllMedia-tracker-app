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
