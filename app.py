"""Ayrıştır – yapay zekâ ile atık sınıflandırma ve geri dönüşüm yönlendirme (Streamlit web uygulaması).

Çalıştırma:  baslat.bat  (veya  python -m streamlit run app.py --server.address 0.0.0.0)
Telefondan:  "Dene" bölümündeki "Telefondan aç" sekmesindeki QR kodu okutun (aynı Wi-Fi).

Akış: fotoğraf -> EXIF yönü düzeltilir -> ortadan kare kırpılır (çerçeve) -> 224x224
      -> CLIP ViT-L/14 görüntü vektörü -> doğrusal sınıflandırıcı + sıfır-atış metin eşleşmesi
      -> 5 sınıf olasılığı -> Sıfır Atık kutu rengi.  (Önceki sürüm: MobileNetV2, bkz. README)
"""
import base64
import hashlib
import io
import json
import os
import socket
import time
from pathlib import Path

import numpy as np  # noqa: E402
import streamlit as st  # noqa: E402
import streamlit.components.v1 as components  # noqa: E402
from PIL import Image, ImageDraw, ImageOps  # noqa: E402

try:  # Samsung/iPhone kameraları HEIC kaydedebilir
    import pillow_heif  # noqa: E402

    pillow_heif.register_heif_opener()
except ImportError:
    pass

import clip_model  # noqa: E402
import config as C  # noqa: E402
import oyun  # noqa: E402

APP_NAME = "Ayrıştır"
APP_TAGLINE = "Yapay zekâ ile atığını tanı, doğru kutuya at."
ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
EXAMPLES = ASSETS / "ornekler"
CROP = 0.8  # çerçeve: fotoğrafın ortasındaki karenin kenarı / kısa kenar. Bkz. outputs/cv3_mobilenetv2.json
KAFA = "clip_l14_kafa.npz"  # sınıflandırıcı katmanı; görüntü kulesi ilk açılışta indirilir (clip_model.py)
EMIN_ESIK = 0.45  # bu güvenin altında "emin değil" sayılır (çapraz doğrulamada örneklerin ~%85'i üstünde)

BIN_INFO = {  # kutuya ne atılır (Sıfır Atık Yönetmeliği, 2019)
    "plastik": ("🧴", "Pet şişe, deterjan şişesi, temiz poşet ve ambalaj.", "Şişeyi boşaltıp ezin, kapağını ayrı atın."),
    "kagit_karton": ("📦", "Gazete, defter, karton kutu, temiz kâğıt.", "Kartonu katlayıp yassılaştırın; ıslak kâğıt atmayın."),
    "cam": ("🍾", "Cam şişe ve kavanoz.", "Kapağını çıkarın; kırık bardak ve ayna atılmaz."),
    "metal": ("🥫", "İçecek kutusu, konserve, metal kapak, alüminyum folyo.", "İçini boşaltıp mümkünse ezin."),
    "diger": ("🗑️", "Kirli, yağlı veya ayrılamayan karma malzemeli atıklar: kullanılmış peçete, plastik kaplı "
                   "karton bardak, metalize cips paketi, izmarit.",
              "Birden çok malzemeden oluşan atığı önce parçalarına ayırın (aşağıdaki rehber); ayrılamayanı çöpe atın."),
}

# Çok parçalı atıklar: parçalar ayrı kutulara (Çevre Mühendisliği görüşü, 1 Aralık 2026)
PARCALAR = [
    ("🚬", "Sigara paketi", [("Jelatin (dış ambalaj)", "plastik"), ("Karton kutu", "kagit_karton")]),
    ("🧂", "Tuzluk, kavanoz", [("Metal kapak", "metal"), ("Cam gövde", "cam")]),
]
PARCA_GORUNSUN = {"diger", "cam", "kagit_karton", "metal", "plastik"}  # bu sonuçlarda ayrıştırma rehberi gösterilir
ICON_BG = {"plastik": "#1a1a1a", "metal": "#1a1a1a"}  # açık renkli kutularda koyu yazı


def parca_html():
    out = ""
    for ic, ad, parcalar in PARCALAR:
        satir = "".join(
            f'<span class="pc" style="border-color:{C.BIN_COLORS[c][1]}"><i style="background:{C.BIN_COLORS[c][1]}"></i>'
            f'{p} → <b>{C.BIN_COLORS[c][0]}</b></span>' for p, c in parcalar)
        out += f'<div class="prt"><div class="pa">{ic} {ad}</div><div class="pl">{satir}</div></div>'
    return out

st.set_page_config(page_title=f"{APP_NAME} – Atığım hangi kutuya?", page_icon="♻️", layout="wide",
                   initial_sidebar_state="collapsed")


def b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode() if Path(path).exists() else ""


def thumb_b64(path, size=360):
    try:
        im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        w, h = im.size
        s = min(w, h) * 0.8
        im = im.crop(((w - s) / 2, (h - s) / 2, (w + s) / 2, (h + s) / 2)).resize((size, size))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception:
        return ""


HERO_CARDS = [("1_pet_sise", "plastik"), ("2_cay_kutusu", "kagit_karton"), ("4_salca_tenekesi", "metal")]

st.markdown(f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800&display=swap');
:root{{--g1:#0e5a3a;--g2:#2e8b3e;--g3:#7cc242;--ink:#14201a;--mute:#5b6b62;--line:#e3e8e4;--soft:#f3f7f2}}
html,body,[data-testid="stAppViewContainer"],[data-testid="stMain"]{{background:#fff!important;color:var(--ink)}}
header[data-testid="stHeader"],[data-testid="stSidebarCollapsedControl"],[data-testid="stToolbar"]{{display:none!important}}
.block-container{{padding:0 1.2rem 2rem!important;max-width:1180px!important}}
h1,h2,h3,.ttl{{font-family:Outfit,system-ui,sans-serif!important;letter-spacing:-.01em}}
a,a:hover,.nav a,.hero a,.btn{{text-decoration:none!important}}
/* menü */
.nav{{position:sticky;top:0;z-index:50;display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:14px 4px;background:rgba(255,255,255,.92);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}}
.logo{{display:flex;align-items:center;gap:10px;font:800 24px Outfit,system-ui,sans-serif;color:var(--g1)!important}}
.logo .mk{{width:38px;height:38px;border-radius:12px;display:grid;place-items:center;font-size:20px;
  background:linear-gradient(135deg,var(--g2),var(--g3));box-shadow:0 6px 16px rgba(46,139,62,.35)}}
.links{{display:flex;gap:6px;flex-wrap:wrap}}
.links a{{color:var(--ink)!important;font-weight:500;padding:8px 14px;border-radius:999px;font-size:15px}}
.links a:hover{{background:var(--soft)}}
.links a.cta{{background:var(--g2);color:#fff!important}}
.links a.cta:hover{{background:var(--g1)}}
@media(max-width:720px){{.links a:not(.cta){{display:none}}}}
/* giriş */
.hero{{position:relative;border-radius:28px;overflow:hidden;margin:18px 0 0;min-height:470px;display:grid;
  grid-template-columns:1.15fr 1fr;align-items:center;
  background:radial-gradient(circle at 85% 20%,rgba(124,194,66,.35),transparent 45%),linear-gradient(120deg,#0b3d28,#0e5a3a 55%,#2e8b3e)}}
.hero .vis{{position:relative;height:500px}}
.fc{{position:absolute;width:190px;background:#fff;border-radius:20px;padding:8px 8px 12px;box-shadow:0 20px 40px rgba(0,0,0,.3);
  animation:float 6s ease-in-out infinite}}
.fc img{{width:100%;border-radius:14px;display:block}}
.fc .tg{{display:flex;align-items:center;justify-content:space-between;gap:6px;margin:10px 4px 0;font-weight:700;font-size:14px;color:#14201a}}
.fc .tg i{{font-style:normal;font-size:12px;padding:3px 8px;border-radius:999px}}
.fc:nth-child(1){{left:2%;top:30px;transform:rotate(-6deg)}}
.fc:nth-child(2){{left:48%;top:0;transform:rotate(3deg);animation-delay:-2s;z-index:2}}
.fc:nth-child(3){{left:24%;top:250px;transform:rotate(-2deg);animation-delay:-4s;z-index:3}}
@keyframes float{{0%,100%{{translate:0 0}}50%{{translate:0 -12px}}}}
@media(max-width:820px){{.hero{{grid-template-columns:1fr}}.hero .vis{{display:none}}}}
.hero .in{{padding:56px clamp(24px,5vw,64px);max-width:640px;color:#fff;animation:up .8s ease both}}
.hero .kick{{display:inline-block;font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;
  background:rgba(124,194,66,.22);border:1px solid rgba(124,194,66,.5);padding:6px 12px;border-radius:999px;margin-bottom:18px}}
.hero h1{{font-size:clamp(36px,5vw,60px)!important;line-height:1.02!important;color:#fff!important;margin:0 0 16px!important;padding:0!important;font-weight:800!important}}
.hero h1 .hl{{color:var(--g3)}}
.hero p{{font-size:18px;opacity:.92;margin:0 0 26px;line-height:1.5}}
.btn{{display:inline-flex;align-items:center;gap:8px;padding:14px 24px;border-radius:999px;font-weight:600;font-size:16px;
  transition:transform .15s,box-shadow .15s}}
.btn:hover{{transform:translateY(-2px)}}
.btn.p{{background:var(--g3);color:#0b2a1a!important;box-shadow:0 10px 24px rgba(124,194,66,.4)}}
.btn.s{{color:#fff!important;border:1px solid rgba(255,255,255,.5);margin-left:8px}}
.chips{{display:flex;gap:8px;flex-wrap:wrap;margin-top:26px}}
.chips span{{width:34px;height:34px;border-radius:10px;display:grid;place-items:center;font-size:17px}}
/* rakam şeridi */
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:-34px 28px 0;position:relative;z-index:2}}
.stat{{background:#fff;border-radius:18px;padding:18px 20px;box-shadow:0 12px 30px rgba(14,90,58,.12);border:1px solid var(--line)}}
.stat b{{display:block;font:700 28px Outfit,system-ui,sans-serif;color:var(--g1)}}
.stat span{{color:var(--mute);font-size:14px}}
@media(max-width:820px){{.stats{{grid-template-columns:repeat(2,1fr);margin:14px 0 0}}}}
/* bölümler */
.sec{{padding:64px 0 8px}}
.eyebrow{{color:var(--g2);font-weight:700;font-size:14px;letter-spacing:.06em;text-transform:uppercase}}
.ttl{{font-size:clamp(28px,3.4vw,40px);font-weight:700;margin:6px 0 10px;color:var(--ink)}}
.ttl b{{color:var(--g2)}}
.lead{{color:var(--mute);font-size:17px;max-width:680px;margin:0 0 26px}}
.steps{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}}
.step{{background:var(--soft);border-radius:22px;padding:24px;border:1px solid var(--line);transition:transform .2s,box-shadow .2s}}
.step:hover{{transform:translateY(-4px);box-shadow:0 14px 30px rgba(14,90,58,.12)}}
.step .n{{width:46px;height:46px;border-radius:14px;background:#fff;display:grid;place-items:center;font-size:22px;margin-bottom:14px;
  box-shadow:0 4px 12px rgba(0,0,0,.06)}}
.step h4{{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 6px}}
.step p{{color:var(--mute);margin:0;font-size:15px}}
@media(max-width:820px){{.steps{{grid-template-columns:1fr}}}}
/* deneme alanı */
.st-key-dene{{background:linear-gradient(180deg,#f3f7f2,#fff);border:1px solid var(--line);border-radius:28px;padding:26px 26px 18px}}
.stTabs [data-baseweb="tab"] p{{font-size:16px;font-weight:600}}
.stTabs [aria-selected="true"] p{{color:var(--g2)!important}}
.stTabs [data-baseweb="tab-highlight"]{{background:var(--g2)!important;height:3px}}
.st-key-dene [data-testid="stImage"] img{{max-height:560px;object-fit:contain;border-radius:20px}}
[data-testid="stCameraInput"] div:has(> video),[data-testid="stCameraInput"] div:has(> img){{position:relative}}
[data-testid="stCameraInput"] div:has(> video)::after,[data-testid="stCameraInput"] div:has(> img)::after{{content:"";position:absolute;
left:50%;top:50%;width:var(--ayrk,0px);height:var(--ayrk,0px);transform:translate(-50%,-50%);border:3px solid #7bd389;border-radius:6px;
box-shadow:0 0 0 9999px rgba(0,0,0,.38);pointer-events:none;z-index:2}}
[data-testid="stFileUploaderDropzone"]{{background:#fff;border:2px dashed #b9d7bd;border-radius:20px;padding:28px}}
.stButton>button{{border-radius:999px;border:1px solid var(--line);font-weight:600}}
.stButton>button:hover{{border-color:var(--g2);color:var(--g2)}}
.st-key-galeri [data-testid="stHorizontalBlock"]{{flex-wrap:wrap!important;gap:.6rem!important}}
.st-key-galeri [data-testid="stColumn"]{{min-width:calc(16.6% - .6rem)!important;flex:1 1 calc(16.6% - .6rem)!important}}
@media(max-width:820px){{.st-key-galeri [data-testid="stColumn"]{{min-width:calc(33% - .6rem)!important;flex:1 1 calc(33% - .6rem)!important}}}}
.st-key-galeri .stButton>button{{font-size:13px;padding:4px 8px;min-height:34px}}
.st-key-galeri img{{border-radius:16px;transition:transform .2s}}
.st-key-galeri img:hover{{transform:scale(1.03)}}
/* sonuç */
.res{{border-radius:26px;padding:26px;color:#fff;position:relative;overflow:hidden;animation:pop .5s cubic-bezier(.2,.9,.3,1.2) both}}
.res:after{{content:"";position:absolute;right:-60px;top:-60px;width:220px;height:220px;border-radius:50%;background:rgba(255,255,255,.12)}}
.res .top{{display:flex;align-items:center;gap:18px}}
.res .ic{{font-size:54px;line-height:1;animation:bob 2.4s ease-in-out infinite}}
.res .t{{font-size:14px;opacity:.85}}
.res .c{{font:800 40px/1.05 Outfit,system-ui,sans-serif}}
.res .k{{display:inline-block;margin-top:14px;font-weight:700;font-size:18px;padding:8px 16px;border-radius:999px;background:rgba(255,255,255,.22)}}
.res .tip{{margin-top:14px;font-size:15px;opacity:.95}}
.ring{{display:flex;gap:14px;margin-top:14px}}
.ring>div{{flex:1;background:#fff;border:1px solid var(--line);border-radius:18px;padding:14px;display:flex;align-items:center;gap:12px}}
.ring svg{{flex:none}}
.ring .arc{{animation:arc 1s ease-out both}}
.ring b{{font:700 22px Outfit,system-ui,sans-serif;display:block}}
.ring span{{color:var(--mute);font-size:13px}}
.bar{{margin:8px 0 12px}}
@media(max-width:560px){{.res .c{{font-size:30px}}.res .ic{{font-size:42px}}.ring{{flex-direction:column}}.hero .kick{{font-size:11px}}}}
.bar .l{{display:flex;justify-content:space-between;font-size:15px;margin-bottom:4px}}
.bar .tr{{height:12px;border-radius:999px;background:#eef2ef;overflow:hidden}}
.bar .fi{{height:100%;border-radius:999px;animation:grow 1s ease-out both}}
.warn{{border-radius:16px;padding:14px 16px;background:#fff8e1;border:1px solid #f2d27a;margin-top:12px;font-size:15px}}
.frame img{{border-radius:20px}}
/* kutular */
.bins{{display:grid;grid-template-columns:repeat(5,1fr);gap:14px}}
.bin{{border-radius:22px;padding:22px 18px;min-height:230px;position:relative;overflow:hidden;transition:transform .25s,box-shadow .25s}}
.bin:hover{{transform:translateY(-6px) rotate(-.5deg);box-shadow:0 18px 34px rgba(0,0,0,.16)}}
.bin .e{{font-size:40px}}
.bin h4{{font:700 21px Outfit,system-ui,sans-serif;margin:10px 0 2px}}
.bin .bn{{font-size:13px;font-weight:600;opacity:.85;margin-bottom:10px}}
.bin p{{font-size:14px;margin:0 0 8px;line-height:1.45}}
.bin .tp{{font-size:13px;opacity:.85}}
@media(max-width:980px){{.bins{{grid-template-columns:repeat(2,1fr)}}}}
@media(max-width:560px){{.bins{{grid-template-columns:1fr}}}}
/* proje */
.about{{display:grid;grid-template-columns:1.2fr 1fr;gap:22px}}
.card{{background:var(--soft);border:1px solid var(--line);border-radius:22px;padding:24px}}
.card h4{{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 10px}}
.card li{{margin:6px 0;color:var(--ink)}}
.kv{{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid var(--line);font-size:15px}}
.kv:last-child{{border:0}}
.kv b{{color:var(--g1);text-align:right}}
@media(max-width:820px){{.about{{grid-template-columns:1fr}}}}
.sess{{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px}}
.pill{{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:6px 12px;font-size:14px;background:#fff;border:1px solid var(--line)}}
.prts{{background:#fff;border:1px solid var(--line);border-radius:20px;padding:16px 18px;margin-top:14px}}
.prts h5{{font:600 16px Outfit,system-ui,sans-serif;margin:0 0 4px}}
.prts .sub{{color:var(--mute);font-size:13.5px;margin-bottom:8px}}
.prt{{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:8px 0;border-top:1px solid var(--line)}}
.prt .pa{{font-weight:600;min-width:150px}}
.pl{{display:flex;gap:8px;flex-wrap:wrap}}
.pc{{display:inline-flex;align-items:center;gap:6px;border:1.5px solid;border-radius:999px;padding:4px 10px;font-size:14px}}
.pc i{{width:10px;height:10px;border-radius:50%;display:inline-block}}
.rz{{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:10px}}
.rz div{{border:1px solid var(--line);border-radius:16px;padding:12px;background:#fff;font-size:13px;color:var(--mute)}}
.rz div b{{display:block;color:var(--ink);font-size:14.5px;margin:2px 0}}
.rz div span{{font-size:26px}}
.rz .yok{{opacity:.45;filter:grayscale(1)}}
.lv{{display:flex;justify-content:space-between;align-items:baseline;margin:14px 0 6px;font-weight:600}}
.pb{{height:14px;border-radius:999px;background:#eef2ef;overflow:hidden}}
.pb i{{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,var(--g2),var(--g3));animation:grow 1.2s ease-out both}}
.mini{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px}}
.mini div{{background:var(--soft);border:1px solid var(--line);border-radius:16px;padding:12px 14px}}
.mini b{{display:block;font:700 24px Outfit,system-ui,sans-serif;color:var(--g1)}}
.mini span{{color:var(--mute);font-size:13px}}
.lb{{width:100%;border-collapse:collapse;font-size:15px}}
.lb td,.lb th{{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left}}
.lb th{{color:var(--mute);font-weight:600;font-size:13px}}
.lb td.n{{text-align:right;font-variant-numeric:tabular-nums}}
.lb tr.ben td{{background:#eef7ee;font-weight:600}}
.st-key-agacim,.st-key-hesap{{background:#fff;border:1px solid var(--line);border-radius:28px;padding:22px 24px}}
.foot{{margin-top:56px;border-radius:26px;padding:28px;background:var(--g1);color:#d9efe0;display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}}
.foot b{{color:#fff;font:700 20px Outfit,system-ui,sans-serif}}
@keyframes up{{from{{opacity:0;transform:translateY(18px)}}to{{opacity:1;transform:none}}}}
@keyframes pop{{from{{opacity:0;transform:scale(.92)}}to{{opacity:1;transform:none}}}}
@keyframes grow{{from{{width:0}}}}
@keyframes arc{{from{{stroke-dasharray:0 100}}}}
@keyframes bob{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-6px)}}}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>
""", unsafe_allow_html=True)


def img_full(target, img, caption=None):
    try:
        target.image(img, caption=caption, width="stretch")
    except Exception:  # eski Streamlit sürümleri
        target.image(img, caption=caption, use_container_width=True)


def keyed_container(key):
    try:
        return st.container(key=key)
    except TypeError:  # eski Streamlit
        return st.container()


@st.cache_resource(show_spinner="Yapay zekâ modeli hazırlanıyor… İlk açılışta model indirildiği için 1-3 dakika sürebilir.")
def load_model():
    """Modeli bir kez yükler ve ısındırır (bkz. clip_model.py)."""
    return clip_model.Siniflandirici(C.MODEL_DIR / KAFA), "CLIP ViT-L/14 (DFN-2B) + doğrusal sınıflandırıcı"


@st.cache_resource
def model_card():
    p = C.OUT_DIR / "model_karti.json"
    return json.load(open(p, encoding="utf-8")) if p.exists() else {}


def frame_box(img, f=CROP):
    w, h = img.size
    s = min(w, h) * f
    l, t = (w - s) / 2, (h - s) / 2
    return (l, t, l + s, t + s)


def predict(model, img):
    crop = img.crop(frame_box(img))
    crop.thumbnail((960, 960))  # eğitimdeki ölçekle uyumlu; büyük fotoğrafta yeniden boyutlandırmayı hızlandırır
    t = time.perf_counter()
    prob = model.olasilik(crop)
    return prob, time.perf_counter() - t


def with_frame(img):
    """Modelin baktığı bölgeyi gösteren çerçeve; dışı karartılır."""
    im = img.copy()
    im.thumbnail((900, 900))
    box = frame_box(im)
    shade = Image.new("L", im.size, 150)
    ImageDraw.Draw(shade).rectangle(box, fill=0)
    im = Image.composite(Image.new("RGB", im.size, (0, 0, 0)), im, shade)
    d = ImageDraw.Draw(im)
    lw = max(3, im.width // 150)
    d.rectangle(box, outline=(255, 255, 255), width=lw)
    L = int((box[2] - box[0]) * 0.12)  # köşe işaretleri
    for (x, y, dx, dy) in [(box[0], box[1], 1, 1), (box[2], box[1], -1, 1), (box[0], box[3], 1, -1), (box[2], box[3], -1, -1)]:
        d.line([(x, y), (x + dx * L, y)], fill=(124, 194, 66), width=lw * 3)
        d.line([(x, y), (x, y + dy * L)], fill=(124, 194, 66), width=lw * 3)
    return im


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def page_url():
    """QR kodda gösterilecek adres: internette yayındaysa sayfanın kendi adresi,
    bilgisayarda çalışıyorsa yerel ağ adresi. (adres, yerel_mi)"""
    url = os.environ.get("AYRISTIR_URL", "")
    if not url:
        try:
            url = st.context.url or ""
        except Exception:
            url = ""
    host = url.split("://")[-1].split("/")[0].split(":")[0]
    if url and host not in ("localhost", "127.0.0.1", "0.0.0.0") and not host.startswith(("192.168.", "10.", "172.")):
        return url.split("?")[0], False
    ip = lan_ip()
    return (f"http://{ip}:{st.get_option('server.port')}", True) if ip else (None, True)


def qr_png(text):
    try:
        import qrcode
    except ImportError:
        return None
    q = qrcode.QRCode(border=2, box_size=8)
    q.add_data(text)
    buf = io.BytesIO()
    q.make_image(fill_color="#0e5a3a", back_color="white").save(buf, format="PNG")
    return buf.getvalue()


def ring(value, color, label, sub):
    v = max(1.0, min(100.0, value))
    return (f'<div><svg width="58" height="58" viewBox="0 0 36 36"><circle cx="18" cy="18" r="15.9" fill="none" '
            f'stroke="#eef2ef" stroke-width="3.6"/><circle class="arc" cx="18" cy="18" r="15.9" fill="none" stroke="{color}" '
            f'stroke-width="3.6" stroke-linecap="round" stroke-dasharray="{v:.1f} 100" transform="rotate(-90 18 18)"/></svg>'
            f'<div><b>{label}</b><span>{sub}</span></div></div>')


def bars(prob):
    html = ""
    for i in np.argsort(-prob):
        c = C.CLASSES[i]
        color = C.BIN_COLORS[c][1]
        html += (f'<div class="bar"><div class="l"><span>{BIN_INFO[c][0]} {C.CLASS_LABELS_TR[c]}</span>'
                 f'<b>%{100 * prob[i]:.1f}</b></div><div class="tr"><div class="fi" '
                 f'style="width:{max(1.0, 100 * prob[i]):.1f}%;background:{color}"></div></div></div>')
    return html


@st.cache_resource
def get_depo():
    return oyun.depo_ac(st.secrets, ROOT / "oyun_yerel.db")


model, model_name = load_model()
card = model_card()
depo = get_depo()
for k, v in (("history", []), ("feedback", []), ("user", None), ("giris_hata", 0), ("anon_atis", 0)):
    st.session_state.setdefault(k, v)


def foto_hash(im):
    return hashlib.sha1(np.asarray(im.convert("L").resize((48, 48))).tobytes()).hexdigest()


def foto_bayt(im):
    k = im.copy()
    k.thumbnail((900, 900))
    b = io.BytesIO()
    k.save(b, "JPEG", quality=88)  # yeniden kaydetme EXIF/konum bilgisini atar
    return b.getvalue()

# ---------------- menü + giriş ----------------
cards = ""
for f, c in HERO_CARDS:
    t = thumb_b64(EXAMPLES / f"{f}.jpg")
    if t:
        tc = ICON_BG.get(c, "#fff")
        cards += (f'<div class="fc"><img src="data:image/jpeg;base64,{t}"><div class="tg">{BIN_INFO[c][0]} '
                  f'{C.CLASS_LABELS_TR[c]}<i style="background:{C.BIN_COLORS[c][1]};color:{tc}">{C.BIN_COLORS[c][0]}</i></div></div>')
chips = "".join(f'<span style="background:{C.BIN_COLORS[c][1]}" title="{C.CLASS_LABELS_TR[c]}">{BIN_INFO[c][0]}</span>'
                for c in C.CLASSES)
st.markdown(f"""
<div class="nav"><a class="logo" href="#top"><span class="mk">♻️</span>{APP_NAME}</a>
<div class="links"><a href="#nasil">Nasıl çalışır</a><a href="#agacim">Ağacım</a><a href="#orman">Kampüs ormanı</a><a href="#kutular">Kutular</a><a href="#proje">Proje</a>
<a class="cta" href="#dene">Hemen dene</a></div></div>
<div class="hero" id="top"><div class="in">
<div class="kick">Sıfır Atık · Mersin Üniversitesi</div>
<h1>Atığın hangi kutuya? <em class="hl" style="font-style:normal">Fotoğrafını çek,</em> gerisini yapay zekâ söylesin.</h1>
<p>{APP_NAME}, atığın fotoğrafından türünü tanır ve atılacağı Sıfır Atık kutusunu rengiyle gösterir. Uygulama indirmek gerekmez, telefon tarayıcısında çalışır.</p>
<a class="btn p" href="#dene">📷 Fotoğrafla dene</a><a class="btn s" href="#nasil">Nasıl çalışır?</a>
<div class="chips">{chips}</div></div><div class="vis">{cards}</div></div>
""", unsafe_allow_html=True)

olc = card.get("olcumler", {})
st.markdown(f"""<div class="stats">
<div class="stat"><b>5</b><span>atık sınıfı ve Sıfır Atık kutusu</span></div>
<div class="stat"><b>549</b><span>kampüste ve evde çekilen özgün fotoğraf</span></div>
<div class="stat"><b>3.073</b><span>etiketli eğitim görüntüsü</span></div>
<div class="stat"><b>{olc.get('CPU tahmin süresi', '~0,1 sn')}</b><span>bilgisayar işlemcisinde tahmin süresi</span></div>
</div>""", unsafe_allow_html=True)

st.markdown("""<div class="sec" id="nasil"><div class="eyebrow">Nasıl çalışır</div>
<div class="ttl">Üç adımda <b>doğru kutu</b></div>
<p class="lead">Model, fotoğrafın ortasındaki çerçeveye bakar. Atığı tek başına ve çerçevenin ortasına alırsan en doğru sonucu verir.</p>
<div class="steps">
<div class="step"><div class="n">📷</div><h4>1. Fotoğrafını çek</h4><p>Atığı yere ya da masaya koy, tek başına ve yakından çek. Flaşı kapat.</p></div>
<div class="step"><div class="n">🧠</div><h4>2. Yapay zekâ tanısın</h4><p>CLIP görüntü modeli fotoğrafı inceler; kampüs fotoğraflarıyla eğitilen sınıflandırıcı beş sınıfın her biri için bir olasılık hesaplar.</p></div>
<div class="step"><div class="n">🗑️</div><h4>3. Kutunun rengine bak</h4><p>Sonuç, atılacak kutunun renginde gösterilir: sarı, mavi, yeşil, açık gri veya koyu gri.</p></div>
</div></div>
<div class="sec" id="dene" style="padding-bottom:14px"><div class="eyebrow">Dene</div>
<div class="ttl">Atığını <b>tanıt</b></div></div>""", unsafe_allow_html=True)

# ---------------- deneme alanı ----------------
img, source_name = None, None
with keyed_container("dene"):
    tab_cek, tab_ornek, tab_qr = st.tabs(["📷 Fotoğraf çek / yükle", "🖼️ Örnek atıklar", "📱 Telefondan aç"])
    with tab_cek:
        # type filtresi yok: Samsung Internet gibi tarayıcılar kamera fotoğrafını uzantısız adla gönderebiliyor ve
        # Streamlit bunu sessizce reddediyordu. Dosyanın görüntü olup olmadığını aşağıda kendimiz denetliyoruz.
        file = st.file_uploader("Telefonda dokunun ve “Kamera”yı ya da galeriyi seçin; bilgisayarda bir fotoğraf sürükleyin")
        with st.expander("📸 Çerçeveli canlı kamera: atığı yeşil karenin içine al"):
            st.caption("Tarayıcı kamera izni ister. Atık yeşil karenin içinde ve tek başına olsun; model yalnızca bu kareye bakar.")
            cam = st.camera_input("Atığın fotoğrafını çekin", label_visibility="collapsed")
            # Çerçevenin boyutu: görüntünün kısa kenarının %80'i (modelin baktığı kare, CROP). Görüntü boyutunu ölçer.
            components.html(f"""<script>
            const D = window.parent.document;
            setInterval(() => D.querySelectorAll('[data-testid="stCameraInput"] video, [data-testid="stCameraInput"] img')
              .forEach(v => {{ const r = v.getBoundingClientRect();
                if (r.width && r.height) v.parentElement.style.setProperty('--ayrk', ({CROP} * Math.min(r.width, r.height)) + 'px'); }}), 400);
            </script>""", height=0)
        up = file or cam
        if up is not None:
            uid = (getattr(up, "name", "kamera"), getattr(up, "size", 0))
            if st.session_state.get("upload_id") != uid:  # yeni fotoğraf yüklendi
                st.session_state.upload_id = uid
                st.session_state.example = None
            if not st.session_state.get("example"):
                try:
                    img = ImageOps.exif_transpose(Image.open(up)).convert("RGB")
                    source_name = uid[0]
                except Exception:  # görüntü olmayan ya da okunamayan dosya
                    img = None
                    st.error("Bu dosya fotoğraf olarak açılamadı. JPG, PNG, WEBP veya HEIC bir fotoğraf seçin.")
    with tab_ornek:
        ex = sorted(p for p in EXAMPLES.glob("*") if p.suffix.lower() in C.IMG_EXTS) if EXAMPLES.exists() else []
        if ex:
            st.caption("Kampüste ve evde çektiğimiz gerçek atık fotoğrafları. Birini seçip sonucu görün.")
            gal = keyed_container("galeri")
            cols = gal.columns(min(6, len(ex)))
            for i, p in enumerate(ex):
                col = cols[i % len(cols)]
                th = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
                img_full(col, th.crop(frame_box(th)).resize((260, 260)))
                if col.button("Bunu dene", key=f"ex{i}", use_container_width=True):
                    st.session_state.example = str(p)
            if st.session_state.get("example"):
                img = ImageOps.exif_transpose(Image.open(st.session_state.example)).convert("RGB")
                source_name = Path(st.session_state.example).name
        else:
            st.info("assets/ornekler klasörüne örnek fotoğraf ekleyin.")
    with tab_qr:
        url, local = page_url()
        q1, q2 = st.columns([1, 2])
        if url:
            png = qr_png(url)
            if png:
                q1.image(png, width=200)
            if local:
                q2.markdown("**Telefon kamerasıyla QR kodu okutun.**  \nTelefon ve bilgisayar aynı Wi-Fi ağında olmalı.")
            else:
                q2.markdown("**Telefon kamerasıyla QR kodu okutun.**  \nUygulama internette yayında; her ağdan ve mobil veriyle açılır.")
            q2.code(url, language=None)
        else:
            q2.info("Sayfanın adresi bulunamadı.")

    # ---------------- sonuç ----------------
    if img is not None:
        prob, dt = predict(model, img)
        k = int(prob.argmax())
        cls = C.CLASSES[k]
        bin_name, color = C.BIN_COLORS[cls]
        tc = ICON_BG.get(cls, "#ffffff")
        key = (source_name, img.size)
        if st.session_state.get("last") != key:
            st.session_state.last = key
            st.session_state.history.append(cls)
            st.session_state.rated = False
            st.session_state.atildi = None

        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
        left, right = st.columns([1.05, 1])
        conf = 100 * prob[k]
        left.markdown(
            f"""<div class="res" style="background:linear-gradient(135deg,{color},{color}dd);color:{tc}">
            <div class="top"><div class="ic">{BIN_INFO[cls][0]}</div><div><div class="t">Atık türü</div>
            <div class="c">{C.CLASS_LABELS_TR[cls]}</div></div></div>
            <div class="k">→ {bin_name}</div><div class="tip">{BIN_INFO[cls][1]} {BIN_INFO[cls][2]}</div></div>
            <div class="ring">{ring(conf, color if cls not in ('metal',) else '#8f949b', f'%{conf:.0f}', 'güven')}
            {ring(min(100, 100 * dt / 2.0), '#2e8b3e', f'{1000 * dt:.0f} ms', 'tahmin süresi · hedef ≤ 2 sn')}</div>""",
            unsafe_allow_html=True)
        second = int(np.argsort(-prob)[1])
        if prob[k] < EMIN_ESIK:
            left.markdown(f'<div class="warn">🤔 <b>Model emin değil (%{conf:.0f}).</b> İkinci olasılık: '
                          f'<b>{C.CLASS_LABELS_TR[C.CLASSES[second]]}</b> (%{100 * prob[second]:.0f}). Atığı tek başına, '
                          f'flaşsız, iyi ışıkta ve çerçevenin ortasında tekrar çekin.</div>', unsafe_allow_html=True)
        aksiyon = left.container()  # kutuya attım + geri bildirim, sonuç kartının hemen altında
        if cls in PARCA_GORUNSUN:
            left.markdown('<div class="prts"><h5>🔧 Atığın birden çok parçası var mı?</h5><div class="sub">Önce parçalarına '
                          'ayırın, her parçayı kendi kutusuna atın.</div>' + parca_html() + '</div>', unsafe_allow_html=True)
        left.markdown("<h4 style='margin:22px 0 6px;font-family:Outfit,system-ui,sans-serif'>Tüm sınıfların olasılığı</h4>" + bars(prob),
                      unsafe_allow_html=True)
        img_full(right, with_frame(img), caption="Model yalnızca çerçevenin içine bakar")

        user = st.session_state.user
        fh = foto_hash(img)

        # ---- kutuya attım (puan, doğru davranışı ödüllendirir)
        with aksiyon.container(border=True):
            if st.session_state.get("atildi"):
                st.success(st.session_state.atildi)
            else:
                st.markdown("**♻️ Atığı kutusuna attın mı?**")
                hedef = cls
                if prob[k] < EMIN_ESIK:
                    hedef = st.selectbox("Model emin değil. Hangi kutuya attın?", C.CLASSES, index=k,
                                         format_func=lambda c: f"{BIN_INFO[c][0]} {C.CLASS_LABELS_TR[c]} → {C.BIN_COLORS[c][0]}")
                if st.button(f"✅ {C.BIN_COLORS[hedef][0]}ya attım", use_container_width=True, type="primary"):
                    try:
                        if user:
                            puan, hata = oyun.kutuya_at(depo, user["id"], hedef, float(prob[k]), fh, prob[k] < EMIN_ESIK)
                            st.session_state.atildi = hata or f"+{puan} puan! Ağacın büyüyor 🌱 (Ağacım bölümüne bak)"
                            if puan:
                                st.toast(f"+{puan} puan", icon="🌱")
                        elif st.session_state.anon_atis < oyun.SAATLIK_SINIR:
                            depo.atis_ekle(None, hedef, float(prob[k]), 0, fh, prob[k] < EMIN_ESIK)
                            st.session_state.anon_atis += 1
                            st.session_state.atildi = ("Teşekkürler! Atığın kampüs ormanına katkı sağladı 🌳 "
                                                       "Hesap açarsan kendi ağacını da büyütürsün.")
                        else:
                            st.session_state.atildi = "Bu oturumda yeterince atık sayıldı, teşekkürler!"
                    except Exception:
                        st.session_state.atildi = "Kayıt şu an yapılamadı; biraz sonra tekrar dene."
                    st.rerun()

        # ---- geri bildirim: hesabı olanlarınki kaydedilir, olmayanlarınki yalnızca bu oturumda kalır
        with aksiyon.container(border=True):
            durum = st.session_state.get("rated")
            if not durum:
                st.markdown("**Sonuç doğru mu?**")
                f1, f2 = st.columns(2)
                if f1.button("👍 Doğru", use_container_width=True):
                    st.session_state.feedback.append(True)
                    st.session_state.rated = "bitti"
                    if user:
                        try:
                            depo.geri_bildirim_ekle(user["id"], cls, float(prob[k]), True, cls, None)
                        except Exception:
                            pass
                    st.rerun()
                if f2.button("👎 Yanlış", use_container_width=True):
                    st.session_state.feedback.append(False)
                    st.session_state.rated = "yanlis" if user else "bitti"
                    st.rerun()
                if not user:
                    st.caption("Hesap açarsan geri bildirimin modeli geliştirmek için kaydedilir.")
            elif durum == "yanlis":
                diger = [c for c in C.CLASSES if c != cls]
                gercek = st.selectbox("Doğrusu hangisiydi?", diger,
                                      format_func=lambda c: f"{BIN_INFO[c][0]} {C.CLASS_LABELS_TR[c]}")
                izin = st.checkbox("Bu fotoğrafın, modeli geliştirmek için saklanmasına izin veriyorum "
                                   "(yüz, isim veya kişisel bilgi içermediğinden emin ol).")
                if st.button("Gönder", use_container_width=True):
                    yol = None
                    try:
                        if izin:
                            yol = depo.foto_yukle(foto_bayt(img), f"{gercek}/{fh}.jpg")
                        depo.geri_bildirim_ekle(user["id"], cls, float(prob[k]), False, gercek, yol)
                    except Exception:
                        pass
                    st.session_state.rated = "bitti"
                    st.rerun()
            else:
                st.success("Geri bildirimin için teşekkürler!" + (" Kaydedildi, model geliştirilirken kullanılacak." if user else ""))

    if st.session_state.history:
        hist, fb = st.session_state.history, st.session_state.feedback
        pills = "".join(f'<span class="pill" style="border-color:{C.BIN_COLORS[c][1]}">{BIN_INFO[c][0]} '
                        f'{C.CLASS_LABELS_TR[c]}: <b>{hist.count(c)}</b></span>' for c in C.CLASSES if hist.count(c))
        acc = f' · geri bildirime göre doğru: <b>{sum(fb)}/{len(fb)}</b>' if fb else ""
        st.markdown(f'<div class="sess"><b>Bu oturumda {len(hist)} atık sınıflandırıldı{acc}</b>{pills}</div>',
                    unsafe_allow_html=True)

# ---------------- ağacım ----------------
st.markdown("""<div class="sec" id="agacim" style="padding-bottom:14px"><div class="eyebrow">Ağacım</div>
<div class="ttl">Attığın her atık <b>ağacını büyütür</b></div>
<p class="lead">Hesap isteğe bağlı. Yalnızca bir takma ad ve 4 haneli PIN istenir; e-posta, ad-soyad ya da telefon tutulmaz.
Puan, fotoğraf çekince değil atığı doğru kutuya attığında kazanılır.</p></div>""", unsafe_allow_html=True)
user = st.session_state.user
with keyed_container("agacim"):
    if not user:
        a1, a2 = st.columns([1.1, 1])
        a1.markdown(f'<div style="max-width:560px">{oyun.sahne("kampus", 3, 0.4)}</div>', unsafe_allow_html=True)
        a1.caption("Örnek: 250 puanla kampüste bir ağaç. 2000 puanda bir ekosisteme dönüşür.")
        with a2:
            t_giris, t_hesap = st.tabs(["Giriş yap", "Hesap aç"])
            with t_giris:
                if st.session_state.giris_hata >= 5:
                    st.error("Çok fazla hatalı deneme. Sayfayı yenileyip biraz sonra tekrar dene.")
                else:
                    with st.form("giris"):
                        n = st.text_input("Takma ad")
                        pn = st.text_input("PIN", type="password", max_chars=4)
                        if st.form_submit_button("Giriş yap", use_container_width=True, type="primary"):
                            try:
                                u = oyun.giris(depo, n.strip(), pn.strip())
                            except Exception:
                                u = None
                            if u:
                                st.session_state.user = u
                                st.session_state.giris_hata = 0
                                st.rerun()
                            else:
                                st.session_state.giris_hata += 1
                                time.sleep(1)
                                st.error("Takma ad ya da PIN hatalı.")
            with t_hesap:
                with st.form("hesap"):
                    n = st.text_input("Takma ad", help="3–20 karakter; harf, rakam ve _ . Gerçek adını kullanma.")
                    pn = st.text_input("4 haneli PIN", type="password", max_chars=4)
                    fk = st.selectbox("Fakülten (isteğe bağlı)", ["—"] + oyun.FAKULTELER)
                    ok = st.checkbox("Takma adımın kampüs ormanı sıralamasında görünmesini kabul ediyorum.")
                    if st.form_submit_button("Hesap aç", use_container_width=True, type="primary"):
                        if not ok:
                            st.error("Devam etmek için sıralama onayını işaretle.")
                        else:
                            try:
                                u, hata = oyun.hesap_ac(depo, n.strip(), pn.strip(), None if fk == "—" else fk)
                            except Exception:
                                u, hata = None, "Hesap şu an açılamadı; biraz sonra tekrar dene."
                            if hata:
                                st.error(hata)
                            else:
                                st.session_state.user = u
                                st.rerun()
                st.caption("PIN'ini unutursan geri alınamaz; yeni bir takma adla hesap açabilirsin.")
    else:
        try:
            ist = oyun.istatistik(depo, user["id"])
        except Exception:
            ist = {"puan": 0, "adet": 0, "turler": {}, "seri": 0, "geri_bildirim": 0}
        sv = oyun.seviye(ist["puan"])
        b1, b2 = st.columns([1.35, 1])
        with b1:
            tema = st.radio("Tema", list(oyun.TEMALAR), index=list(oyun.TEMALAR).index(user.get("tema") or "kampus"),
                            format_func=lambda t: oyun.TEMALAR[t], horizontal=True, label_visibility="collapsed")
            if tema != (user.get("tema") or "kampus"):
                try:
                    depo.tema_kaydet(user["id"], tema)
                except Exception:
                    pass
                st.session_state.user = dict(user, tema=tema)
            st.markdown(f'<div style="max-width:620px">{oyun.sahne(tema, sv["no"], sv["oran"])}</div>', unsafe_allow_html=True)
        with b2:
            sonraki = (f"{sv['sonraki_ad']} için {sv['sonraki'] - ist['puan']} puan" if sv["sonraki"] else "En yüksek seviye!")
            st.markdown(f"""<h3 style="margin:0;font-family:Outfit,system-ui,sans-serif">Merhaba, {user['nick']} 👋</h3>
<div style="color:var(--mute);font-size:14px">{user.get('fakulte') or 'Fakülte seçilmedi'}</div>
<div class="lv"><span>{sv['emoji']} {sv['ad']}</span><span style="color:var(--mute);font-weight:500">{sonraki}</span></div>
<div class="pb"><i style="width:{max(3, 100 * sv['oran']):.0f}%"></i></div>
<div class="mini"><div><b>{ist['puan']}</b><span>puan</span></div><div><b>{ist['adet']}</b><span>atık</span></div>
<div><b>{ist['seri']}</b><span>gün üst üste</span></div></div>""", unsafe_allow_html=True)
            if st.button("Çıkış yap"):
                st.session_state.user = None
                st.rerun()
        kz = oyun.rozetler(ist)
        st.markdown('<div class="lv"><span>Rozetler</span><span style="color:var(--mute);font-weight:500">'
                    f'{len(kz)}/{len(oyun.ROZETLER)}</span></div><div class="rz">' +
                    "".join(f'<div class="{"" if a in kz else "yok"}"><span>{e}</span><b>{ad}</b>{ac}</div>'
                            for a, e, ad, ac in oyun.ROZETLER) + "</div>", unsafe_allow_html=True)

# ---------------- kampüs ormanı ----------------
try:
    tp = depo.topluluk()
except Exception:
    tp = {"toplam": 0, "fakulteler": [], "liderler": []}
benim_fak = (st.session_state.user or {}).get("fakulte")
benim_nick = (st.session_state.user or {}).get("nick")
fak_rows = "".join(f'<tr class="{"ben" if f["fakulte"] == benim_fak else ""}"><td>{i + 1}</td><td>{f["fakulte"]}</td>'
                   f'<td class="n">{f["puan"]}</td><td class="n">{f["adet"]}</td></tr>' for i, f in enumerate(tp["fakulteler"][:10]))
lid_rows = "".join(f'<tr class="{"ben" if l["nick"] == benim_nick else ""}"><td>{i + 1}</td><td>{l["nick"]}</td>'
                   f'<td>{l.get("fakulte") or "—"}</td><td class="n">{l["puan"]}</td></tr>' for i, l in enumerate(tp["liderler"][:10]))
bos = '<tr><td colspan="4" style="color:var(--mute)">Henüz kimse yok, ilk sen ol!</td></tr>'
uyari = ("" if getattr(depo, "kalici", False) else
         '<p class="lead" style="font-size:13px">Deneme modu: puanlar uygulama yeniden başlayınca sıfırlanır.</p>')
st.markdown(f"""<div class="sec" id="orman"><div class="eyebrow">Kampüs ormanı</div>
<div class="ttl">Birlikte <b>{tp['toplam']}</b> atık doğru kutuya atıldı</div>
<p class="lead">Herkesin attığı her 10 atık kampüs ormanına bir ağaç ekler; sıradaki ağaca {10 - tp['toplam'] % 10} atık kaldı.
Hesabı olmayanların atıkları da sayılır.</p>{uyari}
<div style="max-width:900px">{oyun.topluluk_sahnesi(tp['toplam'])}</div>
<div class="about" style="margin-top:18px"><div class="card"><h4>🏛️ Fakülteler yarışı</h4><table class="lb">
<tr><th>#</th><th>Fakülte</th><th style="text-align:right">Puan</th><th style="text-align:right">Atık</th></tr>{fak_rows or bos}</table></div>
<div class="card"><h4>🌟 En çok atık atanlar</h4><table class="lb"><tr><th>#</th><th>Takma ad</th><th>Fakülte</th>
<th style="text-align:right">Puan</th></tr>{lid_rows or bos}</table></div></div></div>""", unsafe_allow_html=True)

# ---------------- kutular ----------------
bins = ""
for c in C.CLASSES:
    name, color = C.BIN_COLORS[c]
    tc = ICON_BG.get(c, "#ffffff")
    bins += (f'<div class="bin" style="background:{color};color:{tc}"><div class="e">{BIN_INFO[c][0]}</div>'
             f'<h4>{C.CLASS_LABELS_TR[c]}</h4><div class="bn">{name}</div><p>{BIN_INFO[c][1]}</p>'
             f'<div class="tp">💡 {BIN_INFO[c][2]}</div></div>')
st.markdown(f"""<div class="sec" id="kutular"><div class="eyebrow">Kutu rehberi</div>
<div class="ttl">Hangi kutuya <b>ne atılır?</b></div>
<p class="lead">Renkler, Sıfır Atık Yönetmeliği’ndeki (Resmî Gazete, 12.07.2019) biriktirme ekipmanı renkleridir.</p>
<div class="bins">{bins}</div>
<div class="prts" style="margin-top:18px"><h5>🔧 Parçalarına ayır</h5><div class="sub">Birden çok malzemeden oluşan atıkları
bütün hâlde atmayın; parçalarına ayırıp her parçayı kendi kutusuna atın. (Çevre mühendisi görüşü)</div>{parca_html()}</div></div>""",
            unsafe_allow_html=True)

# ---------------- proje ----------------
kv = "".join(f'<div class="kv"><span>{k}</span><b>{v}</b></div>' for k, v in olc.items())
kv += f'<div class="kv"><span>Bu sunucuda hesaplama</span><b style="font-weight:500;font-size:12px">{getattr(model, "bilgi", "")}</b></div>'
st.markdown(f"""<div class="sec" id="proje"><div class="eyebrow">Proje</div>
<div class="ttl">Derin öğrenme ile <b>kampüs atıklarının</b> sınıflandırılması</div>
<div class="about"><div class="card"><h4>Nasıl geliştirildi?</h4><ul>
<li><b>Veri:</b> Mersin Üniversitesi kampüsünde ve evde çekilen 549 özgün fotoğraf, TrashNet veri seti ve kampüs zeminleriyle üretilen sentetik görüntüler.</li>
<li><b>Model:</b> 2 milyar görüntü-metin çiftiyle önceden eğitilmiş CLIP ViT-L/14 (Apple DFN-2B) görüntü vektörleri üzerinde doğrusal sınıflandırıcı, sınıf adlarıyla metin eşleşmesi (sıfır-atış) ile birleştirildi. İlk sürümdeki MobileNetV2'ye göre gerçek fotoğraflarda doğruluk %54,6'dan %79,6'ya çıktı (MobileNetV2, ResNet50, EfficientNetB0, GrabCut ve DINOv2/CLIP-B denendi).</li>
<li><b>Çerçeve:</b> Model fotoğrafın yalnızca ortasına bakar; böylece zemin yerine atığa odaklanır.</li>
<li><b>Gizlilik:</b> Giriş isteğe bağlı; hesap için yalnızca takma ad ve PIN (şifrelenmiş) tutulur. Fotoğraflar saklanmaz; yalnızca hesabı olan kullanıcı sonucu “yanlış” diye işaretleyip izin verirse modeli geliştirmek için saklanır.</li><li><b>Sınırlılık:</b> Model gerçek fotoğraflarda yaklaşık 10 atıktan 8’ini doğru tanıyor; en çok birden fazla malzemeden yapılmış atıklarda (ilaç blisteri, sigara paketi, metalize ambalaj) ve beyaz poşetlerde zorlanıyor. Emin olmadığında ikinci olasılığı gösterir; kararsız kaldığınızda kutunun üzerindeki işaretlere bakın.</li></ul></div>
<div class="card"><h4>🧠 {card.get('ad', 'CLIP ViT-L/14')}</h4>{kv}
<p style="color:var(--mute);font-size:13px;margin:10px 0 0">{card.get('not', '')}</p></div></div></div>
<div class="foot"><div><b>♻️ {APP_NAME}</b><br>{APP_TAGLINE}</div>
<div>Zeynep Betül Yılmaz · Bitirme Projesi<br>Mersin Üniversitesi Bilgisayar Mühendisliği · 2026</div></div>
""", unsafe_allow_html=True)
