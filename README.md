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
Eğitim verisi: TrashNet, kampüs zeminleriyle üretilen sentetik görüntüler ve kampüste/evde çekilen 523 özgün fotoğraf.
Model fotoğrafın yalnızca ortasındaki kareye (çerçeve) bakar.

| Ölçüm | Değer |
|---|---|
| Özgün fotoğraflarda nesne bazlı 3 katlı çapraz doğrulama | %53,7 (27/46 atık) |
| Yalnızca kampüs fotoğrafları | %59,4 |
| TrashNet test kümesi | %83,2 |
| CPU tahmin süresi | ~145 ms |

Fotoğraflar sunucuda saklanmaz; giriş gerekmez.

## Yerelde çalıştırma
```
pip install -r requirements.txt
streamlit run app.py
```
Bu depo yalnızca uygulamayı içerir. Veri hazırlama, eğitim ve değerlendirme kodları proje klasöründedir.
