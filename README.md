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

**Model:** ImageNet ile önceden eğitilmiş MobileNetV2, iki aşamalı transfer öğrenmeyle 5 sınıfa uyarlandı.
Eğitim verisi: TrashNet, kampüs zeminleriyle üretilen sentetik görüntüler ve kampüste/evde çekilen 549 özgün fotoğraf.
Model fotoğrafın yalnızca ortasındaki kareye (çerçeve) bakar.

| Ölçüm | Değer |
|---|---|
| Özgün fotoğraflarda nesne bazlı 3 katlı çapraz doğrulama | %54,6 (28/48 atık) |
| Yalnızca kampüs fotoğrafları | %63,1 |
| TrashNet test kümesi | %84,0 |
| CPU tahmin süresi | ~200 ms |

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
