# Sınav ve çözüm ekleme

Bu işlem, dosya depoda zaten varsa da uygulanır. [Ders standardı](COURSE-STANDARD.md) dosya düzenini tanımlar.

1. PDF veya görseli aç. İçerik özetiyle mükerrer dosyaları bul. Dönemi, sınavı, kitapçığı, sayfa aralığını ve çözümün kaynağını kontrol et. Kişisel bilgileri yayımlamadan önce yetkiyi doğrula.
2. Özgün dosyaları koru. Yeni dosyaları `exams/archive/` altına koy. İlk materyalini alan ve henüz `course.json` içermeyen depoda README'ye kaynak ve kapsam ekle. Etkileşimli yayın için [ders kurulumunu](AGENT-MIGRATION-PROMPT.md) ayrıca planla. Boş ders veya uydurma soru üretme.
3. Etkin derste `course.json` içinde ilgili bölümden dosyalara bağlan. `exams/questions.json` içindeki `papers[]` kaydına `file`, varsa `solutionFile` ve çözümün kimden geldiğini, kapsadığı kitapçığı belirten `note` yaz. Öğrenci çözümünü başlıkta da belirt. Sadece üretilmiş README'yi düzenlemek bu bilgiyi korumaz.
4. Her kitapçığı sayfa sayfa karşılaştır. Her farklı soruya sabit kimlik, kitapçık grubu, numara, `paper` (dosya yolu ve `#page=N`), gerçek derslere bağlı `topics` ve aranabilir özet ekle. Aynı soruyu çoğaltma. Kaynak eşleşmelerini not et. Soru kırpımlarında öğrenci bilgileri bulunmasın.
5. Doğrulanmış çoktan seçmelilerde seçenekleri kaynak sırasıyla, sıfır tabanlı `answer` ve açıklamalı `why` ile kaydet. Klasik sorularda ipucu ve çözüm ekle. Cevabı doğrulanmamış soruyu özgün görsel ve konu etiketiyle açık soru olarak sun. Eksik varsayımı veya çelişkiyi açıkça belirt. Okunamayan ya da yalnızca arşivlenmesi istenen materyalin nedenini `papers[].note` içinde `Arşiv:` ile başlayan bir açıklamayla kaydet.
6. AkdenizOS/.github deposunun güncel kopyasındaki aracı kullan. Ders kökünde `tool` değişkenine aracın tam yolunu ver.

```sh
python3 "$tool" index .
python3 "$tool" exam-readme .
python3 "$tool" index .
python3 "$tool" validate . --exam-base HEAD
```

7. Dosya ve soru sayılarını kaynakla karşılaştır. Yeni sınavın grup bağlantısını, görseli, yanıt açılımını ve ilgili konu sekmesini yerelde doğrula. Yayın istenmişse gönderimden sonra CI ve canlı sayfayı kontrol et. Çözümsüz soruları, yalnız arşivlenen materyalleri ve kalan eksikleri belirt.

`--exam-base` verilen Git revizyonuna göre eklenen sınav ve çözüm dosyalarını denetler. Bu denetim en az bir bağlantılı soru veya açık bir arşiv gerekçesi arar. Kitapçık tamlığı ve cevap doğruluğu kaynak üzerinden ayrıca kontrol edilir.
