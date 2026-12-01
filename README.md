# Derin Öğrenme ile Kampüs Atıklarının Görüntü Tabanlı Sınıflandırılması

Mersin Üniversitesi Bilgisayar Mühendisliği – Bitirme Ödevi (Zeynep Betül Yılmaz)
Danışman: Arş. Gör. Dr. Semih Kahveci

Vize aşaması: İP1 (sistem tasarımı), İP2 (veri seti hattı), İP3 (MobileNetV2 eğitimi + demo).

## Klasör yapısı

```
config.py               sınıflar, kutu renkleri, hiperparametreler
src/prepare_data.py     İP2: kopya ayıklama, aynı-nesne gruplama, %70/15/15 gruplu bölme
src/train.py            İP3: MobileNetV2 transfer öğrenme (dondurulmuş + ince ayar)
src/evaluate.py         İP3: doğruluk, F1, karışıklık matrisi, CPU tahmin süresi
app.py                  vize demosu (Streamlit, telefondan kamera ile)
colab_egitim.ipynb      aynı adımların Google Colab (GPU) sürümü
data/raw/trashnet/      TrashNet (Yang ve Thung, 2016) – destek veri
data/raw/kampus/        kampüs fotoğrafları + etiket_notlari.csv (fotoğraflar zip'te yok: tools/restore_kampus.py)
outputs/                metrikler, grafikler, günlükler
models/                 eğitilmiş model (.keras)
```

## Çalıştırma

```bash
pip install -r requirements.txt
python src/prepare_data.py      # veri setini hazırlar ve böler
python src/train.py             # modeli eğitir  (CPU ~20-30 dk, Colab GPU ~3-5 dk)
python src/evaluate.py          # test kümesinde ölçer
streamlit run app.py            # demo
```

TrashNet'i indirmek için: `git clone https://github.com/garythung/trashnet` → `data/dataset-resized.zip`
dosyasını açıp içindeki 6 klasörü `data/raw/trashnet/` altına koyun.

Kampüs fotoğrafları eklendiğinde aynı üç komut yeniden çalıştırılır; tüm tablo ve grafikler güncellenir.

## Kampüs verisi ve İP4

```bash
python tools/restore_kampus.py <telefon fotoğraflarının klasörü>   # kampüs fotoğraflarını etiketlerine göre yerleştirir
python src/make_composites.py --per-image 4                        # sentetik zemin görüntüleri
python src/cv_kampus.py --arch mobilenetv2                         # kampüs çapraz doğrulaması (efficientnetb0, resnet50)
python src/train_final.py                                          # uygulamanın kullandığı son model
```

ResNet50/EfficientNetB0 ağırlıkları için önce `tools/convert_resnet50.py` ve `tools/convert_effnetb0.py` çalıştırılır
(ya da internet erişimi olan bir ortamda Keras'ın resmi `weights="imagenet"` seçeneği kullanılabilir).
