# AkdenizOS Course Standard (v2)

Bu belge, **AkdenizOS** altındaki tüm ders repolarının klasör düzenini, veri şemalarını, ders yazım kurallarını ve `akdenizos.org/lec/` okuyucusuyla çalışma sözleşmesini tanımlar. Hem öğrenciler hem de otomatik dönüşüm/üretim yapan agent'lar için tek geçerli kaynaktır.

> **Temel ilke:** Ders reposu dersin kendisidir (içerik ve veri). Repoda `/lab` klasörü bulunmaz; üniversite laboratuvar föyleri `assignments/` altında yaşar. `akdenizos.org/lec/` ise doğrudan reponun `course.json`, `lessons/`, `exams/`, `assignments/` ve `resources/` içeriğini okuyan etkileşimli platformdur.

---

## 1. Standart Repo Klasör Düzeni

İçerik barındıran her ders reposunun kök dizini yalnızca şu öğelerden oluşur:

```text
<KOD>-<Ders-Adi>/
├── README.md            # Standart ders tanıtımı, akdenizos.org/lec/<slug>/ linki, klasör haritası
├── course-info.md       # Hoca, değerlendirme, haftalık syllabus, kaynak kitaplar, terimler
├── course.json          # Dersin tek manifest'i (schemas/course.schema.json)
├── search.json          # Otomatik üretilen arama dizini (akdenizos_lec.py index; elle düzenlenmez)
├── lessons/             # Konu anlatımları (.html etkileşimli ders veya .md ders notu)
│   ├── assets/          # Yalnızca ders içi diyagram/görseller (sınav kırpmaları exams/crops/ altındadır)
│   └── <slug>.html|.md
├── exams/               # Tüm sınavların ve soruların tek adresi
│   ├── README.md        # Sınav arşivi ve soru özeti
│   ├── archive/         # Orijinal ham PDF / fotoğraf sınav kâğıtları (2021-2022/final.pdf vb.)
│   ├── crops/           # Soru bazlı kırpılmış görseller (.webp önerilir; .png/.jpg kabul edilir)
│   └── questions.json   # Tek birleşik soru bankası + ham sınav arşivi listesi (schemas/questions.schema.json)
├── assignments/         # Ödevler, üniversite lab föyleri, projeler ve öğrenci çözümleri
└── resources/           # Slaytlar, kitaplar, kodlar, video notları, resmi syllabus PDF'i
    ├── slides/          # (veya dönem klasörleri: 2026-2027-fall/)
    ├── code/
    ├── books/
    └── videos/
```

### Klasör Kuralları
- **Yasak kök öğeleri:** `lab/` klasörü, kökte dağınık PDF'ler (`A.pdf` vb.), repoya kopyalanmış `dizin.py` / `olustur.py` scriptleri, `Lectures/`, `Exams/`, `Assignments/` gibi PascalCase klasörler.
- **İzin verilen meta dosyalar:** `.gitignore`, `.gitattributes`, `.github/`, `LICENSE`, `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`.
- **Dosya adları:** Küçük harf, ASCII, `kebab-case` (yeni dosyalarda boşluk ve Türkçe karakter kullanılmaz).
- **Boş repolar (`empty`):** İçinde henüz ders materyali olmayan repolara uydurma ders veya sınav yazılmaz; yalnızca standart `README.md` bulundurulur.

---

## 2. `course.json` Manifest Sözleşmesi

`course.json`, `akdenizos.org/lec/<slug>/` sayfasının giriş noktasıdır. Tam şema: `schemas/course.schema.json`.

### Zorunlu Alanlar
- `version`: `2`
- `code`: `"CSE 301"` (ders kodu, boşluklu büyük harf)
- `slug`: `"cse-301"` (URL slug'ı: `akdenizos.org/lec/<slug>/`)
- `repo`: `"CSE-301-Algorithms"` (GitHub repo adı)
- `title`: `"Algorithms"`
- `program`: `"cse"` veya `"aie"`
- `year`: `1 | 2 | 3 | 4`
- `lead`: Ders ana sayfasındaki 1–2 cümlelik özet
- `parts`: Dönem sırasıyla (Vize → Vize tekrarı → Final → Final tekrarı → varsa ek gruplar) ünite listesi

### Opsiyonel Alanlar
- `start`: Ana sayfadaki birincil buton (`{ "title": "İlk dersten başla", "page": "?konu=asymptotics" }`)
- `questions`: `"exams/questions.json"` (varsa Soru Bankası & Çıkmışlar modunu otomatik açar)
- `resources`: Ders ana sayfasında listelenecek öne çıkan kaynaklar (`[{ "group", "title", "file" }]`)
- `assignments`: Ders ana sayfasında listelenecek ödev/lab föyleri (`[{ "title", "file" }]`)

### `parts[].items[]` Öğe Türleri (`kind`)
Her öğe tek bir tür taşır ve ortak okuyucu buna göre açar:

| `kind` | Zorunlu alanlar | Açılış adresi | Kullanım |
|---|---|---|---|
| `lesson` | `slug`, `file` (`lessons/<slug>.html`), `title` | `?konu=<slug>` | Etkileşimli HTML konu anlatımı (`Lab.stepper`, `.quiz`, `data-exam-ref`) |
| `note` | `file` (`.md`), `title` | `?not=<file>` | Markdown ders/bölüm notu; `topic` alanı `questions.json` ile eşleşirse üstte **Not \| Sorular (N)** sekmesi otomatik çıkar |
| `html-note` | `file` (`.html`), `title` | `?not=<file>` | Görselli bağımsız HTML not (örn. video notları); `langs: [{ label, file }]` verilirse dil sekmesi otomatik çıkar |
| `questions` | `title`, opsiyonel `hash` (`havuz`, `kitap`, `2021-2022-final` vb.) | `?sorular` veya `?sorular#<hash>` | Soru bankasının belirli bir grubuna/konusuna doğrudan giriş |
| `file` | `file`, `title` | GitHub blob/raw linki | Ham PDF, notebook, kod veya dış dosya |

---

## 3. `exams/questions.json` — Tek Birleşik Sınav ve Soru Şeması

Aynı soru asla iki yere yazılmaz. Hem çoktan seçmeli havuz soruları (`type: "mcq"`), hem kırpılmış görselli klasik sınav soruları (`type: "open"`), hem de ham PDF sınav arşivi (`papers[]`) tek dosyada tutulur. Tam şema: `schemas/questions.schema.json`.

Yeni sınavlar ve çözümler için [sınav ekleme adımlarını](EXAMS.md) uygula.

### Kademeli Zenginleştirme (PDF / Görsel vs. JSON)
1. **Seviye 1 — Ham Arşiv:** Sınav PDF/fotoğrafı `exams/archive/` altına konur ve `papers[]` listesine eklenir. Anında Sınav Arşivi'nde görünür.
2. **Seviye 2 — Kırpılmış Görsel + Konu Etiketi:** PDF'ten soru kırpılıp `exams/crops/<id>.webp` olarak kaydedilir ve `questions[]` içine `type: "open"`, `image`, `paper` (`exams/archive/...pdf#page=N`), `topics: ["<lesson-slug>"]` ve kısa `summary` eklenir. Metni baştan yazmadan bile konu bazlı filtreleme, arama ve ilgili ders sonunda otomatik listeleme çalışır.
3. **Seviye 3 — Tam Çözümlü / Etkileşimli:** Aynı kayda `stem` (LaTeX), `hints[]`, `solution` / `solutionHtml` eklenir; MCQ sorularda `options[]`, `answer`, `why`, `sources[]` bulunur.

### Ders İçi Çıkmış Soru Referansı (`data-exam-ref`)
Bir konu anlatımının (`lessons/<slug>.html`) tam ortasına belirli bir çıkmış soruyu yerleştirmek için HTML kopyalanmaz; yalnızca şu etiket yazılır:

```html
<div data-exam-ref="2021-2022-final-q2"></div>
```

- Okuyucu bu kimliği `exams/questions.json`'dan çekip standart `box--exam` kutusu olarak render eder (kırpılmış görsel + büyütme + orijinal PDF sayfa linki + soru metni + İpucu/Çözüm açılır kutuları).
- Dersin sonunda, `topics` dizisinde o dersin `slug`'ı bulunan ama yukarıda `data-exam-ref` ile gösterilmemiş diğer tüm çıkmış sorular otomatik olarak **"Bu konunun diğer çıkmış soruları"** bölümünde listelenir.

---

## 4. Etkileşimli Ders Yazım Sözleşmesi (`lessons/<slug>.html`)

- Her ders dosyası **yalnızca** şu blokları içerir (tam `<html>`/`<head>`/`<body>` kabuğu yoktur):
  1. Opsiyonel `<style>...</style>` (yalnızca `var(--...)` tema token'ları; asla ham hex renk yok!)
  2. `<header class="lesson-head">...</header>` (sınav etiketi `chip--vize`/`chip--final`, slayt/kaynak linkleri, `<h1>`, kısa `<p class="lead">`)
  3. `<article class="lesson">...</article>` (7–11 adet `<section class="lsec" id="..." data-min="4">`)
  4. Opsiyonel `<script>...</script>` (`Lab.stepper`, `Lab.arrayView`, `Lab.codeView`, inline SVG/Canvas — tema değişimi için `lab:theme` / `lec:theme` olayını dinler, quiz kurulumu sonrası için `article` üzerinde `lab:ready` olayını dinler)
- **Kutu sınıfları:** `box--rule`, `box--intuition`, `box--example`, `box--trap`, `box--exam`.
- **Kendini dene sorusu:** Her `.quiz` benzersiz bir `id` taşır, tüm seçenekler `<span class="why">...</span>` açıklaması içerir ve kendi başına çalışabilir (karışık teste alınabilmesi için tüm girdiler `.quiz` içinde verilir).
- **Matematik:** KaTeX auto-render (`$...$` satır içi, `$$...$$` blok). HTML metinde `<` ve `>` yerine `&lt;` ve `&gt;`.
- **İç linkler:** Başka bir derse bağlantı `<slug>.html` veya `?konu=<slug>` şeklinde; ders içi görseller `assets/<dosya>` şeklinde verilir (`reader.js` otomatik çözer).
- **Slug kalıcılığı:** Öğrenci ilerlemesi tarayıcıda `<course>/<slug>` altında tutulduğu için bir dersin `slug`'ı yayınlandıktan sonra değiştirilmez.

### Pedagojik Kurallar
- Kısa, doğrudan Türkçe; İngilizce sınav terimi ilk geçtiği yerde Türkçe açıklamasıyla birlikte verilir.
- Her bölüm tek bir fikre odaklanır (3–6 dk): somut küçük örnekle başla → tahminde bulun → adım adım izle → genel kural/doğruluk/maliyet → kontrol sorusu.
- Animasyon kareleri elle yazılmak yerine algoritmanın gerçek JS çalıştırmasından üretilir.
- Doğrulanmış Akdeniz Üniversitesi çıkmış soruları `exams/questions.json`'da kaynak PDF ve yıl/soru numarasıyla tutulur; uydurma/türetilmiş sorular "Alıştırma" olarak açıkça etiketlenir.

---

## 5. Merkezi Doğrulama ve Dizin Üretimi

Her repoya `dizin.py` veya `olustur.py` kopyalanmaz. Tüm doğrulama ve dizin üretimi `AkdenizOS/.github/tools/akdenizos_lec.py` üzerinden yapılır:

```bash
# 1. Arama dizinini (search.json) üret
python3 /path/to/.github/tools/akdenizos_lec.py index .

# 2. Repoyu tüm standart kurallarına göre doğrula (0 hata şarttır)
python3 /path/to/.github/tools/akdenizos_lec.py validate .
```

CI için her ders reposunda `.github/workflows/course-check.yml` dosyası merkezi reusable workflow'u çağırır:

```yaml
name: Course Standard Check
on: [push, pull_request]
jobs:
  check:
    uses: AkdenizOS/.github/.github/workflows/course-check.yml@main
```

---

## 6. Agent Dönüşüm Checklist'i (Bir Repoyu Standarda Geçirirken)

1. Mevcut dosyaları incele; hiçbir orijinal PDF, ödev veya ders materyalini silme.
2. Kök dizini standart 6 öğeye düzenle (`README.md`, `course-info.md`, `course.json`, `search.json`, `lessons/`, `exams/`, `assignments/`, `resources/`). Eski `lab/` varsa `lessons/` olarak taşı, `lab/exam-papers/` görsellerini `exams/crops/` altına taşı.
3. Sınav PDF'lerini `exams/archive/` altında düzenle; `exams/questions.json` dosyasını oluştur (`papers[]` + varsa kırpılmış/çoktan seçmeli `questions[]`).
4. Ders içi çıkmış soruları mümkün olan her yerde `exams/questions.json` + `<div data-exam-ref="...">` yapısına bağla; kırık görsel/PDF/ders linklerini düzelt.
5. `course.json` manifest'ini oluştur (`version: 2`, tüm üniteler, dersler, notlar, soru bankası ve kaynak bağlantıları).
6. Eski repoya özel `dizin.py`, `olustur.py`, `lab/README.md` dosyalarını kaldır.
7. `akdenizos_lec.py index .` ve `akdenizos_lec.py validate .` çalıştır; **0 hata** almadan işi bitirme.
8. `AkdenizOS.github.io` üzerinde `akdenizos_lec.py sync-site` çalıştırarak `lec/<slug>/index.html` ve kataloğu güncelle.
