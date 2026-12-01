"""Proje genel ayarları: sınıflar, Sıfır Atık kutu renkleri, yollar ve hiperparametreler."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"            # kaynak görüntüler (trashnet/, kampus/)
SPLIT_DIR = DATA_DIR / "split"        # train/ val/ test/ (prepare_data.py üretir)
OUT_DIR = ROOT / "outputs"
MODEL_DIR = ROOT / "models"

# Proje sınıfları (öneri formu H1) ve Sıfır Atık Yönetmeliği (2019) kutu renkleri
CLASSES = ["plastik", "kagit_karton", "cam", "metal", "diger"]
CLASS_LABELS_TR = {
    "plastik": "Plastik",
    "kagit_karton": "Kâğıt-Karton",
    "cam": "Cam",
    "metal": "Metal",
    "diger": "Diğer",
}
BIN_COLORS = {  # (kutu adı, HEX)
    "plastik": ("Sarı kutu", "#F2C200"),
    "kagit_karton": ("Mavi kutu", "#1E5AA8"),
    "cam": ("Yeşil kutu", "#2E8B3E"),
    "metal": ("Açık gri kutu", "#B8BCC2"),
    "diger": ("Koyu gri kutu", "#4A4D52"),
}

# TrashNet (Yang ve Thung, 2016) sınıflarının proje sınıflarına eşlenmesi
TRASHNET_MAP = {
    "plastic": "plastik",
    "paper": "kagit_karton",
    "cardboard": "kagit_karton",
    "glass": "cam",
    "metal": "metal",
    "trash": "diger",
}

IMG_SIZE = 224
BATCH_SIZE = 32
SEED = 42
SPLIT_RATIOS = (0.70, 0.15, 0.15)  # eğitim / doğrulama / test
IMG_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
