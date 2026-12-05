# monetivision.com
Statik site (HTML/CSS/JS, derleme gerektirmez). Marka: /workspace/monetivision/brand/BRAND_KIT.md (tokens.css + Anton/Oswald/Inter).
- Yazılar: `python3 scripts/build_feed.py` → `data/articles.json` (kaynak https://monetivision.substack.com/feed, Chrome User-Agent; 403 olursa arşiv API, o da olmazsa rss2json). Getirilemezse betik sıfırdan farklı çıkar.
- GitHub Actions (`.github/workflows/update-feed.yml`) 6 saatte bir akışı yeniler.
- Temel Eğitim Seti: `/egitim/` (form, Substack `POST /api/v1/free?nojs=true`, yeni sekme) → `/egitim/indir/`. Aydınlatma: `/kvkk/`. İndirme geçici olarak kapalı; güncellenmiş sürüm bu sayfada duyurulacak.
- Önizleme: `python3 -m http.server` → http://localhost:8000
