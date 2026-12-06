# monetivision.com
Statik site (HTML/CSS/JS, derleme gerektirmez). Yazı tipi: self-hosted Ysabeau Office (latin + latin-ext, `assets/fonts/`, SIL OFL). Renkler: `assets/tokens.css`.
- Yazılar: `python3 scripts/build_feed.py` → `data/articles.json`. Önce Substack RSS ve arşiv. Actions IP'si 403 verirse önbelleksiz feed2json. toptal ve rss2json tek başına, dosyayla aynı bayat listeyle başarı sayılmaz; ancak dosyadan daha yeni bir yazı getirirlerse ya da ikisi aynı en yeni yazıda birleşirse kullanılır. Kaynak yoksa ya da önbellek bayatsa betik 1 ile çıkar, dosya değişmez.
- GitHub Actions (`.github/workflows/update-feed.yml`) 6 saatte bir ve pazar 09:20 TSİ'de akışı yeniler.
- Temel Eğitim Seti: `/egitim/` (form, Substack `POST /api/v1/free?nojs=true`, yeni sekme) → `/egitim/indir/`. Aydınlatma: `/kvkk/`. PDF'ler `assets/egitim/v3/` (Cilt 1 56 sayfa, Cilt 2 52 sayfa).
- Önizleme: `python3 -m http.server` → http://localhost:8000
