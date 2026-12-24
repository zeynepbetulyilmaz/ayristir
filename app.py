"""Ayrıştır – yapay zekâ ile atık sınıflandırma ve geri dönüşüm yönlendirme (Streamlit web uygulaması).

Çalıştırma:  python -m streamlit run app.py
Akış: fotoğraf -> EXIF yönü düzeltilir -> ortadan kare kırpılır (çerçeve) -> 224x224
      -> CLIP ViT-L/14 görüntü vektörü -> doğrusal sınıflandırıcı + sıfır-atış metin eşleşmesi
      -> 5 sınıf olasılığı -> Sıfır Atık kutu rengi.  (Önceki sürüm: MobileNetV2, bkz. README)
Diller: Türkçe ve İngilizce (dil.py, ceviri_en.py). Açık ve koyu tema cihaz ayarını izler.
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

import numpy as np
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageDraw, ImageOps

try:  # Samsung/iPhone kameraları HEIC kaydedebilir
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:
    pass

import clip_model
import config as C
import kutu_qr
import oyun
import sahneler
from dil import DILLER, sayi, t, yuzde
from ikonlar import ikon

APP_NAME = "Ayrıştır"
ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
EXAMPLES = ASSETS / "ornekler"
CROP = 0.8  # çerçeve: fotoğrafın ortasındaki karenin kenarı / kısa kenar
KAFA = "clip_l14_kafa.npz"  # sınıflandırıcı katmanı; görüntü kulesi ilk açılışta indirilir (clip_model.py)
EMIN_ESIK = 0.45  # bu güvenin altında "emin değil" sayılır (çapraz doğrulamada örneklerin ~%85'i üstünde)

SINIF_IKON = {"plastik": "milk", "kagit_karton": "package", "cam": "wine", "metal": "cylinder", "diger": "trash-2"}
BIN_INFO = {  # kutuya ne atılır (Sıfır Atık Yönetmeliği, 2019)
    "plastik": ("Pet şişe, deterjan şişesi, temiz poşet ve ambalaj.", "Şişeyi boşaltıp ezin, kapağını ayrı atın."),
    "kagit_karton": ("Gazete, defter, karton kutu, temiz kâğıt.", "Kartonu katlayıp yassılaştırın; ıslak kâğıt atmayın."),
    "cam": ("Cam şişe ve kavanoz.", "Kapağını çıkarın; kırık bardak ve ayna atılmaz."),
    "metal": ("İçecek kutusu, konserve, metal kapak, alüminyum folyo.", "İçini boşaltıp mümkünse ezin."),
    "diger": ("Kirli, yağlı veya ayrılamayan karma malzemeli atıklar: kullanılmış peçete, plastik kaplı karton bardak, "
              "metalize cips paketi, izmarit.",
              "Birden çok malzemeden oluşan atığı önce parçalarına ayırın (aşağıdaki rehber); ayrılamayanı çöpe atın."),
}
# Çok parçalı atıklar: parçalar ayrı kutulara (Çevre Mühendisliği görüşü, 1 Aralık 2026)
PARCALAR = [("Sigara paketi", [("Jelatin (dış ambalaj)", "plastik"), ("Karton kutu", "kagit_karton")]),
            ("Tuzluk, kavanoz", [("Metal kapak", "metal"), ("Cam gövde", "cam")])]
PARCA_GORUNSUN = {"diger", "cam", "kagit_karton", "metal", "plastik"}
KOYU_YAZI = {"plastik", "metal"}  # açık renkli kutularda koyu yazı

# Model başarımı: nesne bazlı 3 katlı çapraz doğrulama, 549 özgün fotoğraf / 48 atık (outputs/cvoz_*.json, cv4_*.json)
PERF_MODELLER = [("MobileNetV2 (ilk sürüm)", 54.6), ("CLIP ViT-B/16 + sınıflandırıcı", 63.9),
                 ("CLIP ViT-B/16 + sıfır-atış", 67.4), ("CLIP ViT-L/14 + sıfır-atış (şimdiki)", 79.6)]
PERF_SINIF = {"plastik": (106, 127), "kagit_karton": (32, 53), "cam": (42, 42), "metal": (136, 149), "diger": (121, 178)}


def sinif_adi(c):
    return t(C.CLASS_LABELS_TR[c])


def kutu_adi(c):
    return t(C.BIN_COLORS[c][0])


st.set_page_config(page_title=f"{APP_NAME} – Atığım hangi kutuya?", page_icon="♻️", layout="wide",
                   initial_sidebar_state="collapsed")

# ---------------- durum ----------------
for k, v in (("history", []), ("feedback", []), ("user", None), ("giris_hata", 0), ("anon_atis", 0), ("sayfa", "ana"),
             ("yukle_no", 0), ("kamera_acik", False), ("atik_vek", None), ("atik_zaman", 0.0), ("kutu_ac", False),
             ("kutu_sonuc", {}), ("anon_hash", set()), ("hosgeldin", False)):
    st.session_state.setdefault(k, v)
if "dil" not in st.session_state:
    st.session_state.dil = "en" if st.query_params.get("lang") == "en" else "tr"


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

# ---------------- stil: açık ve koyu tema (cihaz ayarına göre) ----------------
st.markdown("""
<style id="ayr-stil">
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800&display=swap');
:root{color-scheme:light dark;--deep:#0e5a3a;--g2:#2e8b3e;--g3:#7cc242;--acc:#0e5a3a;--bg:#ffffff;--card:#ffffff;--soft:#f3f7f2;
 --ink:#14201a;--mute:#5b6b62;--line:#e3e8e4;--nav:rgba(255,255,255,.92);--sh:rgba(14,90,58,.12);--trk:#eef2ef;
 --wbg:#fff8e1;--wln:#f2d27a;--ben:#eef7ee;--dz:#b9d7bd}
@media (prefers-color-scheme:dark){:root:not([data-ayr="light"]){--acc:#8fd16b;--g2:#3fa553;--bg:#0f1512;--card:#151d19;--soft:#1a241f;--ink:#e7efe9;
 --mute:#9db0a5;--line:#2a3631;--nav:rgba(15,21,18,.9);--sh:rgba(0,0,0,.35);--trk:#24302a;--wbg:#2b2615;--wln:#6b5a20;--ben:#1f3326;--dz:#3a5a40}}
:root[data-ayr="dark"]{color-scheme:dark;--acc:#8fd16b;--g2:#3fa553;--bg:#0f1512;--card:#151d19;--soft:#1a241f;--ink:#e7efe9;
 --mute:#9db0a5;--line:#2a3631;--nav:rgba(15,21,18,.9);--sh:rgba(0,0,0,.35);--trk:#24302a;--wbg:#2b2615;--wln:#6b5a20;--ben:#1f3326;--dz:#3a5a40}
:root[data-ayr="light"]{color-scheme:light}
html,body,.stApp,[data-testid="stAppViewContainer"],[data-testid="stMain"]{background:var(--bg)!important;color:var(--ink)}
header[data-testid="stHeader"],[data-testid="stSidebarCollapsedControl"],[data-testid="stToolbar"]{display:none!important}
.block-container{padding:0 clamp(1.2rem,2.5vw,2.5rem) 5rem!important;max-width:1440px!important}
h1,h2,h3,.ttl{font-family:Outfit,system-ui,sans-serif!important;letter-spacing:-.01em}
a,a:hover,.nav a,.hero a,.btn,.mcta{text-decoration:none!important}
.ic{display:inline-block;vertical-align:-.18em;flex:none}
/* menü */
.nav{position:sticky;top:0;z-index:50;display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:14px 330px 14px 4px;background:var(--nav);backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.logo{display:flex;align-items:center;gap:10px;font:800 24px Outfit,system-ui,sans-serif;color:var(--acc)!important}
.logo .mk{width:38px;height:38px;border-radius:12px;display:grid;place-items:center;color:#fff;
  background:linear-gradient(135deg,var(--g2),var(--g3));box-shadow:0 6px 16px rgba(46,139,62,.35)}
.links{display:flex;gap:6px;flex-wrap:nowrap;align-items:center;white-space:nowrap;min-width:0}
.links a{color:var(--ink)!important;font-weight:500;padding:8px 14px;border-radius:999px;font-size:15px}
.links a:hover{background:var(--soft)}
.links a.cta{background:var(--g2);color:#fff!important}
.links .who{color:var(--mute);font-weight:500;display:flex;gap:6px;align-items:center}
@media(max-width:1280px){.links a.cta{display:none}}
@media(max-width:1080px){.links a:not(.cta):nth-of-type(n+5){display:none}}
@media(max-width:820px){.links a{display:none}.nav{padding-right:225px}.logo{font-size:21px}}
.block-container{position:relative}
/* görünmez kutular (betikler, stil, sabit düğme, sağ üst çubuk) sayfanın üstünde boşluk bırakmasın */
[data-testid="stElementContainer"]:has(iframe),[data-testid="stElementContainer"]:has(style#ayr-stil),[data-testid="stElementContainer"]:has(.mcta){position:absolute!important;width:0!important;height:0!important;overflow:visible;margin:0}
[data-testid="stLayoutWrapper"]:has(.st-key-dilbar){position:absolute!important;top:0;left:0;right:0;height:0;margin:0}
.st-key-dilbar{position:absolute!important;top:12px;right:18px;z-index:60;width:auto!important}
.st-key-dilbar .stButton>button{min-height:38px;padding:4px 14px}
@media(max-width:400px){.st-key-ust_giris button [data-testid="stMarkdownContainer"],.st-key-ust_hesap button [data-testid="stMarkdownContainer"]{display:none}
 .st-key-ust_giris button,.st-key-ust_hesap button{padding:4px 11px!important}}
.st-key-tema_dugme button{width:38px;min-width:38px;padding:0!important;border-radius:999px!important;background:var(--card)!important;color:var(--ink)!important;border:1px solid var(--line)!important}
@media(max-width:820px){.st-key-dilbar{right:8px}.st-key-dilbar .stButton>button{padding:4px 10px;font-size:14px}}
.st-key-dilbar [data-testid="stButtonGroup"]{background:var(--card);border-radius:999px;box-shadow:0 4px 14px var(--sh)}
/* telefonda sabit "Atığını tanıt" düğmesi */
.mcta{display:none}
@media(max-width:820px){.mcta{display:flex;position:fixed;left:16px;right:16px;bottom:14px;z-index:999;justify-content:center;align-items:center;gap:10px;
  padding:15px 20px;border-radius:999px;background:var(--g2);color:#fff!important;font:700 17px Outfit,system-ui,sans-serif;
  box-shadow:0 12px 28px rgba(14,90,58,.45)}}
/* giriş */
.hero{position:relative;border-radius:28px;overflow:hidden;margin:18px 0 0;min-height:440px;display:grid;
  grid-template-columns:1.15fr 1fr;align-items:center;
  background:radial-gradient(circle at 85% 20%,rgba(124,194,66,.35),transparent 45%),linear-gradient(120deg,#0b3d28,#0e5a3a 55%,#2e8b3e)}
.hero .vis{position:relative;height:470px}
.fc{position:absolute;width:190px;background:#fff;border-radius:20px;padding:8px 8px 12px;box-shadow:0 20px 40px rgba(0,0,0,.3);
  animation:float 6s ease-in-out infinite}
.fc img{width:100%;border-radius:14px;display:block}
.fc .tg{display:flex;align-items:center;justify-content:space-between;gap:6px;margin:10px 4px 0;font-weight:700;font-size:14px;color:#14201a}
.fc .tg i{font-style:normal;font-size:12px;padding:3px 8px;border-radius:999px}
.fc:nth-child(1){left:2%;top:30px;transform:rotate(-6deg)}
.fc:nth-child(2){left:48%;top:0;transform:rotate(3deg);animation-delay:-2s;z-index:2}
.fc:nth-child(3){left:24%;top:240px;transform:rotate(-2deg);animation-delay:-4s;z-index:3}
@keyframes float{0%,100%{translate:0 0}50%{translate:0 -12px}}
.hero .in{padding:52px clamp(24px,5vw,64px);max-width:640px;color:#fff;animation:up .8s ease both}
.hero .kick{display:inline-block;font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;
  background:rgba(124,194,66,.22);border:1px solid rgba(124,194,66,.5);padding:6px 12px;border-radius:999px;margin-bottom:18px}
.hero h1{font-size:clamp(34px,5vw,58px)!important;line-height:1.03!important;color:#fff!important;margin:0 0 16px!important;padding:0!important;font-weight:800!important}
.hero h1 .hl{color:var(--g3)}
.hero p{font-size:18px;opacity:.92;margin:0 0 24px;line-height:1.5}
.btns{display:flex;gap:10px;flex-wrap:wrap}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;padding:14px 24px;border-radius:999px;font-weight:600;font-size:16px;
  transition:transform .15s}
.btn:hover{transform:translateY(-2px)}
.btn.p{background:var(--g3);color:#0b2a1a!important;box-shadow:0 10px 24px rgba(124,194,66,.4)}
.btn.s{color:#fff!important;border:1px solid rgba(255,255,255,.5)}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:24px}
.chips span{width:36px;height:36px;border-radius:11px;display:grid;place-items:center}
@media(max-width:820px){.hero{grid-template-columns:1fr;min-height:0}.hero .vis{display:none}.hero .in{padding:28px 22px}
  .hero h1{font-size:31px!important}.hero p{font-size:16px;margin-bottom:18px}.btns{flex-direction:column}.btn{width:100%}
  .hero .kick{font-size:11px;margin-bottom:12px}.chips{margin-top:16px}}
/* rakam şeridi */
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:-30px 28px 0;position:relative;z-index:2}
.stat{background:var(--card);border-radius:18px;padding:16px 18px;box-shadow:0 12px 30px var(--sh);border:1px solid var(--line)}
.stat b{display:block;font:700 27px Outfit,system-ui,sans-serif;color:var(--acc)}
.stat span{color:var(--mute);font-size:14px}
@media(max-width:820px){.stats{grid-template-columns:repeat(2,1fr);margin:12px 0 0;gap:10px}.stat{padding:12px 14px}.stat b{font-size:22px}}
/* bölümler */
.sec{padding:60px 0 8px}
.bekle{min-height:360px;border:2px dashed var(--line);border-radius:22px;display:flex;flex-direction:column;align-items:center;justify-content:center;
 gap:10px;text-align:center;padding:30px;color:var(--mute);margin-top:52px}
.bekle b{color:var(--ink);font:700 20px Outfit,system-ui,sans-serif}.bekle span{max-width:340px;font-size:15px}.bekle .ic{color:var(--g2)}
.bekle .bk{display:flex;gap:6px;margin-top:6px}.bekle .bk i{width:26px;height:8px;border-radius:4px}
@media(max-width:820px){.bekle{display:none}}
.st-key-onizleme_m{display:none}
[data-testid="stLayoutWrapper"]:has(> .st-key-onizleme_m){display:none}
@media(max-width:640px){.st-key-dene [data-testid="stHorizontalBlock"]{gap:.9rem!important}}
@media(max-width:640px){.st-key-onizleme,[data-testid="stLayoutWrapper"]:has(> .st-key-onizleme){display:none!important}[data-testid="stLayoutWrapper"]:has(> .st-key-onizleme_m){display:flex}.st-key-onizleme_m{display:flex}}
.sec.band{background:var(--soft);box-shadow:0 0 0 100vmax var(--soft);clip-path:inset(0 -100vmax);padding:56px 0 52px;margin:48px 0 0}
.orman-g{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr);gap:18px;align-items:start}
.orman-g .about{grid-template-columns:1fr!important;margin:0!important}
@media(max-width:1100px){.orman-g{grid-template-columns:1fr}.orman-g .about{grid-template-columns:1fr 1fr!important}}
@media(max-width:820px){.orman-g .about{grid-template-columns:1fr!important}.sec.band{padding:36px 0 30px;margin-top:30px}}
.eyebrow{color:var(--g2);font-weight:700;font-size:14px;letter-spacing:.06em;text-transform:uppercase}
.ttl{font-size:clamp(26px,3.4vw,40px);font-weight:700;margin:6px 0 10px;color:var(--ink)}
.ttl b{color:var(--g2)}
.lead{color:var(--mute);font-size:17px;max-width:720px;margin:0 0 24px}
@media(max-width:820px){.sec{padding:40px 0 6px}.lead{font-size:15.5px}}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
.step{background:var(--soft);border-radius:22px;padding:24px;border:1px solid var(--line);transition:transform .2s,box-shadow .2s}
.step:hover{transform:translateY(-4px);box-shadow:0 14px 30px var(--sh)}
.step .n{width:46px;height:46px;border-radius:14px;background:var(--card);color:var(--g2);display:grid;place-items:center;margin-bottom:14px;
  box-shadow:0 4px 12px rgba(0,0,0,.06)}
.step h4{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 6px;color:var(--ink)}
.step p{color:var(--mute);margin:0;font-size:15px}
@media(max-width:820px){.steps{grid-template-columns:1fr}}
/* deneme alanı */
.st-key-dene{background:linear-gradient(180deg,var(--soft),var(--bg));border:1px solid var(--line);border-radius:28px;padding:24px 24px 16px}
@media(max-width:820px){.st-key-dene{padding:16px 14px 12px;border-radius:22px}}
.stTabs [data-baseweb="tab"] p{font-size:16px;font-weight:600}
.stTabs [aria-selected="true"] p{color:var(--g2)!important}
.stTabs [data-baseweb="tab-highlight"]{background:var(--g2)!important;height:3px}
@media(max-width:820px){.st-key-dene [role="tab"]:nth-of-type(3){display:none}}
.st-key-dene [data-testid="stImage"] img{max-height:560px;object-fit:contain;border-radius:20px}
[data-testid="stCameraInput"] div:has(> video),[data-testid="stCameraInput"] div:has(> img){position:relative}
[data-testid="stCameraInput"] video{transform:none!important}
[data-testid="stCameraInput"] div:has(> video)::after,[data-testid="stCameraInput"] div:has(> img)::after{content:"";position:absolute;
left:50%;top:50%;width:var(--ayrk,0px);height:var(--ayrk,0px);transform:translate(-50%,-50%);border:3px solid #7bd389;border-radius:6px;
box-shadow:0 0 0 9999px rgba(0,0,0,.38);pointer-events:none;z-index:2}
[data-testid="stFileUploaderDropzone"]{background:var(--card);border:2px dashed var(--dz);border-radius:20px;padding:24px}
.stButton>button{border-radius:999px;border:1px solid var(--line);font-weight:600}
.stButton>button:hover{border-color:var(--g2);color:var(--g2)}
.st-key-galeri [data-testid="stHorizontalBlock"]{flex-wrap:wrap!important;gap:.6rem!important}
.st-key-galeri [data-testid="stColumn"]{min-width:calc(16.6% - .6rem)!important;flex:1 1 calc(16.6% - .6rem)!important}
@media(max-width:820px){.st-key-galeri [data-testid="stColumn"]{min-width:calc(33% - .6rem)!important;flex:1 1 calc(33% - .6rem)!important}}
.st-key-galeri .stButton>button{font-size:13px;padding:4px 8px;min-height:34px}
.st-key-galeri img{border-radius:16px;transition:transform .2s}
/* sonuç */
.res{border-radius:26px;padding:24px;color:#fff;position:relative;overflow:hidden;animation:pop .5s cubic-bezier(.2,.9,.3,1.2) both}
.res:after{content:"";position:absolute;right:-60px;top:-60px;width:220px;height:220px;border-radius:50%;background:rgba(255,255,255,.12)}
.res .top{display:flex;align-items:center;gap:16px}
.res .ic2{width:64px;height:64px;border-radius:18px;background:rgba(255,255,255,.2);display:grid;place-items:center;animation:bob 2.4s ease-in-out infinite}
.res .t{font-size:14px;opacity:.85}
.res .c{font:800 40px/1.05 Outfit,system-ui,sans-serif}
.res .k{display:inline-flex;gap:8px;align-items:center;margin-top:14px;font-weight:700;font-size:18px;padding:8px 16px;border-radius:999px;background:rgba(255,255,255,.22)}
.res .tip{margin-top:14px;font-size:15px;opacity:.95}
.ring{display:flex;gap:14px;margin-top:14px}
.ring>div{flex:1;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px;display:flex;align-items:center;gap:12px}
.ring .arc{animation:arc 1s ease-out both}
.ring b{font:700 22px Outfit,system-ui,sans-serif;display:block;color:var(--ink)}
.ring span{color:var(--mute);font-size:13px}
@media(max-width:560px){.res .c{font-size:30px}.ring{flex-direction:column}}
.bar{margin:8px 0 12px}
.bar .l{display:flex;justify-content:space-between;font-size:15px;margin-bottom:4px;color:var(--ink)}
.bar .l span{display:flex;gap:6px;align-items:center}
.bar .tr{height:12px;border-radius:999px;background:var(--trk);overflow:hidden}
.bar .fi{height:100%;border-radius:999px;animation:grow 1s ease-out both}
.warn{border-radius:16px;padding:14px 16px;background:var(--wbg);border:1px solid var(--wln);margin-top:12px;font-size:15px;color:var(--ink)}
/* kutular */
.bins{display:grid;grid-template-columns:repeat(5,1fr);gap:14px}
.bin{border-radius:22px;padding:22px 18px;min-height:230px;position:relative;overflow:hidden;transition:transform .25s,box-shadow .25s}
.bin:hover{transform:translateY(-6px) rotate(-.5deg);box-shadow:0 18px 34px rgba(0,0,0,.16)}
.bin h4{font:700 21px Outfit,system-ui,sans-serif;margin:10px 0 2px}
.bin .bn{font-size:13px;font-weight:600;opacity:.85;margin-bottom:10px}
.bin p{font-size:14px;margin:0 0 8px;line-height:1.45}
.bin .tp{font-size:13px;opacity:.88;display:flex;gap:6px}
@media(max-width:980px){.bins{grid-template-columns:repeat(2,1fr)}}
@media(max-width:560px){.bins{grid-template-columns:1fr}.bin{min-height:0}}
/* kartlar */
.about{display:grid;grid-template-columns:1.2fr 1fr;gap:22px}
.card{background:var(--soft);border:1px solid var(--line);border-radius:22px;padding:24px;color:var(--ink)}
.card h4{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 10px;display:flex;gap:8px;align-items:center;color:var(--ink)}
.card li{margin:6px 0}
.kv{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid var(--line);font-size:15px}
.kv:last-child{border:0}
.kv b{color:var(--acc);text-align:right}
@media(max-width:820px){.about{grid-template-columns:1fr}}
.sess{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:10px;color:var(--ink)}
.pill{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:6px 12px;font-size:14px;background:var(--card);border:1px solid var(--line)}
.prts{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:16px 18px;margin-top:14px;color:var(--ink)}
.prts h5{font:600 16px Outfit,system-ui,sans-serif;margin:0 0 4px;display:flex;gap:8px;align-items:center}
.prts .sub{color:var(--mute);font-size:13.5px;margin-bottom:8px}
.prt{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:8px 0;border-top:1px solid var(--line)}
.prt .pa{font-weight:600;min-width:150px}
.pl{display:flex;gap:8px;flex-wrap:wrap}
.pc{display:inline-flex;align-items:center;gap:6px;border:1.5px solid;border-radius:999px;padding:4px 10px;font-size:14px}
.pc i{width:10px;height:10px;border-radius:50%;display:inline-block}
.rz{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-top:10px}
.rz div{border:1px solid var(--line);border-radius:16px;padding:12px;background:var(--card);font-size:13px;color:var(--mute)}
.rz div b{display:block;color:var(--ink);font-size:14.5px;margin:2px 0}
.rz div span{font-size:26px}
.rz .yok{opacity:.45;filter:grayscale(1)}
.lv{display:flex;justify-content:space-between;align-items:baseline;margin:14px 0 6px;font-weight:600;color:var(--ink)}
.pb{height:14px;border-radius:999px;background:var(--trk);overflow:hidden}
.pb i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,var(--g2),var(--g3));animation:grow 1.2s ease-out both}
.mini{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px}
.mini div{background:var(--soft);border:1px solid var(--line);border-radius:16px;padding:12px 14px}
.mini b{display:block;font:700 24px Outfit,system-ui,sans-serif;color:var(--acc)}
.mini span{color:var(--mute);font-size:13px}
.lb{width:100%;border-collapse:collapse;font-size:15px;color:var(--ink)}
.lb td,.lb th{padding:9px 10px;border-bottom:1px solid var(--line);text-align:left}
.lb th{color:var(--mute);font-weight:600;font-size:13px}
.lb td.n{text-align:right;font-variant-numeric:tabular-nums}
.lb tr.ben td{background:var(--ben);font-weight:600}
.st-key-agacim,.st-key-hesap{background:var(--card);border:1px solid var(--line);border-radius:28px;padding:22px 24px}
.foot{margin-top:56px;border-radius:26px;padding:28px;background:var(--deep);color:#d9efe0;display:flex;justify-content:space-between;gap:16px;flex-wrap:wrap}
.foot b{color:#fff;font:700 20px Outfit,system-ui,sans-serif}
/* model başarımı */
.perf{display:grid;grid-template-columns:1.1fr 1fr;gap:18px}
.perf .card{background:var(--card)}
.kpi{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:16px 0}
.kpi div{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px 16px;box-shadow:0 8px 22px var(--sh);animation:up .6s ease both}
.kpi b{display:block;font:700 26px Outfit,system-ui,sans-serif;color:var(--acc)}
.kpi span{color:var(--mute);font-size:13.5px}
@media(max-width:820px){.kpi{grid-template-columns:repeat(2,1fr)}.perf{grid-template-columns:1fr}}
details.tb summary{cursor:pointer;color:var(--g2);font-weight:600;font-size:14px;margin-top:8px}
.not{color:var(--mute);font-size:13px;margin-top:8px}
/* hesabım */
.wel{position:relative;border-radius:28px;overflow:hidden;margin:18px 0 0;padding:32px clamp(22px,4vw,48px);color:#fff;
  background:radial-gradient(circle at 90% 10%,rgba(124,194,66,.45),transparent 45%),linear-gradient(120deg,#0b3d28,#0e5a3a 55%,#2e8b3e);animation:up .7s ease both}
.wel h1{font-size:clamp(28px,4.4vw,46px)!important;color:#fff!important;margin:0 0 8px!important;padding:0!important;font-weight:800!important}
.wel p{margin:0;font-size:17px;opacity:.93;max-width:720px}
.wel .el{display:inline-block;animation:wave 1.6s ease-in-out 2;transform-origin:70% 70%}
@keyframes wave{0%,100%{transform:rotate(0)}25%{transform:rotate(18deg)}50%{transform:rotate(-8deg)}75%{transform:rotate(14deg)}}
.wel .cf{position:absolute;width:8px;height:14px;border-radius:2px;top:-20px;animation:cf 3.2s ease-in 1 both}
@keyframes cf{to{transform:translateY(260px) rotate(540deg);opacity:0}}
.wel .chip{display:inline-flex;gap:6px;align-items:center;margin:14px 8px 0 0;padding:6px 12px;border-radius:999px;background:rgba(255,255,255,.16);font-size:14px;font-weight:600}
.hb{background:var(--card);border:1px solid var(--line);border-radius:24px;padding:20px 22px;margin-top:16px;color:var(--ink)}
.hb h4{font:600 19px Outfit,system-ui,sans-serif;margin:0 0 4px;display:flex;gap:8px;align-items:center}
.hb .sub{color:var(--mute);font-size:14px;margin-bottom:10px}
.ak{display:flex;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px solid var(--line);font-size:15px}
.ak:last-child{border:0}
.ak span{color:var(--mute);font-size:13.5px}
.st-key-ustbar{background:var(--soft);border:1px solid var(--line);border-radius:18px;padding:6px 12px;margin-top:10px}
.st-key-ustbar p{margin:0}
@keyframes up{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
@keyframes pop{from{opacity:0;transform:scale(.92)}to{opacity:1;transform:none}}
@keyframes grow{from{width:0}}
@keyframes arc{from{stroke-dasharray:0 100}}
@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>
""", unsafe_allow_html=True)

# Tarayıcı tarafı: (1) arka kamera ve yüksek çözünürlük, (2) kamera çerçevesi, (3) Streamlit'in hazır İngilizce metinleri
YERLI = {"tr": {"Upload": "Yükle", "Browse files": "Dosya seç", "Drag and drop file here": "Dosyayı buraya sürükle",
                "Limit 50MB per file": "Dosya başına en fazla 50 MB", "50MB per file": "Dosya başına en fazla 50 MB",
                "Take Photo": "Fotoğrafı çek", "Clear photo": "Yeniden çek",
                "This app would like to use your camera.": "Uygulama kamerana erişmek istiyor.",
                "Learn how to allow access.": "Erişime nasıl izin verilir?", "Switch camera": "Kamerayı değiştir",
                "No results": "Sonuç yok", "Press Enter to apply": "Uygulamak için Enter'a bas",
                "Press Enter to submit form": "Formu göndermek için Enter'a bas"}, "en": {}}
components.html(f"""<script>
const W = window.parent, D = W.document;
const md = W.navigator.mediaDevices;
if (md && md.getUserMedia && !md.__ayristir) {{
  const asil = md.getUserMedia.bind(md);
  md.getUserMedia = (c) => {{
    if (c && c.video) {{
      const v = (typeof c.video === "object") ? Object.assign({{}}, c.video) : {{}};
      if (!v.deviceId) v.facingMode = {{ ideal: "environment" }};
      v.width = {{ ideal: 1280 }};
      c = Object.assign({{}}, c, {{ video: v }});
    }}
    return asil(c);
  }};
  md.__ayristir = true;
}}
W.__ayrSozluk = {json.dumps(YERLI[st.session_state.dil], ensure_ascii=False)};
function cevir(kok) {{
  const S = W.__ayrSozluk; if (!S || !Object.keys(S).length) return;
  const it = D.createTreeWalker(kok, NodeFilter.SHOW_TEXT);
  let n; while ((n = it.nextNode())) {{ const k = n.nodeValue.trim(); if (S[k]) n.nodeValue = n.nodeValue.replace(k, S[k]); }}
}}
if (!W.__ayrGozcu) {{
  W.__ayrGozcu = new MutationObserver(() => cevir(D.body));
  W.__ayrGozcu.observe(D.body, {{ childList: true, subtree: true, characterData: true }});
}}
cevir(D.body);
setInterval(() => D.querySelectorAll('[data-testid="stCameraInput"] video, [data-testid="stCameraInput"] img')
  .forEach(v => {{ const r = v.getBoundingClientRect();
    if (r.width && r.height) v.parentElement.style.setProperty('--ayrk', ({CROP} * Math.min(r.width, r.height)) + 'px'); }}), 400);
</script>""", height=0)


def img_full(target, img, caption=None):
    try:
        target.image(img, caption=caption, width="stretch")
    except Exception:  # eski Streamlit sürümleri
        target.image(img, caption=caption, use_container_width=True)


@st.cache_resource(show_spinner="Yapay zekâ modeli hazırlanıyor… / Preparing the AI model…")
def load_model():
    """Modeli bir kez yükler ve ısındırır (bkz. clip_model.py)."""
    return clip_model.Siniflandirici(C.MODEL_DIR / KAFA)


def frame_box(img, f=CROP):
    w, h = img.size
    s = min(w, h) * f
    l, tp = (w - s) / 2, (h - s) / 2
    return (l, tp, l + s, tp + s)


def predict(model, img):
    crop = img.crop(frame_box(img))
    crop.thumbnail((960, 960))
    t0 = time.perf_counter()
    v = model.vektor(crop)
    prob = model.olasilik(crop, v)
    return prob, time.perf_counter() - t0, v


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
    L = int((box[2] - box[0]) * 0.12)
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
    """QR kodda gösterilecek adres. (adres, yerel_mi)"""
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
            f'stroke="var(--trk)" stroke-width="3.6"/><circle class="arc" cx="18" cy="18" r="15.9" fill="none" stroke="{color}" '
            f'stroke-width="3.6" stroke-linecap="round" stroke-dasharray="{v:.1f} 100" transform="rotate(-90 18 18)"/></svg>'
            f'<div><b>{label}</b><span>{sub}</span></div></div>')


def bars(prob):
    out = ""
    for i in np.argsort(-prob):
        c = C.CLASSES[i]
        out += (f'<div class="bar"><div class="l"><span>{ikon(SINIF_IKON[c], 17)} {sinif_adi(c)}</span>'
                f'<b>{yuzde(100 * prob[i])}</b></div><div class="tr"><div class="fi" '
                f'style="width:{max(1.0, 100 * prob[i]):.1f}%;background:{C.BIN_COLORS[c][1]}"></div></div></div>')
    return out


def parca_html():
    out = ""
    for ad, parcalar in PARCALAR:
        satir = "".join(
            f'<span class="pc" style="border-color:{C.BIN_COLORS[c][1]}"><i style="background:{C.BIN_COLORS[c][1]}"></i>'
            f'{t(p)} → <b>{kutu_adi(c)}</b></span>' for p, c in parcalar)
        out += f'<div class="prt"><div class="pa">{t(ad)}</div><div class="pl">{satir}</div></div>'
    return out


def cubuk(satirlar, renk_fn, en_genis=100.0, birim="%"):
    """Yatay çubuk grafik (tek seri, değer etiketi çubuğun ucunda, ızgara yok). satirlar: [(etiket, değer, ek)]."""
    W, sat_h, sol = 520, 60, 0
    H = sat_h * len(satirlar) + 6
    p = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto" role="img" aria-label="{html.escape(t("Çubuk grafik"))}">']
    for i, (etk, deger, ek) in enumerate(satirlar):
        y = i * sat_h + 4
        w = max(3, (W - 150) * deger / en_genis)
        renk, kenar = renk_fn(i)
        p.append(f'<g><title>{html.escape(etk)}: {yuzde(deger) if birim == "%" else deger}</title>'
                 f'<text x="0" y="{y + 17}" font-size="19" fill="var(--ink)" font-weight="600">{html.escape(etk)}</text>'
                 f'<rect x="{sol}" y="{y + 26}" width="{w:.1f}" height="22" rx="5" fill="{renk}" stroke="{kenar}" stroke-width="1">'
                 f'<animate attributeName="width" from="0" to="{w:.1f}" dur=".9s"/></rect>'
                 f'<text x="{sol + w + 8:.1f}" y="{y + 44}" font-size="19" fill="var(--ink)" font-weight="700">{yuzde(deger) if birim == "%" else deger}'
                 f'<tspan font-weight="400" fill="var(--mute)" font-size="16">{(" · " + ek) if ek else ""}</tspan></text></g>')
    p.append("</svg>")
    return "".join(p)


@st.cache_resource
def get_depo():
    return oyun.depo_ac(st.secrets, ROOT / "oyun_yerel.db")


model = load_model()
KUTU_ANAHTAR = kutu_qr.anahtar(st.secrets)  # QR etiket imzası; Streamlit Secrets: KUTU_SIRRI
depo = get_depo()


_IZ_R = None


def parmak_izi(v):
    """128 bitlik görüntü parmak izi (rastgele düzlemlerle SimHash; bkz. clip_model.benzerlik_ozeti, aynı tohum).
    app.py'de tanımlı: sunucu, güncellemede önbellekteki eski clip_model modülünü kullanmaya devam edebiliyor."""
    global _IZ_R
    if _IZ_R is None or _IZ_R.shape[0] != len(v):
        _IZ_R = np.random.default_rng(20261224).standard_normal((len(v), 128)).astype(np.float32)
    return np.packbits(np.asarray(v, np.float32) @ _IZ_R > 0).tobytes().hex()


def foto_hash(im):
    return hashlib.sha1(np.asarray(im.convert("L").resize((48, 48))).tobytes()).hexdigest()


def foto_bayt(im):
    k = im.copy()
    k.thumbnail((900, 900))
    b = io.BytesIO()
    k.save(b, "JPEG", quality=88)  # yeniden kaydetme EXIF/konum bilgisini atar
    return b.getvalue()


def kutu_dogrula(kimg, hedef):
    """Önce QR etiketi aranır (tür kesin bilinir); yoksa CLIP ile kutu fotoğrafı denetlenir. Döner: (kabul, mesaj, ayrıntı)."""
    metinler = kutu_qr.qr_oku(kimg)
    if metinler:
        bilgi = kutu_qr.kod_coz(KUTU_ANAHTAR, kutu_qr.adresten_kod(metinler[0]))
        if bilgi is None:
            return False, ("Bu QR geçerli bir Ayrıştır kutu etiketi değil." if KUTU_ANAHTAR else
                           "QR etiket doğrulaması bu sunucuda henüz açılmadı (KUTU_SIRRI ayarlanmamış)."), {}
        ekran = model.qr_ekranda_mi(kimg)
        ayr = {"qr_ekran": round(ekran, 3)}
        if ekran >= 0.7:
            return False, "Etiket bir ekranda gibi görünüyor. Kutunun üzerindeki etiketi canlı çek.", ayr
        ayr.update(qr_id=bilgi["id"], qr_tur=bilgi["tur"])
        if bilgi["tur"] != hedef:
            return False, f"_tur_:{bilgi['tur']}", ayr
        return True, "", ayr
    return model.kutu_kontrol(kimg.crop(frame_box(kimg)), hedef, st.session_state.atik_vek)


# ---------------- oturum: "bu cihazda beni hatırla" (imzalı çerez; PIN saklanmaz) ----------------
@st.cache_resource
def _oturum_sirri():
    v = None
    try:
        v = st.secrets.get("OTURUM_SIRRI") or st.secrets.get("SUPABASE_SERVICE_KEY")
    except Exception:
        pass
    v = v or os.environ.get("SUPABASE_SERVICE_KEY") or os.urandom(32).hex()
    return hashlib.sha256(("ayristir-oturum:" + v).encode()).digest()


def oturum_jetonu(nick, gun=30):
    son = int(time.time() + gun * 86400)
    imza = hmac.new(_oturum_sirri(), f"{nick}.{son}".encode(), hashlib.sha256).hexdigest()[:32]
    return urllib.parse.quote(f"{nick}.{son}.{imza}")


def jeton_nick(jeton):
    try:
        nick, son, imza = urllib.parse.unquote(jeton).rsplit(".", 2)
        dogru = hmac.new(_oturum_sirri(), f"{nick}.{son}".encode(), hashlib.sha256).hexdigest()[:32]
        return nick if int(son) > time.time() and hmac.compare_digest(dogru, imza) else None
    except Exception:
        return None


SAYFA_P = "s"  # adresteki sayfa parametresi: yenileyince aynı sayfa açılsın


def sayfa_ayarla(sayfa):
    st.session_state.sayfa = sayfa
    if sayfa == "hesabim":
        st.query_params[SAYFA_P] = "hesabim"
    elif SAYFA_P in st.query_params:
        del st.query_params[SAYFA_P]


# Oturumu hatırlama: imzalı anahtar tarayıcının yerel belleğinde durur (Streamlit Cloud çerezleri uygulamaya iletmiyor).
# Sayfa yenilenince betik anahtarı bir kez adrese ekler (?oturum=...), sunucu doğrular ve adresten hemen siler.
_tok = st.query_params.get("oturum")
if _tok:
    del st.query_params["oturum"]
    if st.session_state.user is None:
        try:
            _n = jeton_nick(_tok)
            _u = depo.kullanici(_n) if _n else None
        except Exception:
            _u = None
        if _u:
            st.session_state.user = _u
        else:
            st.session_state.jeton_sil = True
if "sayfa_ilk" not in st.session_state:  # yeni oturum: sayfa adresten
    st.session_state.sayfa_ilk = True
    if st.query_params.get(SAYFA_P) == "hesabim":
        st.session_state.sayfa = "hesabim"
# Sayfanın kendisinde (bileşen kutusunun dışında) çalışan kod: kutunun içi sandbox'lı olduğu için sayfayı yenileyemiyor
# ve zamanlayıcıları kutu yeniden çizilince ölüyor. Kod bir kez sayfaya eklenir; her çalıştırmada durum güncellenir.
_SAYFA_KODU = r"""
(function () {
  const W = window, LS = W.localStorage, SS = W.sessionStorage;
  const M = () => W.document.querySelector('[data-testid="stMain"]');
  W.__ayrKontrol = function () {
    const d = W.__ayrDurum || {};
    try {
      const TK = "stActiveTheme-" + W.location.pathname + "-v2";   // Streamlit'in kendi tema seçimi
      if (d.tema) {                                 // kullanıcı tema seçti: Streamlit temayı sayfa açılırken okur
        LS.setItem(TK, JSON.stringify(d.tema === "dark" ? "Dark" : "Light"));
        const u = new URL(W.location.href);
        if (d.temaJeton) u.searchParams.set("oturum", d.temaJeton);   // hatırlanmayan oturum da korunur (5 dk geçerli)
        if (d.sayfa === "hesabim") u.searchParams.set("s", "hesabim");
        d.tema = null; W.__ayrYonlendi = true;
        W.location.replace(u.toString());
        return;
      }
      let sec = "System"; try { sec = JSON.parse(LS.getItem(TK) || '"System"'); } catch (e) {}
      if (sec === "Dark" || sec === "Light") W.document.documentElement.dataset.ayr = sec.toLowerCase();
      else delete W.document.documentElement.dataset.ayr;
      if (d.yaz) LS.setItem("ayr_oturum", d.yaz);
      if (d.sil) LS.removeItem("ayr_oturum");
      d.yaz = null; d.sil = false;
      const tok = LS.getItem("ayr_oturum"), u = new URL(W.location.href);
      if (!d.girisli && tok && !u.searchParams.has("oturum") && !SS.getItem("ayr_denendi")) {
        SS.setItem("ayr_denendi", "1");             // her sekmede bir kez dene (geçersizse döngü olmasın)
        u.searchParams.set("oturum", tok);
        if (SS.getItem("ayr_sayfa") === "hesabim") u.searchParams.set("s", "hesabim");
        W.__ayrYonlendi = true;
        W.location.replace(u.toString());
        return;
      }
      if (d.girisli) SS.removeItem("ayr_denendi");
      SS.setItem("ayr_sayfa", d.sayfa || "ana");
      if (!W.__ayrKaydirBasladi) {                 // kaydırma konumunu bir kez geri getir
        W.__ayrKaydirBasladi = true;
        const hedef = parseInt(SS.getItem("ayr_kaydir_" + (d.sayfa || "ana")) || "0"), bas = Date.now();
        const dene = () => { const m = M(); if (!m) return setTimeout(dene, 200);
          if (hedef > 0 && m.scrollHeight < hedef + m.clientHeight && Date.now() - bas < 8000) return setTimeout(dene, 250);
          if (hedef > 0) m.scrollTo({ top: hedef });
          W.__ayrKaydirHazir = true; };
        dene();
      }
    } catch (e) {}
  };
  setInterval(() => { const m = M();
    if (m && W.__ayrKaydirHazir && !W.__ayrYonlendi) SS.setItem("ayr_kaydir_" + (SS.getItem("ayr_sayfa") || "ana"), String(Math.round(m.scrollTop))); }, 600);
})();
"""
_tema_iste = st.session_state.pop("tema_iste", None)
_tema_jeton = oturum_jetonu(st.session_state.user["nick"], gun=5 / 1440) if _tema_iste and st.session_state.user else None
components.html(f"""<script>
const W = window.parent;
W.__ayrDurum = {{ girisli: {json.dumps(bool(st.session_state.user))}, sayfa: {json.dumps(st.session_state.sayfa)},
  yaz: {json.dumps(st.session_state.pop("jeton_yaz", None))}, sil: {json.dumps(bool(st.session_state.pop("jeton_sil", False)))},
  tema: {json.dumps(_tema_iste)}, temaJeton: {json.dumps(_tema_jeton)} }};
if (!W.__ayrKontrol) {{ const sc = W.document.createElement("script"); sc.textContent = {json.dumps(_SAYFA_KODU)}; W.document.head.appendChild(sc); }}
W.__ayrKontrol && W.__ayrKontrol();
</script>""", height=0)


def giris_basarili(u, hatirla):
    st.session_state.user = u
    st.session_state.giris_hata = 0
    st.session_state.hosgeldin = True
    if hatirla:
        st.session_state.jeton_yaz = oturum_jetonu(u["nick"])
    sayfa_ayarla("hesabim")
    st.rerun()


def cikis():
    st.session_state.user = None
    st.session_state.jeton_sil = True
    sayfa_ayarla("ana")
    st.rerun()


def giris_paneli(on):
    """Giriş / hesap açma formları. on: form anahtarı öneki (üstteki pencere ve Ağacım bölümü ayrı)."""
    t_giris, t_hesap = st.tabs([t("Giriş yap"), t("Hesap aç")])
    with t_giris:
        if st.session_state.giris_hata >= 5:
            st.error(t("Çok fazla hatalı deneme. Sayfayı yenileyip biraz sonra tekrar dene."))
        else:
            with st.form(f"giris_{on}"):
                n = st.text_input(t("Takma ad"))
                pn = st.text_input(t("PIN"), type="password", max_chars=4)
                hatirla = st.checkbox(t("Bu cihazda beni hatırla (30 gün)"), value=True,
                                      help=t("Ortak kullanılan bir bilgisayardaysan işaretleme."))
                if st.form_submit_button(t("Giriş yap"), use_container_width=True, type="primary"):
                    try:
                        u = oyun.giris(depo, n.strip(), pn.strip())
                    except Exception:
                        u = None
                    if u:
                        giris_basarili(u, hatirla)
                    st.session_state.giris_hata += 1
                    time.sleep(1)
                    st.error(t("Takma ad ya da PIN hatalı."))
    with t_hesap:
        with st.form(f"hesap_{on}"):
            n = st.text_input(t("Takma ad"), help=t("3–20 karakter; harf, rakam ve _ . Gerçek adını kullanma."))
            pn = st.text_input(t("4 haneli PIN"), type="password", max_chars=4)
            fk = st.selectbox(t("Fakülten (isteğe bağlı)"), ["—"] + oyun.FAKULTELER, format_func=lambda f: f if f == "—" else t(f))
            ok = st.checkbox(t("Takma adımın kampüs ormanı sıralamasında görünmesini kabul ediyorum."))
            if st.form_submit_button(t("Hesap aç"), use_container_width=True, type="primary"):
                if not ok:
                    st.error(t("Devam etmek için sıralama onayını işaretle."))
                else:
                    try:
                        u, hata = oyun.hesap_ac(depo, n.strip(), pn.strip(), None if fk == "—" else fk)
                    except Exception:
                        u, hata = None, "Hesap şu an açılamadı; biraz sonra tekrar dene."
                    if hata:
                        st.error(t(hata))
                    else:
                        giris_basarili(u, True)
        st.caption(t("PIN'ini unutursan geri alınamaz; yeni bir takma adla hesap açabilirsin."))


@st.dialog(t("Giriş yap / Hesap aç"))
def giris_penceresi():
    giris_paneli("ust")


def selam():
    saat = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=3))).hour
    return t("Günaydın") if 5 <= saat < 12 else t("İyi günler") if saat < 18 else t("İyi akşamlar") if saat < 23 else t("İyi geceler")


def fak_adi(f):
    return t(f) if f else t("Fakülte seçilmedi")


def seviye_adi(sv):
    return t(sv["ad"])


# ---------------- dil seçimi (sağ üstte sabit) ----------------
def _tema_degisti(secim):
    st.session_state.tema_iste = secim


def _tema_simdi():
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


def _dil_degisti():
    secim = st.session_state.get("dil_sec")
    if secim:
        st.session_state.dil = {v: k for k, v in DILLER.items()}[secim]
        st.query_params["lang"] = st.session_state.dil


with st.container(key="dilbar", horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small"):
    if not st.session_state.user:
        if st.button(t("Giriş yap"), key="ust_giris", icon=":material/login:", type="primary"):
            giris_penceresi()
    elif st.session_state.sayfa != "hesabim" and st.query_params.get("yonetici") != "1":
        if st.button(t("Hesabım"), key="ust_hesap", icon=":material/park:", type="primary"):
            sayfa_ayarla("hesabim")
            st.rerun()
    _koyu = _tema_simdi() == "dark"
    st.button("", key="tema_dugme", icon=":material/light_mode:" if _koyu else ":material/dark_mode:",
              help=t("Açık temaya geç") if _koyu else t("Koyu temaya geç"),
              on_click=_tema_degisti, args=("light" if _koyu else "dark",))
    st.segmented_control("Dil / Language", list(DILLER.values()), default=DILLER[st.session_state.dil], key="dil_sec",
                         on_change=_dil_degisti, label_visibility="collapsed", width="content")


def nav(sag_html):
    st.markdown(f'<div class="nav"><a class="logo" href="#top"><span class="mk">{ikon("recycle", 21)}</span>{APP_NAME}</a>'
                f'<div class="links">{sag_html}</div></div>', unsafe_allow_html=True)


def alt_bilgi():
    st.markdown(f'<div class="foot"><div><b>♻️ {APP_NAME}</b><br>{t("Yapay zekâ ile atığını tanı, doğru kutuya at.")}</div>'
                f'<div>Zeynep Betül Yılmaz · {t("Bitirme Projesi")}<br>{t("Mersin Üniversitesi Bilgisayar Mühendisliği")} · 2026</div></div>',
                unsafe_allow_html=True)


def gunluk_grafik(gunluk):
    """Son 14 günün atık sayısı (tek seri, çubuk). Bugün koyu yeşil."""
    W, H, ust, alt = 640, 190, 24, 34
    mx = max([n for _, n in gunluk] + [1])
    bw = (W - 20) / len(gunluk)
    p = [f'<svg viewBox="0 0 {W} {H}" style="width:100%;height:auto" role="img" aria-label="{t("Son 14 günde atılan atıklar")}">',
         f'<line x1="10" y1="{H - alt}" x2="{W - 10}" y2="{H - alt}" stroke="var(--line)"/>']
    for i, (g, n) in enumerate(gunluk):
        h = (H - alt - ust) * n / mx
        x = 10 + i * bw + 4
        renk = "#0e5a3a" if i == len(gunluk) - 1 else "#2e8b3e"
        p.append(f'<g><title>{g[8:10]}.{g[5:7]}: {t("{n} atık", n=n)}</title><rect x="{x:.1f}" y="{H - alt - max(h, 2):.1f}" width="{bw - 8:.1f}" '
                 f'height="{max(h, 2):.1f}" rx="4" fill="{renk if n else "var(--trk)"}"><animate attributeName="height" from="0" to="{max(h, 2):.1f}" dur=".8s"/>'
                 f'<animate attributeName="y" from="{H - alt}" to="{H - alt - max(h, 2):.1f}" dur=".8s"/></rect>')
        if n:
            p.append(f'<text x="{x + (bw - 8) / 2:.1f}" y="{H - alt - h - 4:.1f}" text-anchor="middle" font-size="17" font-weight="600" fill="var(--ink)">{n}</text>')
        if (len(gunluk) - 1 - i) % 3 == 0:
            p.append(f'<text x="{x + (bw - 8) / 2:.1f}" y="{H - 6}" text-anchor="middle" font-size="16" fill="var(--mute)">'
                     f'{t("bugün") if i == len(gunluk) - 1 else g[8:10] + "." + g[5:7]}</text>')
        p.append("</g>")
    p.append("</svg>")
    return "".join(p)


# ======================================================================= yönetici sayfası
def yonetici_sayfasi():
    """?yonetici=1 : QR kutu etiketi üretimi. Streamlit Secrets: YONETICI_PIN ve KUTU_SIRRI."""
    nav(f'<span class="who">{ikon("qr-code", 18)} {t("Kutu etiketleri · yönetici")}</span>')
    try:
        dogru_pin = st.secrets.get("YONETICI_PIN")
    except Exception:
        dogru_pin = None
    dogru_pin = dogru_pin or os.environ.get("YONETICI_PIN")
    if not dogru_pin or not KUTU_ANAHTAR:
        st.warning(t("Etiket üretmek için Streamlit Secrets'a **YONETICI_PIN** ve **KUTU_SIRRI** eklenmeli (bkz. README, “QR kutu etiketleri”)."))
        return
    if st.session_state.get("yon_hata", 0) >= 5:
        st.error(t("Çok fazla hatalı deneme."))
        return
    if not st.session_state.get("yonetici"):
        with st.form("yon_giris"):
            pn = st.text_input(t("Yönetici PIN'i"), type="password")
            if st.form_submit_button(t("Giriş"), type="primary"):
                time.sleep(1)
                if hmac.compare_digest(pn.strip(), str(dogru_pin)):
                    st.session_state.yonetici = True
                    st.rerun()
                st.session_state.yon_hata = st.session_state.get("yon_hata", 0) + 1
                st.error(t("PIN hatalı."))
        return
    st.markdown(f"### {t('QR kutu etiketi üret')}")
    st.caption(t("Her satır bir kutu türü ve konum. Etiketler A4'e altışar basılır; kesip kutunun kapağına ya da ön yüzüne yapıştırın. "
                 "Her etiketin kendi kodu vardır; aynı yere birden çok kutu için adet artırın."))
    tablo = st.data_editor(
        [{"tur": c, "konum": "Mühendislik Fakültesi girişi", "adet": 1} for c in C.CLASSES],
        num_rows="dynamic", use_container_width=True, key="etiket_tablo",
        column_config={"tur": st.column_config.SelectboxColumn(t("Kutu türü"), options=C.CLASSES, required=True),
                       "konum": st.column_config.TextColumn(t("Konum"), max_chars=40, required=True),
                       "adet": st.column_config.NumberColumn(t("Adet"), min_value=1, max_value=30, step=1, required=True)})
    if st.button(t("Etiketleri üret"), type="primary"):
        ets = []
        for r in tablo:
            if r.get("tur") in C.CLASSES and (r.get("konum") or "").strip():
                for _ in range(int(r.get("adet") or 1)):
                    ets.append({"kod": kutu_qr.kod_uret(KUTU_ANAHTAR, r["tur"]), "tur": r["tur"], "konum": r["konum"].strip()[:40]})
        if not ets:
            st.error(t("En az bir satıra tür ve konum yazın."))
        else:
            st.session_state.etiket_pdf = kutu_qr.etiket_pdf(
                ets, {c: C.BIN_COLORS[c][1] for c in C.CLASSES}, {c: C.CLASS_LABELS_TR[c] for c in C.CLASSES},
                {c: C.BIN_COLORS[c][0] for c in C.CLASSES})
            st.session_state.etiket_csv = ("kutu_kodu,tur,konum\n" + "".join(f'{e["kod"][:5]},{e["tur"]},"{e["konum"]}"\n' for e in ets)).encode("utf-8")
            st.session_state.etiket_n = len(ets)
    if st.session_state.get("etiket_pdf"):
        st.success(t("{n} etiket hazır.", n=st.session_state.etiket_n))
        d1, d2 = st.columns(2)
        d1.download_button(t("Etiketleri indir (PDF, A4)"), st.session_state.etiket_pdf, "ayristir_kutu_etiketleri.pdf",
                           "application/pdf", use_container_width=True, type="primary", icon=":material/picture_as_pdf:")
        d2.download_button(t("Kutu listesi (CSV)"), st.session_state.etiket_csv, "ayristir_kutular.csv", "text/csv",
                           use_container_width=True, icon=":material/table:")
        st.caption(t("Kutu listesini sakla: hangi kodun hangi kutuda olduğunu gösterir. Bir etiket kaybolursa yenisini üretmen yeterli."))


# ======================================================================= hesabım sayfası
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
    nav(f'<span class="who">{ikon("user", 18)} {t("Hesabım")} · {html.escape(user["nick"])}</span>')
    b1, _, b3 = st.columns([1.3, 1, 1])
    if b1.button(t("Ana sayfa"), use_container_width=True, icon=":material/home:"):
        sayfa_ayarla("ana")
        st.rerun()
    if b3.button(t("Çıkış yap"), use_container_width=True, icon=":material/logout:"):
        cikis()

    ilk = st.session_state.pop("hosgeldin", False)
    if ist["adet"] == 0:
        mesaj = t("İlk atığını doğru kutuya atıp kutunun fotoğrafını çek; tohumun filizlensin 🌱")
    elif ist["bugun"]:
        mesaj = t("Bugün {n} atık attın, harika gidiyorsun!", n=ist["bugun"])
    elif ist["seri"]:
        mesaj = t("{n} günlük serin var; bugün bir atık atarsan seri devam eder 🔥", n=ist["seri"])
    else:
        mesaj = t("Bir süredir yoktun; ağacın seni bekliyor. Bugün bir atıkla yeniden başla!")
    sonraki = (t("{ad} seviyesine {n} puan kaldı", ad=t(sv["sonraki_ad"]), n=sv["sonraki"] - ist["puan"]) if sv["sonraki"]
               else t("En yüksek seviyedesin!"))
    ms = sahneler.mevsim()
    mevsim_adi = {"kis": t("Kış"), "ilkbahar": t("İlkbahar"), "yaz": t("Yaz"), "sonbahar": t("Sonbahar")}[ms]
    konf = "".join(f'<i class="cf" style="left:{(i * 37) % 100}%;background:{["#7cc242", "#F2C200", "#1E5AA8", "#ff8a65", "#fff"][i % 5]};'
                   f'animation-delay:{(i % 9) * 0.15:.2f}s"></i>' for i in range(26)) if ilk else ""
    st.markdown(f'''<div class="wel">{konf}<h1>{t("Hoş geldin") if ilk else selam()}, {html.escape(user["nick"])} <span class="el">👋</span></h1>
<p>{mesaj}</p><span class="chip">{sv["emoji"]} {seviye_adi(sv)}</span><span class="chip">{sonraki}</span>
<span class="chip">{ikon("building-2", 15)} {html.escape(fak_adi(user.get("fakulte")))}</span>
<span class="chip">{sahneler.MEVSIMLER[ms]} {mevsim_adi}</span></div>''', unsafe_allow_html=True)
    st.markdown(f'''<div class="kpi"><div><b>{ist["puan"]}</b><span>{t("puan")}</span></div><div><b>{ist.get("tanit", 0)}</b><span>{t("tanıtılan atık")}</span></div>
<div><b>{ist["adet"]}</b><span>{t("kutuya atılan atık")}</span></div><div><b>{ist["seri"]}</b><span>{t("gün üst üste")}</span></div></div>''', unsafe_allow_html=True)
    st.markdown(f'<a class="mcta" href="#dene">{ikon("camera", 20)} {t("Atığını tanıt")}</a>', unsafe_allow_html=True)
    st.markdown(f'<div class="sec" id="dene" style="padding:26px 0 12px"><div class="eyebrow">{t("Atık tanıt")}</div>'
                f'<div class="ttl">{t("Atığını tanıt, <b>puanını topla</b>")}</div>'
                f'<p class="lead">{t("Tanıttığın her atık {p} puan, doğru kutuya atıp doğruladığın her atık {q} puan.", p=oyun.PUAN_TANIT, q=oyun.PUAN_ATIK)}</p></div>',
                unsafe_allow_html=True)
    deneme_alani(qr_sekmesi=False)

    with st.container(key="hesap"):
        acik = {tm for tm in oyun.TEMALAR if sv["no"] >= oyun.TEMA_KILIDI.get(tm, 0)}
        kayitli = user.get("tema") if user.get("tema") in oyun.TEMALAR else "kampus"
        tema = st.radio(t("Tema"), list(oyun.TEMALAR), index=list(oyun.TEMALAR).index(kayitli), horizontal=True,
                        format_func=lambda tm: t(oyun.TEMALAR[tm]) + ("" if tm in acik else " 🔒"), label_visibility="collapsed")
        if tema not in acik:
            st.info(t("🔒 {tema} teması {sev} seviyesinde açılır. Şimdilik önizleme.", tema=t(oyun.TEMALAR[tema]),
                      sev=t(oyun.SEVIYELER[oyun.TEMA_KILIDI[tema]][1])))
        elif tema != kayitli:
            try:
                depo.tema_kaydet(user["id"], tema)
            except Exception:
                pass
            st.session_state.user = dict(user, tema=tema)
        st.markdown(f'''<div style="max-width:900px;margin:6px auto 0">{oyun.sahne(tema, sv["no"], sv["oran"])}</div>
<div class="lv"><span>{sv["emoji"]} {seviye_adi(sv)}</span><span style="color:var(--mute);font-weight:500">{sonraki}</span></div>
<div class="pb"><i style="width:{max(3, 100 * sv["oran"]):.0f}%"></i></div>''', unsafe_allow_html=True)
        st.caption(t("Sahne mevsime göre değişir: kışın kar, ilkbaharda çiçekler, yazın güneş, sonbaharda dökülen yapraklar."))

    g1, g2 = st.columns([1.4, 1])
    g1.markdown(f'''<div class="hb"><h4>{ikon("chart-column", 19)} {t("Son 14 gün")}</h4><div class="sub">{t("Her gün kaç atığı doğru kutuya attığın")}</div>
{gunluk_grafik(ist["gunluk"]) if ist["gunluk"] else ""}</div>''', unsafe_allow_html=True)
    top = max(1, ist["adet"])
    tur = "".join(f'''<div class="bar"><div class="l"><span>{ikon(SINIF_IKON[c], 16)} {sinif_adi(c)}</span><b>{ist["turler"].get(c, 0)}</b></div>
<div class="tr"><div class="fi" style="width:{max(1.0, 100 * ist["turler"].get(c, 0) / top):.1f}%;background:{C.BIN_COLORS[c][1]}"></div></div></div>'''
                  for c in C.CLASSES)
    g2.markdown(f'<div class="hb"><h4>{ikon("recycle", 19)} {t("Hangi kutuya ne kadar?")}</h4><div class="sub">{t("Toplam {n} atık", n=ist["adet"])}</div>{tur}</div>',
                unsafe_allow_html=True)

    fd = oyun.fakulte_durumu(tp, user.get("fakulte"))
    if fd is None:
        with st.container(border=True):
            st.markdown(f"**{t('Fakülteni seç, fakültenin yarıştaki ilerlemesini gör')}**")
            fk = st.selectbox(t("Fakülte"), oyun.FAKULTELER, format_func=t, label_visibility="collapsed")
            if st.button(t("Kaydet"), key="fak_kaydet"):
                try:
                    depo.fakulte_kaydet(user["id"], fk)
                    st.session_state.user = dict(user, fakulte=fk)
                except Exception:
                    st.error(t("Kaydedilemedi; biraz sonra tekrar dene."))
                st.rerun()
    else:
        pay = yuzde(100 * ist["puan"] / fd["puan"], 0) if fd["puan"] else "—"
        sira = f"{fd['sira']} / {fd['toplam_fak']}" if fd["sira"] else t("henüz sırada değil")
        hedef = (t("Bir üst sırada {f} var; geçmek için {n} puan gerekiyor.", f=t(fd["ust"]), n=fd["fark"]) if fd["ust"] else
                 (t("Fakülten yarışta birinci! 🏆") if fd["sira"] == 1 else t("İlk atığınla fakülten sıralamaya girer.")))
        st.markdown(f'''<div class="hb"><h4>{ikon("building-2", 19)} {html.escape(t(user["fakulte"]))}</h4><div class="sub">{hedef}</div>
<div class="kpi" style="margin:8px 0 12px"><div><b>{sira}</b><span>{t("fakülteler yarışı")}</span></div><div><b>{fd["puan"]}</b><span>{t("fakülte puanı")}</span></div>
<div><b>{fd["adet"]}</b><span>{t("fakültenin atığı")}</span></div><div><b>{pay}</b><span>{t("senin katkın")}</span></div></div>
<div style="max-width:900px">{oyun.topluluk_sahnesi(fd["adet"], t(user["fakulte"]))}</div>
<div class="sub" style="margin-top:8px">{t("Fakültenin attığı her 10 atık bu ormana bir ağaç ekler; {n} kişi katkı veriyor.", n=fd["kisi"])}</div></div>''',
                    unsafe_allow_html=True)

    kz = oyun.rozetler(ist)
    son = "".join(f'<div class="ak"><b>{ikon(SINIF_IKON[a["sinif"]], 16)} {sinif_adi(a["sinif"])}</b><span>'
                  f'{t("tanıtıldı") if oyun.tanitma_mi(a) else t("kutuya atıldı")} · +{a["puan"]} · '
                  f'{oyun._gun(a["zaman"])[8:10]}.{oyun._gun(a["zaman"])[5:7]}</span></div>' for a in ist["son"]) or \
        f'<div class="sub">{t("Henüz atık yok.")}</div>'
    r1, r2 = st.columns([1.4, 1])
    r1.markdown(f'<div class="hb"><h4>{ikon("award", 19)} {t("Rozetler")} · {len(kz)}/{len(oyun.ROZETLER)}</h4><div class="rz">' +
                "".join(f'<div class="{"" if a in kz else "yok"}"><span>{e}</span><b>{t(ad)}</b>{t(ac)}</div>' for a, e, ad, ac in oyun.ROZETLER) +
                "</div></div>", unsafe_allow_html=True)
    r2.markdown(f'<div class="hb"><h4>{ikon("clock", 19)} {t("Son atıkların")}</h4>{son}</div>', unsafe_allow_html=True)
    if not getattr(depo, "kalici", False):
        st.caption(t("Deneme modu: kalıcı veritabanı bağlı olmadığı için puanlar uygulama yeniden başlayınca sıfırlanır."))
    alt_bilgi()


# ---------------- deneme alanı (ana sayfada ve Hesabım'da) ----------------
def deneme_alani(qr_sekmesi=True):
    """Atık fotoğrafı -> sonuç -> tanıtma puanı -> kutuya at (QR/fotoğraf) -> geri bildirim."""
    img, source_name = None, None
    with st.container(key="dene"):
        sekmeler = [f":material/photo_camera: {t('Fotoğraf çek / yükle')}", f":material/image: {t('Örnek atıklar')}"]
        if qr_sekmesi:
            sekmeler.append(f":material/smartphone: {t('Telefondan aç')}")
        ci, co = st.columns([1, 1.05], gap="large")   # geniş ekranda solda giriş, sağda sonuç; telefonda alt alta
        tabs = ci.tabs(sekmeler)
        tab_cek, tab_ornek = tabs[0], tabs[1]
        tab_qr = tabs[2] if qr_sekmesi else st.empty()
        with tab_cek:
            n_y = st.session_state.yukle_no
            cam = None
            if not st.session_state.kamera_acik:
                if st.button(t("Çerçeveli kamerayı aç (önerilen)"), type="primary", use_container_width=True, icon=":material/photo_camera:"):
                    st.session_state.kamera_acik = True
                    st.rerun()
            else:
                st.caption(t("Atığı yeşil karenin içine, tek başına al; model yalnızca bu kareye bakar. Tarayıcı bir kez kamera izni ister. "
                             "Kamera açılmazsa: adres çubuğundaki kilit simgesi → İzinler → Kamera → İzin ver."))
                cam = st.camera_input(t("Atığın fotoğrafını çekin"), label_visibility="collapsed", key=f"kamera_{n_y}")
                if st.button(t("Kamerayı kapat"), key="kamera_kapat", icon=":material/videocam_off:"):
                    st.session_state.kamera_acik = False
                    st.rerun()
            # type filtresi yok: Samsung Internet kamera fotoğrafını uzantısız adla gönderebiliyor; dosyayı kendimiz denetliyoruz
            file = st.file_uploader(t("…ya da galeriden seç / telefonun kendi kamerasıyla çek (bu yolda çerçeve gösterilemez)"),
                                    key=f"yukle_{n_y}")
            up = cam or file
            if up is not None:
                uid = (getattr(up, "file_id", None) or getattr(up, "name", "kamera"), getattr(up, "size", 0))
                if st.session_state.get("upload_id") != uid:
                    st.session_state.upload_id = uid
                    st.session_state.example = None
                if not st.session_state.get("example"):
                    try:
                        img = ImageOps.exif_transpose(Image.open(up)).convert("RGB")
                        source_name = uid[0]
                    except Exception:
                        img = None
                        st.error(t("Bu dosya fotoğraf olarak açılamadı. JPG, PNG, WEBP veya HEIC bir fotoğraf seçin."))
        with tab_ornek:
            ex = sorted(p for p in EXAMPLES.glob("*") if p.suffix.lower() in C.IMG_EXTS) if EXAMPLES.exists() else []
            if ex:
                st.caption(t("Kampüste ve evde çektiğimiz gerçek atık fotoğrafları. Birini seçip sonucu görün."))
                with st.container(key="galeri"):
                    cols = st.columns(min(3, len(ex)))
                    for i, p in enumerate(ex):
                        col = cols[i % len(cols)]
                        th = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
                        img_full(col, th.crop(frame_box(th)).resize((260, 260)))
                        if col.button(t("Bunu dene"), key=f"ex{i}", use_container_width=True):
                            st.session_state.example = str(p)
                if st.session_state.get("example"):
                    img = ImageOps.exif_transpose(Image.open(st.session_state.example)).convert("RGB")
                    source_name = Path(st.session_state.example).name
        with tab_qr:
            url, local = page_url() if qr_sekmesi else (None, True)
            q1, q2 = st.columns([1, 2])
            if url:
                png = qr_png(url)
                if png:
                    q1.image(png, width=200)
                q2.markdown(f"**{t('Telefon kamerasıyla QR kodu okutun.')}**  \n" +
                            (t("Telefon ve bilgisayar aynı Wi-Fi ağında olmalı.") if local else
                             t("Uygulama internette yayında; her ağdan ve mobil veriyle açılır.")))
                q2.code(url, language=None)
            elif qr_sekmesi:
                q2.info(t("Sayfanın adresi bulunamadı."))

        # ---------------- sonuç ----------------
        if img is not None:
            prob, dt, vek = predict(model, img)
            k = int(prob.argmax())
            cls = C.CLASSES[k]
            color = C.BIN_COLORS[cls][1]
            tc = "#14201a" if cls in KOYU_YAZI else "#ffffff"
            key = foto_hash(img)  # içerik özeti: aynı adlı iki telefon fotoğrafı da ayrı sayılır
            ornek = bool(st.session_state.get("example"))
            if st.session_state.get("last") != key:
                st.session_state.last = key
                st.session_state.history.append(cls)
                st.session_state.rated = False
                st.session_state.atildi = None
                st.session_state.kutu_ac = False
                st.session_state.atik_vek, st.session_state.atik_zaman = vek, time.time()
                st.session_state.atik_iz = parmak_izi(vek)
                st.session_state.tanit_mesaj = None
                if st.session_state.user and not ornek:  # örnek fotoğraflar puan vermez
                    try:
                        puan_t, mesaj_t = oyun.tanit(depo, st.session_state.user["id"], cls, float(prob[k]), key, prob[k] < EMIN_ESIK,
                                                     parmak_izi(vek))
                    except Exception:
                        puan_t, mesaj_t = 0, None
                    if puan_t:
                        st.session_state.tanit_mesaj = t("✨ +{p} puan: atığı tanıttın. Doğru kutuya atıp kutuyu doğrularsan +{q} puan daha.",
                                                         p=puan_t, q=oyun.PUAN_ATIK)
                        st.toast(t("+{p} puan", p=puan_t), icon="✨")
                        if st.session_state.sayfa == "hesabim":
                            st.rerun()  # Hesabım'daki sayılar hemen güncellensin
                    elif mesaj_t:
                        st.session_state.tanit_mesaj = t(mesaj_t)

            left, right = co, ci
            conf = 100 * prob[k]
            left.markdown(
                f"""<div class="res" style="background:linear-gradient(135deg,{color},{color}dd);color:{tc}">
                <div class="top"><div class="ic2">{ikon(SINIF_IKON[cls], 34)}</div><div><div class="t">{t("Atık türü")}</div>
                <div class="c">{sinif_adi(cls)}</div></div></div>
                <div class="k">{ikon("trash-2", 18)} {kutu_adi(cls)}</div><div class="tip">{t(BIN_INFO[cls][0])} {t(BIN_INFO[cls][1])}</div></div>
                <div class="ring">{ring(conf, color if cls != 'metal' else '#8f949b', yuzde(conf, 0), t('güven'))}
                {ring(min(100, 100 * dt / 2.0), '#2e8b3e', f'{1000 * dt:.0f} ms', t('tahmin süresi · hedef ≤ 2 sn'))}</div>""",
                unsafe_allow_html=True)
            second = int(np.argsort(-prob)[1])
            if prob[k] < EMIN_ESIK:
                left.markdown(f'<div class="warn">🤔 <b>{t("Model emin değil ({p}).", p=yuzde(conf, 0))}</b> '
                              f'{t("İkinci olasılık: <b>{s}</b> ({p}).", s=sinif_adi(C.CLASSES[second]), p=yuzde(100 * prob[second], 0))} '
                              f'{t("Atığı tek başına, flaşsız, iyi ışıkta ve çerçevenin ortasında tekrar çekin.")}</div>', unsafe_allow_html=True)
            if st.session_state.get("tanit_mesaj"):
                left.success(st.session_state.tanit_mesaj)
            elif not st.session_state.user:
                left.info(t("Hesap açarsan atığı tanıttığın için {p}, kutuya attığın için {q} puan kazanırsın.", p=oyun.PUAN_TANIT, q=oyun.PUAN_ATIK))
            aksiyon = left.container()
            if cls in PARCA_GORUNSUN:
                left.markdown(f'<div class="prts"><h5>{ikon("wrench", 17)} {t("Atığın birden çok parçası var mı?")}</h5><div class="sub">'
                              f'{t("Önce parçalarına ayırın, her parçayı kendi kutusuna atın.")}</div>' + parca_html() + '</div>', unsafe_allow_html=True)
            left.markdown(f"<h4 style='margin:22px 0 6px;font-family:Outfit,system-ui,sans-serif;color:var(--ink)'>{t('Tüm sınıfların olasılığı')}</h4>" + bars(prob),
                          unsafe_allow_html=True)
            _cerceveli = with_frame(img)
            img_full(right.container(key="onizleme"), _cerceveli, caption=t("Model yalnızca çerçevenin içine bakar"))

            user = st.session_state.user

            # ---- kutuya at: puan yalnızca kutunun canlı çekilen fotoğrafı doğrulanınca (galeriden seçilemez)
            with aksiyon.container(border=True):
                if st.session_state.get("atildi"):
                    st.success(st.session_state.atildi)
                else:
                    hedef = cls
                    if prob[k] < EMIN_ESIK:
                        hedef = st.selectbox(t("Model emin değil. Hangi kutuya atacaksın?"), C.CLASSES, index=k,
                                             format_func=lambda c: f"{sinif_adi(c)} → {kutu_adi(c)}")
                    ka = kutu_adi(hedef)
                    st.markdown(f"**♻️ {t('Atığı {kutu}ya at, kutunun fotoğrafını çek', kutu=ka.lower())}**")
                    kalan = oyun.KUTU_SURE_DK * 60 - (time.time() - st.session_state.atik_zaman)
                    if kalan <= 0:
                        st.warning(t("Kutu fotoğrafı için süre ({n} dk) doldu. Atığın fotoğrafını yeniden çek.", n=oyun.KUTU_SURE_DK))
                    elif not st.session_state.kutu_ac:
                        st.caption(t("Atığı kutuya attığın anda kutunun Ayrıştır QR etiketini (etiket yoksa kutunun kendisini) canlı çek: "
                                     "+{p} puan. Galeriden fotoğraf seçilemez. {dk} dakika içinde çek.", p=oyun.PUAN_ATIK, dk=int(kalan // 60) + 1))
                        if st.button(t("Kutunun fotoğrafını çek"), use_container_width=True, type="primary", icon=":material/qr_code_scanner:"):
                            st.session_state.kutu_ac = True
                            st.rerun()
                    else:
                        st.caption(t("Kutunun üzerindeki Ayrıştır QR etiketini yeşil karenin içine al ve çek. Etiket yoksa "
                                     "kutunun kendisini çerçevele; yan yana birkaç kutu varsa yalnızca attığın kutuyu."))
                        kf = st.camera_input(t("Kutunun fotoğrafı"), label_visibility="collapsed", key=f"kutu_{key}")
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
                                        mesaj = (t("Bu etiket bir {g}ya ait; atığın {h}ya gitmeli.", g=kutu_adi(gor).lower(), h=ka.lower()) if qr_id else
                                                 t("Bu bir {g} gibi görünüyor; atığın {h}ya gitmeli. Doğru kutuya attıysan kutuyu ya da "
                                                   "etiketini yakından tekrar çek.", g=kutu_adi(gor).lower(), h=ka.lower()))
                                    else:
                                        mesaj = t(mesaj)
                                    st.error(mesaj)
                                    st.caption(t("Tekrar çekmek için fotoğrafın altındaki “Yeniden çek” düğmesine bas."))
                                else:
                                    ozet = f"{key}:{kh}" + (f":q{qr_id}" if qr_id else "")
                                    try:
                                        if user:
                                            puan, hata = oyun.kutuya_at(depo, user["id"], hedef, float(prob[k]), ozet, prob[k] < EMIN_ESIK, qr_id,
                                                                        st.session_state.get("atik_iz"))
                                            nasil = (t("QR etiketi okundu (kutu {id})", id=qr_id) if qr_id else t("Kutu fotoğrafla doğrulandı"))
                                            st.session_state.atildi = t(hata) if hata else (
                                                "✅ " + nasil + ": " + t("+{p} puan! Ağacın büyüyor 🌱 (gelişimini Hesabım sayfasında görebilirsin)", p=puan))
                                            if puan:
                                                st.toast(t("+{p} puan", p=puan), icon="🌱")
                                                st.balloons()
                                        elif key in st.session_state.anon_hash or any(
                                                bin(int(e, 16) ^ int(st.session_state.get("atik_iz") or "0", 16)).count("1") <= oyun.BENZER_BIT
                                                for e in st.session_state.get("anon_iz", [])):
                                            st.session_state.atildi = t("Bu atık zaten sayıldı; yeni bir atıkla devam et.")
                                        elif st.session_state.anon_atis < oyun.SAATLIK_SINIR:
                                            depo.atis_ekle(None, hedef, float(prob[k]), 0, ozet, prob[k] < EMIN_ESIK)
                                            st.session_state.anon_atis += 1
                                            st.session_state.anon_hash.add(key)
                                            st.session_state.setdefault("anon_iz", []).append(st.session_state.get("atik_iz") or "0")
                                            st.session_state.atildi = t("Kutu doğrulandı ✅ Atığın kampüs ormanına katkı sağladı 🌳 "
                                                                        "Hesap açarsan kendi ağacını da büyütürsün.")
                                        else:
                                            st.session_state.atildi = t("Bu oturumda yeterince atık sayıldı, teşekkürler!")
                                    except Exception:
                                        st.session_state.atildi = t("Kayıt şu an yapılamadı; biraz sonra tekrar dene.")
                                    st.session_state.kutu_ac = False
                                    st.rerun()
                        if st.button(t("Vazgeç"), key="kutu_vazgec"):
                            st.session_state.kutu_ac = False
                            st.rerun()

            # ---- geri bildirim
            with aksiyon.container(border=True):
                durum = st.session_state.get("rated")
                if not durum:
                    st.markdown(f"**{t('Sonuç doğru mu?')}**")
                    f1, f2 = st.columns(2)
                    if f1.button(t("Doğru"), use_container_width=True, icon=":material/thumb_up:"):
                        st.session_state.feedback.append(True)
                        st.session_state.rated = "bitti"
                        if user:
                            try:
                                depo.geri_bildirim_ekle(user["id"], cls, float(prob[k]), True, cls, None)
                            except Exception:
                                pass
                        st.rerun()
                    if f2.button(t("Yanlış"), use_container_width=True, icon=":material/thumb_down:"):
                        st.session_state.feedback.append(False)
                        st.session_state.rated = "yanlis" if user else "bitti"
                        st.rerun()
                    if not user:
                        st.caption(t("Hesap açarsan geri bildirimin modeli geliştirmek için kaydedilir."))
                elif durum == "yanlis":
                    gercek = st.selectbox(t("Doğrusu hangisiydi?"), [c for c in C.CLASSES if c != cls], format_func=sinif_adi)
                    izin = st.checkbox(t("Bu fotoğrafın, modeli geliştirmek için saklanmasına izin veriyorum (yüz, isim veya kişisel bilgi içermediğinden emin ol)."))
                    if st.button(t("Gönder"), use_container_width=True):
                        yol = None
                        try:
                            if izin:
                                yol = depo.foto_yukle(foto_bayt(img), f"{gercek}/{key}.jpg")
                            depo.geri_bildirim_ekle(user["id"], cls, float(prob[k]), False, gercek, yol)
                        except Exception:
                            pass
                        st.session_state.rated = "bitti"
                        st.rerun()
                else:
                    st.success(t("Geri bildirimin için teşekkürler!") + (" " + t("Kaydedildi, model geliştirilirken kullanılacak.") if user else ""))

            img_full(co.container(key="onizleme_m"), _cerceveli, caption=t("Model yalnızca çerçevenin içine bakar"))  # telefonda sonucun altında
            if co.button(t("Yeni atık fotoğrafı"), use_container_width=True, key="yeni_atik", icon=":material/refresh:"):
                st.session_state.yukle_no += 1
                st.session_state.example = None
                st.session_state.upload_id = None
                st.session_state.kutu_ac = False
                st.rerun()

        else:
            co.markdown(f'<div class="bekle">{ikon("sparkles", 40)}<b>{t("Sonuç burada görünecek")}</b>'
                        f'<span>{t("Soldan fotoğraf çek, yükle ya da örnek bir atık seç. Atık türü, kutunun rengi ve güven burada çıkar.")}</span>'
                        f'<div class="bk">' + "".join(f'<i style="background:{C.BIN_COLORS[c][1]}"></i>' for c in C.CLASSES) + '</div></div>',
                        unsafe_allow_html=True)

        if st.session_state.history:
            hist, fb = st.session_state.history, st.session_state.feedback
            pills = "".join(f'<span class="pill" style="border-color:{C.BIN_COLORS[c][1]}">{ikon(SINIF_IKON[c], 15)} '
                            f'{sinif_adi(c)}: <b>{hist.count(c)}</b></span>' for c in C.CLASSES if hist.count(c))
            acc = (" · " + t("geri bildirime göre doğru: <b>{a}/{b}</b>", a=sum(fb), b=len(fb))) if fb else ""
            st.markdown(f'<div class="sess"><b>{t("Bu oturumda {n} atık sınıflandırıldı", n=len(hist))}{acc}</b>{pills}</div>',
                        unsafe_allow_html=True)


if st.query_params.get("yonetici") == "1":
    yonetici_sayfasi()
    st.stop()

if st.session_state.user and st.session_state.sayfa == "hesabim":
    hesap_sayfasi(st.session_state.user)
    st.stop()

# ======================================================================= ana sayfa
nav(f'<a href="#dene">{t("Dene")}</a><a href="#nasil">{t("Nasıl çalışır")}</a><a href="#agacim">{t("Ağacım")}</a>'
    f'<a href="#orman">{t("Kampüs ormanı")}</a><a href="#kutular">{t("Kutular")}</a><a href="#basari">{t("Başarım")}</a>'
    f'<a class="cta" href="#dene">{ikon("camera", 16)} {t("Hemen dene")}</a>')
st.markdown(f'<a class="mcta" href="#dene">{ikon("camera", 20)} {t("Atığını tanıt")}</a>', unsafe_allow_html=True)

_k = st.query_params.get("k")
if _k:
    _b = kutu_qr.kod_coz(KUTU_ANAHTAR, _k)
    if _b:
        st.info(t("📍 Bu bir Ayrıştır kutusu: **{kutu} ({sinif})**. Puan kazanmak için: 1) aşağıda atığının fotoğrafını çek, "
                  "2) atığı kutuya at, 3) “Kutunun fotoğrafını çek” deyip bu etiketi uygulamanın kamerasıyla çek.",
                  kutu=kutu_adi(_b["tur"]), sinif=sinif_adi(_b["tur"])))
    else:
        st.warning(t("Bu QR geçerli bir Ayrıştır kutu etiketi değil."))

if st.session_state.user:
    with st.container(key="ustbar"):
        st.markdown(t("👋 {selam}, **{nick}**. Atığını at, sonra gelişimini Hesabım sayfasında gör.", selam=selam(),
                      nick=html.escape(st.session_state.user["nick"])))

cards = ""
for f, c in HERO_CARDS:
    tb = thumb_b64(EXAMPLES / f"{f}.jpg")
    if tb:
        tc = "#14201a" if c in KOYU_YAZI else "#fff"
        cards += (f'<div class="fc"><img src="data:image/jpeg;base64,{tb}" alt=""><div class="tg">{ikon(SINIF_IKON[c], 16)} '
                  f'{sinif_adi(c)}<i style="background:{C.BIN_COLORS[c][1]};color:{tc}">{kutu_adi(c)}</i></div></div>')
chips = "".join(f'<span style="background:{C.BIN_COLORS[c][1]};color:{"#14201a" if c in KOYU_YAZI else "#fff"}" title="{sinif_adi(c)}">'
                f'{ikon(SINIF_IKON[c], 18)}</span>' for c in C.CLASSES)
st.markdown(f"""<div class="hero" id="top"><div class="in">
<div class="kick">{t("Sıfır Atık · Mersin Üniversitesi")}</div>
<h1>{t("Atığın hangi kutuya?")} <em class="hl" style="font-style:normal">{t("Fotoğrafını çek,")}</em> {t("gerisini yapay zekâ söylesin.")}</h1>
<p>{t("Ayrıştır, atığın fotoğrafından türünü tanır ve atılacağı Sıfır Atık kutusunu rengiyle gösterir. Uygulama indirmek gerekmez, telefon tarayıcısında çalışır.")}</p>
<div class="btns"><a class="btn p" href="#dene">{ikon("camera", 18)} {t("Fotoğrafla dene")}</a><a class="btn s" href="#basari">{ikon("chart-column", 18)} {t("Model ne kadar başarılı?")}</a></div>
<div class="chips">{chips}</div></div><div class="vis">{cards}</div></div>""", unsafe_allow_html=True)

st.markdown(f"""<div class="stats">
<div class="stat"><b>{yuzde(79.6)}</b><span>{t("gerçek kampüs fotoğraflarında doğruluk")}</span></div>
<div class="stat"><b>549</b><span>{t("özgün fotoğrafla test edildi")}</span></div>
<div class="stat"><b>&lt; 1 {t("sn")}</b><span>{t("fotoğraf başına sonuç")}</span></div>
<div class="stat"><b>5</b><span>{t("Sıfır Atık kutusu")}</span></div>
</div>
<div class="sec" id="dene" style="padding-bottom:14px"><div class="eyebrow">{t("Dene")}</div>
<div class="ttl">{t("Atığını <b>tanıt</b>")}</div>
<p class="lead">{t("Atığı tek başına, yeşil karenin ortasına al. Model yalnızca bu kareye bakar.")}</p></div>""", unsafe_allow_html=True)

deneme_alani()

# ---------------- nasıl çalışır ----------------
st.markdown(f"""<div class="sec band" id="nasil"><div class="eyebrow">{t("Nasıl çalışır")}</div>
<div class="ttl">{t("Üç adımda <b>doğru kutu</b>")}</div>
<p class="lead">{t("Model, fotoğrafın ortasındaki çerçeveye bakar. Atığı tek başına ve çerçevenin ortasına alırsan en doğru sonucu verir.")}</p>
<div class="steps">
<div class="step"><div class="n">{ikon("camera", 22)}</div><h4>{t("1. Fotoğrafını çek")}</h4><p>{t("Atığı yere ya da masaya koy, tek başına ve yakından çek. Flaşı kapat.")}</p></div>
<div class="step"><div class="n">{ikon("brain-circuit", 22)}</div><h4>{t("2. Yapay zekâ tanısın")}</h4><p>{t("CLIP görüntü modeli fotoğrafı inceler; kampüs fotoğraflarıyla eğitilen sınıflandırıcı beş sınıfın her biri için bir olasılık hesaplar.")}</p></div>
<div class="step"><div class="n">{ikon("recycle", 22)}</div><h4>{t("3. Doğru kutuya at, puanını al")}</h4><p>{t("Sonuç, kutunun renginde gösterilir. Atığı attıktan sonra kutunun QR etiketini çekersen ağacın büyür.")}</p></div>
</div></div>""", unsafe_allow_html=True)

# ---------------- ağacım ----------------
st.markdown(f"""<div class="sec" id="agacim" style="padding-bottom:14px"><div class="eyebrow">{t("Ağacım")}</div>
<div class="ttl">{t("Attığın her atık <b>ağacını büyütür</b>")}</div>
<p class="lead">{t("Hesap isteğe bağlı. Yalnızca bir takma ad ve 4 haneli PIN istenir; e-posta, ad-soyad ya da telefon tutulmaz. Atığı tanıttığında {p} puan, doğru kutuya atıp kutunun QR etiketini ya da fotoğrafını canlı çektiğinde {q} puan kazanırsın.", p=oyun.PUAN_TANIT, q=oyun.PUAN_ATIK)}</p></div>""",
            unsafe_allow_html=True)
user = st.session_state.user
with st.container(key="agacim"):
    if not user:
        a1, a2 = st.columns([1.1, 1])
        a1.markdown(f'<div>{oyun.sahne("kampus", 3, 0.4)}</div>', unsafe_allow_html=True)
        a1.caption(t("Örnek: 250 puanla kampüste bir ağaç. 2000 puanda bir ekosisteme dönüşür. Sahne mevsime göre değişir."))
        with a2:
            giris_paneli("alt")
    else:
        try:
            ist = oyun.istatistik(depo, user["id"])
        except Exception:
            ist = {"puan": 0, "adet": 0, "seri": 0}
        sv = oyun.seviye(ist["puan"])
        b1, b2 = st.columns([1.35, 1])
        tema_k = user.get("tema") if user.get("tema") in oyun.TEMALAR else "kampus"  # kaldırılan temalar kampüse döner
        b1.markdown(f'<div>{oyun.sahne(tema_k, sv["no"], sv["oran"])}</div>', unsafe_allow_html=True)
        with b2:
            st.markdown(f"""<h3 style="margin:0;font-family:Outfit,system-ui,sans-serif;color:var(--ink)">{html.escape(user['nick'])} · {sv['emoji']} {seviye_adi(sv)}</h3>
<div class="pb" style="margin-top:12px"><i style="width:{max(3, 100 * sv['oran']):.0f}%"></i></div>
<div class="mini"><div><b>{ist['puan']}</b><span>{t("puan")}</span></div><div><b>{ist['adet']}</b><span>{t("atık")}</span></div>
<div><b>{ist['seri']}</b><span>{t("gün üst üste")}</span></div></div>""", unsafe_allow_html=True)
            if st.button(t("Hesabım: gelişimim, temalar, fakültem"), use_container_width=True, type="primary", key="agac_hesabim", icon=":material/park:"):
                sayfa_ayarla("hesabim")
                st.rerun()
            if st.button(t("Çıkış yap"), key="agac_cikis", icon=":material/logout:"):
                cikis()

# ---------------- kampüs ormanı ----------------
try:
    tp = depo.topluluk()
except Exception:
    tp = {"toplam": 0, "fakulteler": [], "liderler": []}
benim_fak = (st.session_state.user or {}).get("fakulte")
benim_nick = (st.session_state.user or {}).get("nick")
fak_rows = "".join(f'<tr class="{"ben" if f["fakulte"] == benim_fak else ""}"><td>{i + 1}</td><td>{html.escape(t(f["fakulte"]))}</td>'
                   f'<td class="n">{f["puan"]}</td><td class="n">{f["adet"]}</td></tr>' for i, f in enumerate(tp["fakulteler"][:10]))
lid_rows = "".join(f'<tr class="{"ben" if l["nick"] == benim_nick else ""}"><td>{i + 1}</td><td>{html.escape(l["nick"])}</td>'
                   f'<td>{html.escape(t(l["fakulte"])) if l.get("fakulte") else "—"}</td><td class="n">{l["puan"]}</td></tr>'
                   for i, l in enumerate(tp["liderler"][:10]))
bos = f'<tr><td colspan="4" style="color:var(--mute)">{t("Henüz kimse yok, ilk sen ol!")}</td></tr>'
uyari = ("" if getattr(depo, "kalici", False) else
         f'<p class="lead" style="font-size:13px">{t("Deneme modu: puanlar uygulama yeniden başlayınca sıfırlanır.")}</p>')
st.markdown(f"""<div class="sec" id="orman"><div class="eyebrow">{t("Kampüs ormanı")}</div>
<div class="ttl">{t("Birlikte <b>{n}</b> atık doğru kutuya atıldı", n=tp['toplam'])}</div>
<p class="lead">{t("Herkesin attığı her 10 atık kampüs ormanına bir ağaç ekler; sıradaki ağaca {n} atık kaldı. Hesabı olmayanların atıkları da sayılır.", n=10 - tp['toplam'] % 10)}</p>{uyari}
<div class="orman-g"><div>{oyun.topluluk_sahnesi(tp['toplam'], t("Kampüs ormanı"))}</div>
<div class="about" style="margin-top:18px"><div class="card"><h4>{ikon("building-2", 19)} {t("Fakülteler yarışı")}</h4><table class="lb">
<tr><th>#</th><th>{t("Fakülte")}</th><th style="text-align:right">{t("Puan")}</th><th style="text-align:right">{t("Atık")}</th></tr>{fak_rows or bos}</table></div>
<div class="card"><h4>{ikon("trophy", 19)} {t("En çok atık atanlar")}</h4><table class="lb"><tr><th>#</th><th>{t("Takma ad")}</th><th>{t("Fakülte")}</th>
<th style="text-align:right">{t("Puan")}</th></tr>{lid_rows or bos}</table></div></div></div></div>""", unsafe_allow_html=True)

# ---------------- kutular ----------------
bins = ""
for c in C.CLASSES:
    tc = "#14201a" if c in KOYU_YAZI else "#ffffff"
    bins += (f'<div class="bin" style="background:{C.BIN_COLORS[c][1]};color:{tc}">{ikon(SINIF_IKON[c], 36, kalinlik=1.8)}'
             f'<h4>{sinif_adi(c)}</h4><div class="bn">{kutu_adi(c)}</div><p>{t(BIN_INFO[c][0])}</p>'
             f'<div class="tp">{ikon("lightbulb", 15)} <span>{t(BIN_INFO[c][1])}</span></div></div>')
st.markdown(f"""<div class="sec band" id="kutular"><div class="eyebrow">{t("Kutu rehberi")}</div>
<div class="ttl">{t("Hangi kutuya <b>ne atılır?</b>")}</div>
<p class="lead">{t("Renkler, Sıfır Atık Yönetmeliği’ndeki (Resmî Gazete, 12.07.2019) biriktirme ekipmanı renkleridir.")}</p>
<div class="bins">{bins}</div>
<div class="prts" style="margin-top:18px"><h5>{ikon("wrench", 17)} {t("Parçalarına ayır")}</h5><div class="sub">{t("Birden çok malzemeden oluşan atıkları bütün hâlde atmayın; parçalarına ayırıp her parçayı kendi kutusuna atın. (Çevre mühendisi görüşü)")}</div>{parca_html()}</div></div>""",
            unsafe_allow_html=True)

# ---------------- model başarımı ----------------
gri = ("#c9d1cc", "#c9d1cc")
g_model = cubuk([(t(a), v, "") for a, v in PERF_MODELLER], lambda i: ("#2e8b3e", "#2e8b3e") if i == len(PERF_MODELLER) - 1 else gri)
g_sinif = cubuk([(sinif_adi(c), 100 * a / b, f"{a}/{b}") for c, (a, b) in PERF_SINIF.items()],
                lambda i: (C.BIN_COLORS[C.CLASSES[i]][1], "#8f949b"))
tablo = "".join(f"<tr><td>{t(a)}</td><td class='n'>{yuzde(v)}</td></tr>" for a, v in PERF_MODELLER)
tablo2 = "".join(f"<tr><td>{sinif_adi(c)}</td><td class='n'>{a}/{b}</td><td class='n'>{yuzde(100 * a / b)}</td></tr>" for c, (a, b) in PERF_SINIF.items())
st.markdown(f"""<div class="sec" id="basari"><div class="eyebrow">{t("Model başarımı")}</div>
<div class="ttl">{t("Gerçek kampüs fotoğraflarında <b>%54,6 → %79,6</b>")}</div>
<p class="lead">{t("Ölçüm, kampüste ve evde çekilen 549 özgün fotoğrafla (48 farklı atık) yapıldı. Nesne bazlı 3 katlı çapraz doğrulama: bir atığın hiçbir fotoğrafı, o atığın test edildiği turda eğitimde yer almadı; ayarlar yalnızca eğitim verisinin içinde seçildi.")}</p>
<div class="kpi"><div><b>{yuzde(79.6)}</b><span>{t("tüm özgün fotoğraflar")}</span></div><div><b>{yuzde(74.6)}</b><span>{t("yalnızca kampüs fotoğrafları")}</span></div>
<div><b>37/48</b><span>{t("atık doğru tanındı")}</span></div><div><b>{yuzde(95.3)}</b><span>{t("TrashNet test kümesi")}</span></div></div>
<div class="perf"><div class="card"><h4>{ikon("chart-column", 19)} {t("Denenen yaklaşımlar: doğruluk")}</h4>{g_model}
<details class="tb"><summary>{t("Tablo olarak göster")}</summary><table class="lb">{tablo}</table></details>
<div class="not">{t("İyileşme: +25 yüzde puanı, %95 güven aralığı [+10,6, +37,9] (atık bazlı önyükleme). GrabCut ile arka plan silme ve kenar algılama da denendi; doğruluğu artırmadı.")}</div></div>
<div class="card"><h4>{ikon("target", 19)} {t("Sınıflara göre doğruluk (şimdiki model)")}</h4>{g_sinif}
<details class="tb"><summary>{t("Tablo olarak göster")}</summary><table class="lb">{tablo2}</table></details></div></div>
<div class="about" style="margin-top:18px"><div class="card"><h4>{ikon("triangle-alert", 19)} {t("Sınırlılıklar")}</h4><ul>
<li>{t("En çok hata, birden fazla malzemeden yapılmış atıklarda: ilaç blisteri (plastik + alüminyum), sigara paketi, metalize cips ambalajı. Bunlar için uygulama parçalarına ayırma rehberini gösterir.")}</li>
<li>{t("Kâğıt-karton ve “diğer” sınıfı en zor sınıflar; düz beyaz kutular ve beyaz poşetler karışabiliyor.")}</li>
<li>{t("Fotoğraflar tek bir telefonla çekildi; farklı kameralarda doğruluk değişebilir.")}</li>
<li>{t("Kampüs fotoğrafı sayısı arttıkça doğruluğun yükselmesi bekleniyor (öğrenme eğrisi: eğitimde kampüs fotoğrafı yokken %70,5).")}</li></ul></div>
<div class="card"><h4>{ikon("flask-conical", 19)} {t("Yöntem")}</h4><div class="kv"><span>{t("Görüntü modeli")}</span><b>CLIP ViT-L/14 (Apple DFN-2B)</b></div>
<div class="kv"><span>{t("Sınıflandırıcı")}</span><b>{t("Lojistik regresyon + sıfır-atış metin eşleşmesi")}</b></div>
<div class="kv"><span>{t("Eğitim verisi")}</span><b>{t("TrashNet + sentetik + 549 özgün fotoğraf")}</b></div>
<div class="kv"><span>{t("Bu sunucuda hesaplama")}</span><b style="font-weight:500;font-size:12px">{html.escape(getattr(model, "bilgi", ""))}</b></div>
<div class="not">{t("Görüntü modeli ağırlıkları Apple'ın yalnızca araştırma amaçlı kullanım lisansıyla dağıtılır.")}</div></div></div></div>""",
            unsafe_allow_html=True)

# ---------------- proje ----------------
st.markdown(f"""<div class="sec band" id="proje"><div class="eyebrow">{t("Proje")}</div>
<div class="ttl">{t("Derin öğrenme ile <b>kampüs atıklarının</b> sınıflandırılması")}</div>
<div class="about"><div class="card"><h4>{ikon("info", 19)} {t("Nasıl geliştirildi?")}</h4><ul>
<li>{t("<b>Veri:</b> Mersin Üniversitesi kampüsünde ve evde çekilen 549 özgün fotoğraf, TrashNet veri seti ve kampüs zeminleriyle üretilen sentetik görüntüler.")}</li>
<li>{t("<b>Model:</b> İlk sürümde MobileNetV2 (transfer öğrenme) kullanıldı; ResNet50, EfficientNetB0, GrabCut ve CLIP ViT-B/16 ile karşılaştırıldı. Şimdiki model CLIP ViT-L/14 üzerinde doğrusal sınıflandırıcıdır.")}</li>
<li>{t("<b>Çerçeve:</b> Model fotoğrafın yalnızca ortasına bakar; böylece zemin yerine atığa odaklanır.")}</li>
<li>{t("<b>Doğrulama:</b> Puan için atığın atıldığı kutunun QR etiketi (ya da fotoğrafı) canlı kamerayla çekilir.")}</li></ul></div>
<div class="card"><h4>{ikon("shield-check", 19)} {t("Gizlilik")}</h4><ul>
<li>{t("Giriş isteğe bağlı; hesap için yalnızca takma ad ve PIN (şifrelenmiş) tutulur.")}</li>
<li>{t("Fotoğraflar saklanmaz; yalnızca hesabı olan kullanıcı sonucu “yanlış” diye işaretleyip izin verirse modeli geliştirmek için saklanır.")}</li>
<li>{t("Kutu fotoğrafları saklanmaz; yalnızca tekrar sayılmasın diye özetleri tutulur.")}</li></ul></div></div></div>""", unsafe_allow_html=True)
alt_bilgi()
if os.environ.get("AYRISTIR_EKSIK"):  # test: çevirisi eksik metinleri yaz
    import dil
    with open(os.environ["AYRISTIR_EKSIK"], "a", encoding="utf-8") as _f:
        _f.writelines(m + "\n" for m in sorted(dil.EKSIK))
