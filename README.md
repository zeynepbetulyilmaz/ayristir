# ♻️ Ayrıştır – Atığım hangi kutuya?

Atığın fotoğrafından türünü tanıyan ve atılacağı Sıfır Atık kutusunu rengiyle gösteren web uygulaması.
Mersin Üniversitesi Bilgisayar Mühendisliği bitirme projesi – *Derin Öğrenme ile Kampüs Atıklarının Sınıflandırılması*
(Zeynep Betül Yılmaz, 2026).

| Sınıf | Kutu |
|---|---|
| Plastik | Sarı |
| Kâğıt-Karton | Mavi |
| Cam | Yeşil |
| Metal | Açık gri |
| Diğer (geri dönüştürülemez) | Koyu gri |

**Model:** CLIP ViT-L/14 (Apple DFN-2B, 2 milyar görüntü-metin çiftiyle önceden eğitilmiş) görüntü vektörleri üzerinde
doğrusal sınıflandırıcı (lojistik regresyon), sınıf adlarıyla metin eşleşmesi (sıfır-atış) ile birleştirildi.
Sınıflandırıcının eğitim verisi: TrashNet, kampüs zeminleriyle üretilen sentetik görüntüler ve kampüste/evde çekilen 549 özgün fotoğraf.
Model fotoğrafın yalnızca ortasındaki kareye (çerçeve) bakar.

| Ölçüm | CLIP ViT-L/14 (şimdiki) | MobileNetV2 v4 (önceki) |
|---|---|---|
| Özgün fotoğraflarda nesne bazlı 3 katlı çapraz doğrulama | **%79,6** (37/48 atık) | %54,6 (28/48 atık) |
| Yalnızca kampüs fotoğrafları | %74,6 | %63,1 |
| TrashNet test kümesi | %95,3 | %84,0 |
| CPU tahmin süresi | ~0,2–1 sn | ~0,2 sn |

Fark (tüm özgün fotoğraflar): +25 puan, %95 güven aralığı [+10,6, +37,9] (atık bazlı önyükleme).

Görüntü modelinin ağırlıkları (~1,7 GB) ilk açılışta Hugging Face'ten (`apple/DFN2B-CLIP-ViT-L-14`) indirilir;
yalnızca görüntü kısmı fp16 olarak saklanır (~580 MB). Bu ağırlıklar Apple'ın **yalnızca araştırma amaçlı** kullanıma
izin veren lisansıyla dağıtılır; uygulama ticari amaçla kullanılmamalıdır. Sınıflandırıcı katmanı: `models/clip_l14_kafa.npz`.

Fotoğraflar sunucuda saklanmaz; giriş gerekmez.

## Arayüz
- **Türkçe / English**: sağ üstteki düğmeyle dil değişir (`?lang=en` adresiyle de açılır). Metinler `dil.py` + `ceviri_en.py`;
  Streamlit'in hazır İngilizce yazıları (Upload, Take Photo…) Türkçede çevrilir.
- **Açık / koyu tema**: cihaz ayarını izler (`.streamlit/config.toml` içinde `[theme.light]` ve `[theme.dark]`).
- **Telefonda**: altta sabit "Atığını tanıt" düğmesi, kısa giriş bölümü, deneme alanı sayfanın başında.
- **Model başarımı** bölümü: yaklaşımların ve sınıfların doğruluğu, güven aralığı, sınırlılıklar.
- **Sahneler** (`sahneler.py`): Mersin kampüsünden esinlenen çizimler (Toroslar, deniz, palmiyeler, Sıfır Atık kutu seti);
  mevsim tarihe göre değişir (kışın kar, ilkbaharda çiçek, yazın güneş, sonbaharda yaprak), yılbaşı haftalarında ışık süsü.
- Simgeler: Lucide (ISC lisansı, `ikonlar.py`).

## Hesap ve oyunlaştırma (isteğe bağlı)
- Takma ad + 4 haneli PIN ile hesap (kişisel veri yok), isteğe bağlı fakülte.
- Puan: atığı **tanıtmak 5 puan** (her fotoğraf bir kez, günde en fazla 20; örnek fotoğraflar puan vermez), atığın **kutuya atıldığını
  doğrulamak 10 puan** (+ bir türü ilk kez atma bonusu 5). Kutu, canlı kamerayla çekilen QR etiketi ya da kutunun fotoğrafıyla doğrulanır
  (galeriden seçilemez, 10 dakika süre); CLIP ile kutu var mı, türü uyuşuyor mu, ekran/basılı fotoğraf mı denetlenir. Aynı atık ya da
  aynı kutu fotoğrafı iki kez sayılmaz, saatte en fazla 30 atış. Kutu fotoğrafları saklanmaz, yalnızca özet (hash) tutulur.
- Atıklar ana sayfadan ya da Hesabım sayfasından gönderilebilir; puan ve sayılar hemen güncellenir.
- Hesabım sayfası: karşılama, seviye ve tema (kampüs; Fidan'da 🌸 Bahar, Ağaç'ta 🌙 Kampüste gece açılır),
  son 14 günün grafiği, kutulara göre dağılım, rozetler, son atıklar ve fakültenin yarıştaki durumu (sıra, puan, katkı payı, fakülte ormanı).
- "Bu cihazda beni hatırla": imzalı oturum çerezi (30 gün); PIN saklanmaz.

## QR kutu etiketleri
Kampüs kutularına yapıştırılan QR etiketleri kutunun türünü kesin bildirir. Atığın fotoğrafından sonra etiket,
uygulamanın kamerasıyla çekilir: tür atığın kutusuyla aynıysa **10 puan** (etiketsiz kutuda fotoğraf doğrulamasıyla 5 puan).
Kod, kutu kimliği + tür + imzadan oluşur (`kutu_qr.py`); imza gizli anahtarla atıldığı için etiket tahminle üretilemez.
Telefonun ekranında gösterilen etiket reddedilir, aynı kişi aynı kutuyu en erken 1 dakika sonra yeniden kullanabilir.

Kurulum (Streamlit Cloud → uygulama → Settings → Secrets):
```
KUTU_SIRRI = "en az 30 karakterlik, rastgele, kimseyle paylaşılmayan bir metin"
YONETICI_PIN = "yalnızca senin bildiğin bir PIN"
```
Etiket üretmek için: `https://ayristir.streamlit.app/?yonetici=1` → PIN → tür, konum, adet → PDF'i indir, A4'e bas, kes, yapıştır.
KUTU_SIRRI değişirse eski etiketler geçersiz olur.
- Seviyeler: Tohum → Filiz → Fidan → Ağaç → Koru → Orman → Ekosistem; 8 rozet.
- Kampüs ormanı: herkesin attığı her 10 atık bir ağaç; fakülteler yarışı ve ilk 10.
- Hesabı olanların "sonuç yanlış" geri bildirimleri (izin verilirse fotoğrafıyla) yeni eğitim verisi adayı olarak saklanır.
- Kalıcı kayıt için Supabase: bkz. `SUPABASE_KURULUM.md`. Bağlanmazsa geçici SQLite ile çalışır.

## Yerelde çalıştırma
```
pip install -r requirements.txt
streamlit run app.py
```
Bu depo yalnızca uygulamayı içerir. Veri hazırlama, eğitim ve değerlendirme kodları proje klasöründedir.
