"""Ayrıştır – yapay zekâ ile atık sınıflandırma ve geri dönüşüm yönlendirme (Streamlit web uygulaması).

Çalıştırma:  baslat.bat  (veya  python -m streamlit run app.py --server.address 0.0.0.0)
Telefondan:  "Dene" bölümündeki "Telefondan aç" sekmesindeki QR kodu okutun (aynı Wi-Fi).

Akış: fotoğraf -> EXIF yönü düzeltilir -> ortadan kare kırpılır (çerçeve) -> 224x224
      -> CLIP ViT-L/14 görüntü vektörü -> doğrusal sınıflandırıcı + sıfır-atış metin eşleşmesi
      -> 5 sınıf olasılığı -> Sıfır Atık kutu rengi.  (Önceki sürüm: MobileNetV2, bkz. README)
"""
import base64
import datetime
import hashlib
import hmac
import html
import io
import json
import os
import socket
import time
import urllib.parse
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
import kutu_qr  # noqa: E402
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
[data-testid="stCameraInput"] video{{transform:none!important}} /* arka kamera: ayna görüntüsü yok */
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
/* hesabım sayfası */
.wel{{position:relative;border-radius:28px;overflow:hidden;margin:18px 0 0;padding:34px clamp(22px,4vw,48px);color:#fff;
  background:radial-gradient(circle at 90% 10%,rgba(124,194,66,.45),transparent 45%),linear-gradient(120deg,#0b3d28,#0e5a3a 55%,#2e8b3e);animation:up .7s ease both}}
.wel h1{{font-size:clamp(30px,4.4vw,48px)!important;color:#fff!important;margin:0 0 8px!important;padding:0!important;font-weight:800!important}}
.wel p{{margin:0;font-size:17px;opacity:.93;max-width:720px}}
.wel .el{{display:inline-block;animation:wave 1.6s ease-in-out 2;transform-origin:70% 70%}}
@keyframes wave{{0%,100%{{transform:rotate(0)}}25%{{transform:rotate(18deg)}}50%{{transform:rotate(-8deg)}}75%{{transform:rotate(14deg)}}}}
.wel .cf{{position:absolute;width:8px;height:14px;border-radius:2px;top:-20px;animation:cf 3.2s ease-in 1 both}}
@keyframes cf{{to{{transform:translateY(260px) rotate(540deg);opacity:0}}}}
.wel .chip{{display:inline-block;margin:14px 8px 0 0;padding:6px 12px;border-radius:999px;background:rgba(255,255,255,.16);font-size:14px;font-weight:600}}
.kpi{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}}
.kpi div{{background:#fff;border:1px solid var(--line);border-radius:18px;padding:14px 16px;box-shadow:0 8px 22px rgba(14,90,58,.07);animation:up .6s ease both}}
.kpi b{{display:block;font:700 28px Outfit,system-ui,sans-serif;color:var(--g1)}}
.kpi span{{color:var(--mute);font-size:13.5px}}
@media(max-width:720px){{.kpi{{grid-template-columns:repeat(2,1fr)}}}}
.hb{{background:#fff;border:1px solid var(--line);border-radius:24px;padding:20px 22px;margin-top:16px}}
.hb h4{{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 4px}}
.hb .sub{{color:var(--mute);font-size:14px;margin-bottom:10px}}
.ak{{display:flex;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px solid var(--line);font-size:15px}}
.ak:last-child{{border:0}}
.ak span{{color:var(--mute);font-size:13.5px}}
.st-key-ustbar{{background:var(--soft);border:1px solid var(--line);border-radius:18px;padding:6px 12px;margin-top:10px}}
.st-key-ustbar p{{margin:0}}
@media(prefers-reduced-motion:reduce){{*{{animation:none!important;transition:none!important}}}}
</style>
""", unsafe_allow_html=True)


# Kamera görüntüsüne çerçeve: kısa kenarın %80'i (modelin baktığı kare, CROP). Video boyutunu ölçüp CSS değişkenine yazar.
# Arka kamera: Streamlit'in kamera bileşeni ön kamerayı ister; tarayıcının kamera isteğini arka kameraya çeviririz
# (yalnızca bu sayfa için). Ön kameraya gerek yok: atık ve kutu etiketi arka kamerayla çekilir.
components.html(f"""<script>
const W = window.parent, D = W.document;
const md = W.navigator.mediaDevices;
if (md && md.getUserMedia && !md.__ayristir) {{
  const asil = md.getUserMedia.bind(md);
  md.getUserMedia = (c) => {{
    if (c && c.video) {{
      const v = (typeof c.video === "object") ? Object.assign({{}}, c.video) : {{}};
      if (!v.deviceId) v.facingMode = {{ ideal: "environment" }};
      v.width = {{ ideal: 1280 }};  // Streamlit kutunun genişliğini (~320 px) ister; QR ve sınıflandırma için çok küçük
      c = Object.assign({{}}, c, {{ video: v }});
    }}
    return asil(c);
  }};
  md.__ayristir = true;
}}
setInterval(() => D.querySelectorAll('[data-testid="stCameraInput"] video, [data-testid="stCameraInput"] img')
  .forEach(v => {{ const r = v.getBoundingClientRect();
    if (r.width && r.height) v.parentElement.style.setProperty('--ayrk', ({CROP} * Math.min(r.width, r.height)) + 'px'); }}), 400);
</script>""", height=0)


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
    v = model.vektor(crop)
    prob = model.olasilik(crop, v)
    return prob, time.perf_counter() - t, v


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
KUTU_ANAHTAR = kutu_qr.anahtar(st.secrets)  # QR etiket imzası; Streamlit Secrets: KUTU_SIRRI
card = model_card()
depo = get_depo()
for k, v in (("history", []), ("feedback", []), ("user", None), ("giris_hata", 0), ("anon_atis", 0), ("sayfa", "ana"),
             ("yukle_no", 0), ("kamera_acik", False), ("atik_vek", None), ("atik_zaman", 0.0), ("kutu_ac", False),
             ("kutu_sonuc", {}), ("anon_hash", set()), ("hosgeldin", False)):
    st.session_state.setdefault(k, v)


def foto_hash(im):
    return hashlib.sha1(np.asarray(im.convert("L").resize((48, 48))).tobytes()).hexdigest()


def kutu_dogrula(kimg, hedef):
    """Önce QR etiketi aranır (tür kesin bilinir); yoksa CLIP ile kutu fotoğrafı denetlenir.
    Döner: (kabul, mesaj, ayrıntı). ayrıntı["qr_id"] etiket okunduysa doludur."""
    metinler = kutu_qr.qr_oku(kimg)
    if metinler:
        bilgi = kutu_qr.kod_coz(KUTU_ANAHTAR, kutu_qr.adresten_kod(metinler[0]))
        if bilgi is None:
            return False, ("Bu QR geçerli bir Ayrıştır kutu etiketi değil." if KUTU_ANAHTAR else
                           "QR etiket doğrulaması bu sunucuda henüz açılmadı (KUTU_SIRRI ayarlanmamış)."), {}
        ekran = model.qr_ekranda_mi(kimg)
        ayr = {"qr_ekran": round(ekran, 3)}
        if ekran >= 0.7:  # etiketin telefon/bilgisayar ekranındaki fotoğrafı
            return False, "Etiket bir ekranda gibi görünüyor. Kutunun üzerindeki etiketi canlı çek.", ayr
        ayr.update(qr_id=bilgi["id"], qr_tur=bilgi["tur"])
        if bilgi["tur"] != hedef:
            return False, f"_tur_:{bilgi['tur']}", ayr
        return True, "", ayr
    return model.kutu_kontrol(kimg.crop(frame_box(kimg)), hedef, st.session_state.atik_vek)


def foto_bayt(im):
    k = im.copy()
    k.thumbnail((900, 900))
    b = io.BytesIO()
    k.save(b, "JPEG", quality=88)  # yeniden kaydetme EXIF/konum bilgisini atar
    return b.getvalue()

# ---------------- oturum: "bu cihazda beni hatırla" (imzalı çerez; PIN saklanmaz) ----------------
@st.cache_resource
def _oturum_sirri():
    v = None
    try:
        v = st.secrets.get("OTURUM_SIRRI") or st.secrets.get("SUPABASE_SERVICE_KEY")
    except Exception:
        pass
    v = v or os.environ.get("SUPABASE_SERVICE_KEY") or os.urandom(32).hex()  # sır yoksa: yeniden başlayınca çerezler geçersizleşir
    return hashlib.sha256(("ayristir-oturum:" + v).encode()).digest()


def oturum_jetonu(nick, gun=30):
    son = int(time.time()) + gun * 86400
    imza = hmac.new(_oturum_sirri(), f"{nick}.{son}".encode(), hashlib.sha256).hexdigest()[:32]
    return urllib.parse.quote(f"{nick}.{son}.{imza}")


def jeton_nick(jeton):
    try:
        nick, son, imza = urllib.parse.unquote(jeton).rsplit(".", 2)
        dogru = hmac.new(_oturum_sirri(), f"{nick}.{son}".encode(), hashlib.sha256).hexdigest()[:32]
        return nick if int(son) > time.time() and hmac.compare_digest(dogru, imza) else None
    except Exception:
        return None


def cerez(deger, gun):
    components.html(f"""<script>window.parent.document.cookie = "ayr_oturum={deger}; max-age={int(gun * 86400)}; path=/; samesite=lax; secure";</script>""",
                    height=0)


if st.session_state.get("cerez_yaz"):
    cerez(st.session_state.pop("cerez_yaz"), 30)
if st.session_state.get("cerez_sil"):
    st.session_state.pop("cerez_sil")
    cerez("", 0)
elif st.session_state.user is None and not st.session_state.get("cerez_denendi"):
    st.session_state.cerez_denendi = True
    try:
        nick = jeton_nick(st.context.cookies.get("ayr_oturum", ""))
        u = depo.kullanici(nick) if nick else None
        if u:
            st.session_state.user = u
    except Exception:
        pass


def cikis():
    st.session_state.user = None
    st.session_state.sayfa = "ana"
    st.session_state.cerez_sil = True
    st.rerun()


def selam():
    saat = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3))).hour
    return "Günaydın" if 5 <= saat < 12 else "İyi günler" if saat < 18 else "İyi akşamlar" if saat < 23 else "İyi geceler"


def gunluk_grafik(gunluk):
    """Son 14 günün atık sayısı (tek seri, çubuk). Bugün koyu yeşil."""
    W, H, ust, alt = 640, 190, 24, 34
    mx = max([n for _, n in gunluk] + [1])
    bw = (W - 20) / len(gunluk)
    p = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto" role="img" aria-label="Son 14 günde atılan atıklar">',
         f'<line x1="10" y1="{H - alt}" x2="{W - 10}" y2="{H - alt}" stroke="#e3e8e4"/>']
    for i, (g, n) in enumerate(gunluk):
        h = (H - alt - ust) * n / mx
        x = 10 + i * bw + 4
        renk = "#0e5a3a" if i == len(gunluk) - 1 else "#2e8b3e"
        p.append(f'<g><title>{g[8:10]}.{g[5:7]}: {n} atık</title><rect x="{x:.1f}" y="{H - alt - max(h, 2):.1f}" width="{bw - 8:.1f}" '
                 f'height="{max(h, 2):.1f}" rx="4" fill="{renk if n else "#dfe7e1"}"><animate attributeName="height" from="0" to="{max(h, 2):.1f}" dur=".8s"/>'
                 f'<animate attributeName="y" from="{H - alt}" to="{H - alt - max(h, 2):.1f}" dur=".8s"/></rect>')
        if n:
            p.append(f'<text x="{x + (bw - 8) / 2:.1f}" y="{H - alt - h - 4:.1f}" text-anchor="middle" font-size="17" font-weight="600" fill="#14201a">{n}</text>')
        if (len(gunluk) - 1 - i) % 3 == 0:
            p.append(f'<text x="{x + (bw - 8) / 2:.1f}" y="{H - 6}" text-anchor="middle" font-size="16" fill="#5b6b62">'
                     f'{"bugün" if i == len(gunluk) - 1 else g[8:10] + "." + g[5:7]}</text>')
        p.append("</g>")
    p.append("</svg>")
    return "".join(p)


def hesap_sayfasi(user):
    try:
        ist = oyun.istatistik(depo, user["id"])
    except Exception:
        ist = {"puan": 0, "adet": 0, "turler": {}, "seri": 0, "geri_bildirim": 0, "gunluk": [], "son": [], "bugun": 0, "hafta": 0}
    try:
        tp = depo.topluluk()
    except Exception:
        tp = {"toplam": 0, "fakulteler": [], "liderler": []}
    sv = oyun.seviye(ist["puan"])
    st.markdown(f'''<div class="nav"><a class="logo" href="#"><span class="mk">♻️</span>{APP_NAME}</a>
<div class="links"><span style="color:var(--mute);font-weight:500">🌳 Hesabım · {html.escape(user["nick"])}</span></div></div>''', unsafe_allow_html=True)
    b1, b2, b3 = st.columns([1.3, 1, 1])
    if b1.button("♻️ Atık at (ana sayfa)", use_container_width=True, type="primary"):
        st.session_state.sayfa = "ana"
        st.rerun()
    b2.write("")
    if b3.button("Çıkış yap", use_container_width=True):
        cikis()

    # --- karşılama
    ilk = st.session_state.pop("hosgeldin", False)
    if ist["adet"] == 0:
        mesaj = "İlk atığını doğru kutuya atıp kutunun fotoğrafını çek; tohumun filizlensin 🌱"
    elif ist["bugun"]:
        mesaj = f"Bugün {ist['bugun']} atık attın, harika gidiyorsun!"
    elif ist["seri"]:
        mesaj = f"{ist['seri']} günlük serin var; bugün bir atık atarsan seri devam eder 🔥"
    else:
        mesaj = "Bir süredir yoktun; ağacın seni bekliyor. Bugün bir atıkla yeniden başla!"
    sonraki = (f"{sv['sonraki_ad']} seviyesine {sv['sonraki'] - ist['puan']} puan kaldı" if sv["sonraki"] else "En yüksek seviyedesin!")
    konf = "".join(f'<i class="cf" style="left:{(i * 37) % 100}%;background:{["#7cc242", "#F2C200", "#1E5AA8", "#ff8a65", "#fff"][i % 5]};'
                   f'animation-delay:{(i % 9) * 0.15:.2f}s"></i>' for i in range(26)) if ilk else ""
    st.markdown(f'''<div class="wel">{konf}<h1>{"Hoş geldin" if ilk else selam()}, {html.escape(user["nick"])} <span class="el">👋</span></h1>
<p>{mesaj}</p><span class="chip">{sv["emoji"]} {sv["ad"]}</span><span class="chip">{sonraki}</span>
<span class="chip">🏛️ {html.escape(user.get("fakulte") or "Fakülte seçilmedi")}</span></div>''', unsafe_allow_html=True)

    # --- sayılar
    st.markdown(f'''<div class="kpi"><div><b>{ist["puan"]}</b><span>puan</span></div><div><b>{ist["adet"]}</b><span>doğrulanmış atık</span></div>
<div><b>{ist["seri"]}</b><span>gün üst üste</span></div><div><b>{ist["hafta"]}</b><span>bu hafta</span></div></div>''', unsafe_allow_html=True)

    # --- ağaç ve temalar
    with st.container(key="hesap"):
        acik = {t for t in oyun.TEMALAR if sv["no"] >= oyun.TEMA_KILIDI.get(t, 0)}
        kayitli = user.get("tema") if user.get("tema") in oyun.TEMALAR else "kampus"
        tema = st.radio("Tema", list(oyun.TEMALAR), index=list(oyun.TEMALAR).index(kayitli), horizontal=True,
                        format_func=lambda t: oyun.TEMALAR[t] + ("" if t in acik else " 🔒"), label_visibility="collapsed")
        if tema not in acik:
            st.info(f"🔒 {oyun.TEMALAR[tema]} teması {oyun.SEVIYELER[oyun.TEMA_KILIDI[tema]][1]} seviyesinde açılır. Şimdilik önizleme.")
        elif tema != kayitli:
            try:
                depo.tema_kaydet(user["id"], tema)
            except Exception:
                pass
            st.session_state.user = dict(user, tema=tema)
        st.markdown(f'''<div style="max-width:900px;margin:6px auto 0">{oyun.sahne(tema, sv["no"], sv["oran"])}</div>
<div class="lv"><span>{sv["emoji"]} {sv["ad"]}</span><span style="color:var(--mute);font-weight:500">{sonraki}</span></div>
<div class="pb"><i style="width:{max(3, 100 * sv["oran"]):.0f}%"></i></div>''', unsafe_allow_html=True)

    # --- gelişim
    g1, g2 = st.columns([1.4, 1])
    g1.markdown(f'''<div class="hb"><h4>📈 Son 14 gün</h4><div class="sub">Her gün kaç atığı doğru kutuya attığın</div>
{gunluk_grafik(ist["gunluk"]) if ist["gunluk"] else ""}</div>''', unsafe_allow_html=True)
    top = max(1, ist["adet"])
    tur = "".join(f'''<div class="bar"><div class="l"><span>{BIN_INFO[c][0]} {C.CLASS_LABELS_TR[c]}</span><b>{ist["turler"].get(c, 0)}</b></div>
<div class="tr"><div class="fi" style="width:{max(1.0, 100 * ist["turler"].get(c, 0) / top):.1f}%;background:{C.BIN_COLORS[c][1]}"></div></div></div>'''
                  for c in C.CLASSES)
    g2.markdown(f'<div class="hb"><h4>🗑️ Hangi kutuya ne kadar?</h4><div class="sub">Toplam {ist["adet"]} atık</div>{tur}</div>',
                unsafe_allow_html=True)

    # --- fakülte
    fd = oyun.fakulte_durumu(tp, user.get("fakulte"))
    if fd is None:
        with st.container(border=True):
            st.markdown("**🏛️ Fakülteni seç, fakültenin yarıştaki ilerlemesini gör**")
            fk = st.selectbox("Fakülte", oyun.FAKULTELER, label_visibility="collapsed")
            if st.button("Kaydet", key="fak_kaydet"):
                try:
                    depo.fakulte_kaydet(user["id"], fk)
                    st.session_state.user = dict(user, fakulte=fk)
                except Exception:
                    st.error("Kaydedilemedi; biraz sonra tekrar dene.")
                st.rerun()
    else:
        pay = f"%{100 * ist['puan'] / fd['puan']:.0f}" if fd["puan"] else "—"
        sira = f"{fd['sira']}. / {fd['toplam_fak']}" if fd["sira"] else "henüz sırada değil"
        hedef = (f"Bir üst sırada {fd['ust']} var; geçmek için {fd['fark']} puan gerekiyor." if fd["ust"] else
                 ("Fakülten yarışta birinci! 🏆" if fd["sira"] == 1 else "İlk atığınla fakülten sıralamaya girer."))
        st.markdown(f'''<div class="hb"><h4>🏛️ {html.escape(user["fakulte"])}</h4><div class="sub">{hedef}</div>
<div class="kpi" style="margin:8px 0 12px"><div><b>{sira}</b><span>fakülteler yarışı</span></div><div><b>{fd["puan"]}</b><span>fakülte puanı</span></div>
<div><b>{fd["adet"]}</b><span>fakültenin atığı</span></div><div><b>{pay}</b><span>senin katkın</span></div></div>
<div style="max-width:900px">{oyun.topluluk_sahnesi(fd["adet"], user["fakulte"] + " ormanı")}</div>
<div class="sub" style="margin-top:8px">Fakültenin attığı her 10 atık bu ormana bir ağaç ekler; {fd["kisi"]} kişi katkı veriyor.</div></div>''',
                    unsafe_allow_html=True)

    # --- rozetler ve son atıklar
    kz = oyun.rozetler(ist)
    son = "".join(f'<div class="ak"><b>{BIN_INFO[a["sinif"]][0]} {C.CLASS_LABELS_TR[a["sinif"]]}</b><span>+{a["puan"]} · '
                  f'{oyun._gun(a["zaman"])[8:10]}.{oyun._gun(a["zaman"])[5:7]}</span></div>' for a in ist["son"]) or \
        '<div class="sub">Henüz atık yok.</div>'
    r1, r2 = st.columns([1.4, 1])
    r1.markdown(f'<div class="hb"><h4>🏅 Rozetler · {len(kz)}/{len(oyun.ROZETLER)}</h4><div class="rz">' +
                "".join(f'<div class="{"" if a in kz else "yok"}"><span>{e}</span><b>{ad}</b>{ac}</div>' for a, e, ad, ac in oyun.ROZETLER) +
                "</div></div>", unsafe_allow_html=True)
    r2.markdown(f'<div class="hb"><h4>🕒 Son atıkların</h4>{son}</div>', unsafe_allow_html=True)
    if not getattr(depo, "kalici", False):
        st.caption("Deneme modu: kalıcı veritabanı bağlı olmadığı için puanlar uygulama yeniden başlayınca sıfırlanır.")
    st.markdown(f'''<div class="foot"><div><b>♻️ {APP_NAME}</b><br>{APP_TAGLINE}</div>
<div>Zeynep Betül Yılmaz · Bitirme Projesi<br>Mersin Üniversitesi Bilgisayar Mühendisliği · 2026</div></div>''', unsafe_allow_html=True)


def yonetici_sayfasi():
    """?yonetici=1 : QR kutu etiketi üretimi. Streamlit Secrets: YONETICI_PIN ve KUTU_SIRRI."""
    st.markdown(f'''<div class="nav"><a class="logo" href="#"><span class="mk">♻️</span>{APP_NAME}</a>
<div class="links"><span style="color:var(--mute);font-weight:500">🏷️ Kutu etiketleri · yönetici</span></div></div>''', unsafe_allow_html=True)
    try:
        dogru_pin = st.secrets.get("YONETICI_PIN")
    except Exception:
        dogru_pin = None
    dogru_pin = dogru_pin or os.environ.get("YONETICI_PIN")
    if not dogru_pin or not KUTU_ANAHTAR:
        st.warning("Etiket üretmek için Streamlit Secrets'a **YONETICI_PIN** ve **KUTU_SIRRI** eklenmeli "
                   "(bkz. README, “QR kutu etiketleri”).")
        return
    if st.session_state.get("yon_hata", 0) >= 5:
        st.error("Çok fazla hatalı deneme.")
        return
    if not st.session_state.get("yonetici"):
        with st.form("yon_giris"):
            pn = st.text_input("Yönetici PIN'i", type="password")
            if st.form_submit_button("Giriş", type="primary"):
                time.sleep(1)
                if hmac.compare_digest(pn.strip(), str(dogru_pin)):
                    st.session_state.yonetici = True
                    st.rerun()
                st.session_state.yon_hata = st.session_state.get("yon_hata", 0) + 1
                st.error("PIN hatalı.")
        return
    st.markdown("### 🏷️ QR kutu etiketi üret")
    st.caption("Her satır bir kutu türü ve konum. Etiketler A4'e altışar basılır; kesip kutunun kapağına ya da ön yüzüne yapıştırın. "
               "Her etiketin kendi kodu vardır; aynı yere birden çok kutu için adet artırın.")
    tablo = st.data_editor(
        [{"tur": "plastik", "konum": "Mühendislik Fakültesi girişi", "adet": 1},
         {"tur": "kagit_karton", "konum": "Mühendislik Fakültesi girişi", "adet": 1},
         {"tur": "cam", "konum": "Mühendislik Fakültesi girişi", "adet": 1},
         {"tur": "metal", "konum": "Mühendislik Fakültesi girişi", "adet": 1},
         {"tur": "diger", "konum": "Mühendislik Fakültesi girişi", "adet": 1}],
        num_rows="dynamic", use_container_width=True, key="etiket_tablo",
        column_config={"tur": st.column_config.SelectboxColumn("Kutu türü", options=C.CLASSES, required=True),
                       "konum": st.column_config.TextColumn("Konum", max_chars=40, required=True),
                       "adet": st.column_config.NumberColumn("Adet", min_value=1, max_value=30, step=1, required=True)})
    if st.button("Etiketleri üret", type="primary"):
        ets = []
        for r in tablo:
            if r.get("tur") in C.CLASSES and (r.get("konum") or "").strip():
                for _ in range(int(r.get("adet") or 1)):
                    ets.append({"kod": kutu_qr.kod_uret(KUTU_ANAHTAR, r["tur"]), "tur": r["tur"], "konum": r["konum"].strip()[:40]})
        if not ets:
            st.error("En az bir satıra tür ve konum yazın.")
        else:
            st.session_state.etiket_pdf = kutu_qr.etiket_pdf(
                ets, {c: C.BIN_COLORS[c][1] for c in C.CLASSES}, {c: C.CLASS_LABELS_TR[c] for c in C.CLASSES},
                {c: C.BIN_COLORS[c][0] for c in C.CLASSES})
            st.session_state.etiket_csv = ("kutu_kodu,tur,konum\n" + "".join(f'{e["kod"][:5]},{e["tur"]},"{e["konum"]}"\n' for e in ets)).encode("utf-8")
            st.session_state.etiket_n = len(ets)
    if st.session_state.get("etiket_pdf"):
        st.success(f"{st.session_state.etiket_n} etiket hazır.")
        d1, d2 = st.columns(2)
        d1.download_button("📄 Etiketleri indir (PDF, A4)", st.session_state.etiket_pdf, "ayristir_kutu_etiketleri.pdf",
                           "application/pdf", use_container_width=True, type="primary")
        d2.download_button("📋 Kutu listesi (CSV)", st.session_state.etiket_csv, "ayristir_kutular.csv", "text/csv",
                           use_container_width=True)
        st.caption("Kutu listesini sakla: hangi kodun hangi kutuda olduğunu gösterir. Bir etiket kaybolursa yenisini üretmen yeterli.")


if st.query_params.get("yonetici") == "1":
    yonetici_sayfasi()
    st.stop()

if st.session_state.user and st.session_state.sayfa == "hesabim":
    hesap_sayfasi(st.session_state.user)
    st.stop()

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

_k = st.query_params.get("k")
if _k:
    _b = kutu_qr.kod_coz(KUTU_ANAHTAR, _k)
    if _b:
        st.info(f"📍 Bu bir Ayrıştır kutusu: **{C.BIN_COLORS[_b['tur']][0]} ({C.CLASS_LABELS_TR[_b['tur']]})**. Puan kazanmak için: "
                f"1) aşağıda atığının fotoğrafını çek, 2) atığı kutuya at, 3) “Kutunun fotoğrafını çek” deyip bu etiketi "
                f"uygulamanın kamerasıyla çek.")
    else:
        st.warning("Bu QR geçerli bir Ayrıştır kutu etiketi değil.")

if st.session_state.user:
    with st.container(key="ustbar"):
        u1, u2 = st.columns([2.2, 1], vertical_alignment="center")
        u1.markdown(f"👋 {selam()}, **{html.escape(st.session_state.user['nick'])}**. Atığını at, sonra gelişimini Hesabım sayfasında gör.")
        if u2.button("🌳 Hesabım", use_container_width=True, type="primary", key="ust_hesabim"):
            st.session_state.sayfa = "hesabim"
            st.rerun()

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
        n_y = st.session_state.yukle_no  # "Yeni atık" ile artar; yükleme kutularını sıfırlar
        cam = None
        if not st.session_state.kamera_acik:
            if st.button("📸 Çerçeveli kamerayı aç (önerilen)", type="primary", use_container_width=True):
                st.session_state.kamera_acik = True
                st.rerun()
        else:
            st.caption("Atığı yeşil karenin içine, tek başına al; model yalnızca bu kareye bakar. Tarayıcı bir kez kamera izni ister.")
            cam = st.camera_input("Atığın fotoğrafını çekin", label_visibility="collapsed", key=f"kamera_{n_y}")
            if st.button("Kamerayı kapat", key="kamera_kapat"):
                st.session_state.kamera_acik = False
                st.rerun()
        # type filtresi yok: Samsung Internet gibi tarayıcılar kamera fotoğrafını uzantısız adla gönderebiliyor ve
        # Streamlit bunu sessizce reddediyordu. Dosyanın görüntü olup olmadığını aşağıda kendimiz denetliyoruz.
        file = st.file_uploader("…ya da galeriden seç / telefonun kendi kamerasıyla çek (bu yolda çerçeve gösterilemez)",
                                key=f"yukle_{n_y}")
        up = cam or file
        if up is not None:
            uid = (getattr(up, "file_id", None) or getattr(up, "name", "kamera"), getattr(up, "size", 0))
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
        prob, dt, vek = predict(model, img)
        k = int(prob.argmax())
        cls = C.CLASSES[k]
        bin_name, color = C.BIN_COLORS[cls]
        tc = ICON_BG.get(cls, "#ffffff")
        key = foto_hash(img)  # ad/boyut değil içerik: aynı adlı iki telefon fotoğrafı da ayrı sayılır
        if st.session_state.get("last") != key:
            st.session_state.last = key
            st.session_state.history.append(cls)
            st.session_state.rated = False
            st.session_state.atildi = None
            st.session_state.kutu_ac = False
            st.session_state.atik_vek, st.session_state.atik_zaman = vek, time.time()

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

        # ---- kutuya at: puan yalnızca kutunun canlı çekilen fotoğrafı doğrulanınca (galeriden seçilemez)
        with aksiyon.container(border=True):
            if st.session_state.get("atildi"):
                st.success(st.session_state.atildi)
            else:
                hedef = cls
                if prob[k] < EMIN_ESIK:
                    hedef = st.selectbox("Model emin değil. Hangi kutuya atacaksın?", C.CLASSES, index=k,
                                         format_func=lambda c: f"{BIN_INFO[c][0]} {C.CLASS_LABELS_TR[c]} → {C.BIN_COLORS[c][0]}")
                kutu_adi = C.BIN_COLORS[hedef][0]
                st.markdown(f"**♻️ Atığı {kutu_adi.lower()}ya at, kutunun fotoğrafını çek**")
                kalan = oyun.KUTU_SURE_DK * 60 - (time.time() - st.session_state.atik_zaman)
                if kalan <= 0:
                    st.warning(f"Kutu fotoğrafı için süre ({oyun.KUTU_SURE_DK} dk) doldu. Atığın fotoğrafını yeniden çek.")
                elif not st.session_state.kutu_ac:
                    st.caption(f"Puan, atığı attığın anda kutunun canlı çekilen fotoğrafıyla kazanılır; galeriden fotoğraf "
                               f"seçilemez. Kutuda Ayrıştır QR etiketi varsa {oyun.PUAN_ATIK}, yoksa {oyun.PUAN_QRSIZ} puan. "
                               f"{int(kalan // 60) + 1} dakika içinde çek.")
                    if st.button(f"📸 {kutu_adi}nun fotoğrafını çek", use_container_width=True, type="primary"):
                        st.session_state.kutu_ac = True
                        st.rerun()
                else:
                    st.caption("Kutunun üzerindeki Ayrıştır QR etiketini yeşil karenin içine al ve çek. Etiket yoksa "
                               "kutunun kendisini çerçevele; yan yana birkaç kutu varsa yalnızca attığın kutuyu.")
                    kf = st.camera_input("Kutunun fotoğrafı", label_visibility="collapsed", key=f"kutu_{key}")
                    if kf is not None:
                        try:
                            kimg = ImageOps.exif_transpose(Image.open(kf)).convert("RGB")
                        except Exception:
                            kimg = None
                        if kimg is not None:
                            kh = foto_hash(kimg)
                            sonuc = st.session_state.kutu_sonuc.get((kh, hedef))
                            if sonuc is None:
                                sonuc = kutu_dogrula(kimg, hedef)
                                st.session_state.kutu_sonuc[(kh, hedef)] = sonuc
                            ok, mesaj, ayr = sonuc
                            qr_id = ayr.get("qr_id")
                            if not ok:
                                if mesaj.startswith("_tur_:"):
                                    gor = mesaj.split(":", 1)[1]
                                    mesaj = (f"Bu etiket bir {C.BIN_COLORS[gor][0].lower()}ya ait; atığın {kutu_adi.lower()}ya gitmeli."
                                             if ayr.get("qr_id") else
                                             f"Bu bir {C.BIN_COLORS[gor][0].lower()} gibi görünüyor; atığın {kutu_adi.lower()}ya "
                                             f"gitmeli. Doğru kutuya attıysan kutuyu ya da etiketini yakından tekrar çek.")
                                st.error(mesaj)
                                st.caption("Tekrar çekmek için fotoğrafın altındaki “Clear photo” düğmesine bas.")
                            else:
                                ozet = f"{key}:{kh}" + (f":q{qr_id}" if qr_id else "")
                                try:
                                    if user:
                                        puan, hata = oyun.kutuya_at(depo, user["id"], hedef, float(prob[k]), ozet, prob[k] < EMIN_ESIK,
                                                                    qr_id)
                                        nasil = (f"QR etiketi okundu ({ayr.get('konum') or 'kutu ' + qr_id})" if qr_id else
                                                 "Kutu fotoğrafla doğrulandı (etiketli kutularda puan iki kat)")
                                        st.session_state.atildi = hata or (f"✅ {nasil}: +{puan} puan! Ağacın büyüyor 🌱 "
                                                                           "(gelişimini Hesabım sayfasında görebilirsin)")
                                        if puan:
                                            st.toast(f"+{puan} puan", icon="🌱")
                                            st.balloons()
                                    elif key in st.session_state.anon_hash:
                                        st.session_state.atildi = "Bu atık zaten sayıldı; yeni bir atıkla devam et."
                                    elif st.session_state.anon_atis < oyun.SAATLIK_SINIR:
                                        depo.atis_ekle(None, hedef, float(prob[k]), 0, ozet, prob[k] < EMIN_ESIK)
                                        st.session_state.anon_atis += 1
                                        st.session_state.anon_hash.add(key)
                                        st.session_state.atildi = ("Kutu doğrulandı ✅ Atığın kampüs ormanına katkı sağladı 🌳 "
                                                                   "Hesap açarsan kendi ağacını da büyütürsün.")
                                    else:
                                        st.session_state.atildi = "Bu oturumda yeterince atık sayıldı, teşekkürler!"
                                except Exception:
                                    st.session_state.atildi = "Kayıt şu an yapılamadı; biraz sonra tekrar dene."
                                st.session_state.kutu_ac = False
                                st.rerun()
                    if st.button("Vazgeç", key="kutu_vazgec"):
                        st.session_state.kutu_ac = False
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

        if st.button("🔄 Yeni atık fotoğrafı", use_container_width=True, key="yeni_atik"):
            st.session_state.yukle_no += 1
            st.session_state.example = None
            st.session_state.upload_id = None
            st.session_state.kutu_ac = False
            st.rerun()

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
Puan, fotoğraf çekince değil atığı doğru kutuya atıp kutunun fotoğrafını canlı çektiğinde kazanılır.</p></div>""", unsafe_allow_html=True)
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
                        hatirla = st.checkbox("Bu cihazda beni hatırla (30 gün)", value=True,
                                              help="Ortak kullanılan bir bilgisayardaysan işaretleme.")
                        if st.form_submit_button("Giriş yap", use_container_width=True, type="primary"):
                            try:
                                u = oyun.giris(depo, n.strip(), pn.strip())
                            except Exception:
                                u = None
                            if u:
                                st.session_state.user = u
                                st.session_state.giris_hata = 0
                                st.session_state.sayfa, st.session_state.hosgeldin = "hesabim", True
                                if hatirla:
                                    st.session_state.cerez_yaz = oturum_jetonu(u["nick"])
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
                                st.session_state.sayfa, st.session_state.hosgeldin = "hesabim", True
                                st.session_state.cerez_yaz = oturum_jetonu(u["nick"])
                                st.rerun()
                st.caption("PIN'ini unutursan geri alınamaz; yeni bir takma adla hesap açabilirsin.")
    else:
        try:
            ist = oyun.istatistik(depo, user["id"])
        except Exception:
            ist = {"puan": 0, "adet": 0, "seri": 0}
        sv = oyun.seviye(ist["puan"])
        b1, b2 = st.columns([1.35, 1])
        b1.markdown(f'<div style="max-width:620px">{oyun.sahne(user.get("tema") or "kampus", sv["no"], sv["oran"])}</div>',
                    unsafe_allow_html=True)
        with b2:
            st.markdown(f"""<h3 style="margin:0;font-family:Outfit,system-ui,sans-serif">{html.escape(user['nick'])} · {sv['emoji']} {sv['ad']}</h3>
<div class="pb" style="margin-top:12px"><i style="width:{max(3, 100 * sv['oran']):.0f}%"></i></div>
<div class="mini"><div><b>{ist['puan']}</b><span>puan</span></div><div><b>{ist['adet']}</b><span>atık</span></div>
<div><b>{ist['seri']}</b><span>gün üst üste</span></div></div>""", unsafe_allow_html=True)
            if st.button("🌳 Hesabım: gelişimim, temalar, fakültem", use_container_width=True, type="primary", key="agac_hesabim"):
                st.session_state.sayfa = "hesabim"
                st.rerun()
            if st.button("Çıkış yap", key="agac_cikis"):
                cikis()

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
