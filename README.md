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

## Hesap ve oyunlaştırma (isteğe bağlı)
- Takma ad + 4 haneli PIN ile hesap (kişisel veri yok), isteğe bağlı fakülte.
- Puan, sonuçtan sonra **"kutuya attım"** onayıyla kazanılır; aynı fotoğraf iki kez sayılmaz, saatte en fazla 30 atık.
- Seviyeler: Tohum → Filiz → Fidan → Ağaç → Koru → Orman → Ekosistem; temalar: kampüs, orman, deniz; 8 rozet.
- Kampüs ormanı: herkesin attığı her 10 atık bir ağaç; fakülteler yarışı ve ilk 10.
- Hesabı olanların "sonuç yanlış" geri bildirimleri (izin verilirse fotoğrafıyla) yeni eğitim verisi adayı olarak saklanır.
- Kalıcı kayıt için Supabase: bkz. `SUPABASE_KURULUM.md`. Bağlanmazsa geçici SQLite ile çalışır.

## Yerelde çalıştırma
```
pip install -r requirements.txt
streamlit run app.py
```
Bu depo yalnızca uygulamayı içerir. Veri hazırlama, eğitim ve değerlendirme kodları proje klasöründedir.
