"""Ayrıştır – kampüs kutularına yapıştırılan QR etiketleri.

Etiketteki kod, kutunun türünü ve konumunu taşır ve gizli bir anahtarla (KUTU_SIRRI) imzalanır;
böylece kimse tahminle "cam kutusu" etiketi üretemez. Kod bir web adresidir:
    https://ayristir.streamlit.app/?k=<kutu kimliği><tür harfi><imza>   (konum yalnızca etikette yazılıdır)
Telefonun normal kamerasıyla okutulursa uygulama açılır ve kutuyu tanıtır. Puan için ise etiket,
atığın fotoğrafından sonra uygulamanın içindeki canlı kamerayla çekilir (bkz. app.py).
"""
from __future__ import annotations

import hashlib
import hmac
import io
import os
import secrets
import urllib.parse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

TABAN_URL = "https://ayristir.streamlit.app"
FONT = Path(__file__).resolve().parent / "assets" / "font"
HARF = {"plastik": "p", "kagit_karton": "k", "cam": "c", "metal": "m", "diger": "d"}
TUR = {v: k for k, v in HARF.items()}
ALFABE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # karışan harfler (0/O, 1/I) yok


def anahtar(secrets_obj=None) -> bytes | None:
    """İmza anahtarı: Streamlit secrets ya da ortam değişkeni KUTU_SIRRI. Yoksa None (etiket üretilemez)."""
    v = None
    try:
        v = secrets_obj.get("KUTU_SIRRI") if secrets_obj is not None else None
    except Exception:
        pass
    v = v or os.environ.get("KUTU_SIRRI")
    return hashlib.sha256(("ayristir-kutu:" + v).encode()).digest() if v else None


def _imza(k: bytes, govde: str) -> str:
    return hmac.new(k, govde.encode(), hashlib.sha256).hexdigest()[:10]  # 40 bit: tahminle üretilemez


def kod_uret(k: bytes, tur: str, kid: str | None = None) -> str:
    """Kısa kod: 5 karakter kutu kimliği + tür harfi + 10 karakter imza (QR seyrek kalır, uzaktan okunur)."""
    kid = kid or "".join(secrets.choice(ALFABE) for _ in range(5))
    govde = kid + HARF[tur]
    return govde + _imza(k, govde)


def kod_coz(k: bytes | None, kod: str) -> dict | None:
    """İmzası doğruysa {"id", "tur"}; değilse None."""
    if not k or not kod or len(kod) != 16:
        return None
    govde, imza = kod[:6], kod[6:]
    if not hmac.compare_digest(_imza(k, govde), imza) or govde[5] not in TUR:
        return None
    return {"id": govde[:5], "tur": TUR[govde[5]]}


def adres(kod: str, taban: str = TABAN_URL) -> str:
    return f"{taban}/?k={kod}"


def adresten_kod(metin: str) -> str | None:
    """QR'dan okunan metin: tam adres ya da yalnızca kod."""
    if not metin:
        return None
    if "k=" in metin:
        q = urllib.parse.urlparse(metin).query
        v = urllib.parse.parse_qs(q).get("k")
        return v[0] if v else None
    return metin.strip()


def qr_oku(img: Image.Image) -> list[str]:
    """Fotoğraftaki QR kodlarının metinleri (OpenCV). Küçük ya da eğik etiketler için iki okuyucu,
    büyütme ve kontrast iyileştirme sırayla denenir; ilk bulunan döner."""
    import cv2

    sonuc = _qr_oku(img)
    if not sonuc:  # ön kamera ya da tarayıcı fotoğrafı aynalamış olabilir: QR aynada okunmaz
        from PIL import ImageOps
        sonuc = _qr_oku(ImageOps.mirror(img))
    return sonuc


def _qr_oku(img: Image.Image) -> list[str]:
    import cv2

    g0 = np.asarray(img.convert("L"))
    if max(g0.shape) > 1600:  # çok büyük fotoğrafı küçült (hız)
        f = 1600 / max(g0.shape)
        g0 = cv2.resize(g0, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    okuyucular = [cv2.QRCodeDetector()]
    if hasattr(cv2, "QRCodeDetectorAruco"):
        okuyucular.append(cv2.QRCodeDetectorAruco())
    for olcek in (1.0, 2.0, 3.0):
        g = g0 if olcek == 1.0 else cv2.resize(g0, None, fx=olcek, fy=olcek, interpolation=cv2.INTER_CUBIC)
        for a in (g, clahe.apply(g)):
            for det in okuyucular:
                try:
                    ok, metinler, _, _ = det.detectAndDecodeMulti(a)
                    bulunan = [m for m in (metinler if ok else []) if m]
                    if not bulunan:
                        m, _, _ = det.detectAndDecode(a)
                        bulunan = [m] if m else []
                except cv2.error:
                    bulunan = []
                if bulunan:
                    return bulunan
    return []


def _font(boyut, kalin=False):
    try:
        return ImageFont.truetype(str(FONT / ("DejaVuSans-Bold.ttf" if kalin else "DejaVuSans.ttf")), boyut)
    except OSError:
        return ImageFont.load_default()


def etiket_pdf(etiketler: list[dict], renkler: dict, adlar: dict, kutu_adlari: dict) -> bytes:
    """A4 sayfalara 2x3 etiket (300 dpi). etiketler: [{"kod", "tur", "konum"}]."""
    import qrcode

    W, H = 2480, 3508
    ew, eh, bosluk = 1140, 1020, 50
    x0, y0 = (W - 2 * ew - bosluk) // 2, 150
    sayfalar = []
    for s in range(0, len(etiketler), 6):
        sayfa = Image.new("RGB", (W, H), "white")
        d = ImageDraw.Draw(sayfa)
        for i, e in enumerate(etiketler[s:s + 6]):
            x, y = x0 + (i % 2) * (ew + bosluk), y0 + (i // 2) * (eh + bosluk)
            renk = renkler[e["tur"]]
            koyu_yazi = e["tur"] in ("plastik", "metal")
            d.rounded_rectangle((x, y, x + ew, y + eh), 40, outline="#9aa39d", width=4)  # kesim çizgisi
            d.rounded_rectangle((x, y, x + ew, y + 200), 40, fill=renk)
            d.rectangle((x, y + 150, x + ew, y + 200), fill=renk)
            yc = "#14201a" if koyu_yazi else "white"
            d.text((x + 50, y + 40), f"{kutu_adlari[e['tur']].upper()}", font=_font(78, True), fill=yc)
            d.text((x + 52, y + 128), adlar[e["tur"]], font=_font(44), fill=yc)
            q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=16, border=2)
            q.add_data(adres(e["kod"]))
            q.make(fit=True)
            qi = q.make_image(fill_color="black", back_color="white").convert("RGB")
            qb = 600
            qi = qi.resize((qb, qb), Image.NEAREST)
            sayfa.paste(qi, (x + (ew - qb) // 2, y + 215))
            d.text((x + ew // 2, y + 845), "Atığı attıktan sonra Ayrıştır'ın kamerasıyla bu etiketi çek",
                   font=_font(30, True), fill="#0e5a3a", anchor="mm")
            d.text((x + 50, y + 895), f"Konum: {e['konum']}"[:52], font=_font(38, True), fill="#14201a")
            d.text((x + 50, y + 955), f"Kutu kodu: {e['kod'][:5]} · ayristir.streamlit.app", font=_font(34), fill="#5b6b62")
        d.text((x0, H - 100), "Etiketleri kesim çizgisinden kesin; kutunun kapağına ya da ön yüzüne, düz ve görünür biçimde yapıştırın.",
               font=_font(38), fill="#5b6b62")
        sayfalar.append(sayfa)
    b = io.BytesIO()
    sayfalar[0].save(b, "PDF", resolution=300, save_all=True, append_images=sayfalar[1:])
    return b.getvalue()
