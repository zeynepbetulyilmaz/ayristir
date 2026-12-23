"""Ayrıştır – isteğe bağlı hesap ve oyunlaştırma.

Hesap: takma ad + 4 haneli PIN (e-posta, ad-soyad, telefon tutulmaz; PIN tuzlu PBKDF2 ile saklanır).
Puan: fotoğraf çekince değil, atığı attığı kutunun canlı kamerayla çekilen fotoğrafı doğrulanınca kazanılır
(bkz. clip_model.Siniflandirici.kutu_kontrol; galeriden fotoğraf seçilemez).
Depolama: Streamlit secrets içinde SUPABASE_URL ve SUPABASE_SERVICE_KEY varsa Supabase (kalıcı);
yoksa yerel SQLite (Streamlit Cloud'da uygulama yeniden başlayınca silinir).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
from pathlib import Path

import requests

FAKULTELER = [  # Mersin Üniversitesi (tanitim.mersin.edu.tr, 2026)
    "Denizcilik Fakültesi", "Diş Hekimliği Fakültesi", "Eczacılık Fakültesi", "Eğitim Fakültesi", "Fen Fakültesi",
    "Güzel Sanatlar Fakültesi", "Hemşirelik Fakültesi", "İktisadi ve İdari Bilimler Fakültesi", "İlahiyat Fakültesi",
    "İletişim Fakültesi", "İnsan ve Toplum Bilimleri Fakültesi", "Mimarlık Fakültesi", "Mühendislik Fakültesi",
    "Müzik ve Sahne Sanatları Fakültesi", "Sağlık Bilimleri Fakültesi", "Spor Bilimleri Fakültesi",
    "Su Ürünleri Fakültesi", "Tıp Fakültesi", "Turizm Fakültesi", "Yüksekokul / Meslek Yüksekokulu",
    "Personel", "Ziyaretçi",
]
TEMALAR = {"kampus": "🏫 Kampüs", "orman": "🌲 Orman", "deniz": "🌊 Deniz", "bahar": "🌸 Bahar", "gece": "🌙 Kampüste gece"}
TEMA_KILIDI = {"bahar": 2, "gece": 3}  # tema -> açılması için gereken seviye no (Fidan, Ağaç)
KUTU_SURE_DK = 10       # atığın fotoğrafından sonra kutu fotoğrafı için süre

PUAN_ATIK = 10          # QR etiketli kutuya atılan her atık
PUAN_QRSIZ = 5          # etiketi olmayan kutu (yalnızca fotoğrafla doğrulandı)
QR_BEKLEME_SN = 60      # aynı kişi aynı etiketli kutuyu en erken bu kadar saniye sonra yeniden kullanabilir
PUAN_YENI_TUR = 5       # bir türü ilk kez atma bonusu
SAATLIK_SINIR = 30      # kişi başı saatlik en fazla atık (hile önleme)
SEVIYELER = [  # (eşik puan, ad, emoji)
    (0, "Tohum", "🌰"), (30, "Filiz", "🌱"), (100, "Fidan", "🌿"), (250, "Ağaç", "🌳"),
    (500, "Koru", "🌳🌳"), (1000, "Orman", "🌲"), (2000, "Ekosistem", "🦋"),
]
ROZETLER = [  # (anahtar, emoji, ad, açıklama)
    ("ilk", "🎉", "İlk adım", "İlk atığını doğru kutuya attın"),
    ("on", "🔟", "On atık", "10 atık attın"),
    ("elli", "🏅", "Elli atık", "50 atık attın"),
    ("yuz", "🏆", "Yüz atık", "100 atık attın"),
    ("cam", "🍾", "Cam avcısı", "İlk cam atığını attın"),
    ("bes_kutu", "🎨", "Beş kutu", "Beş türün hepsinden atık attın"),
    ("seri7", "🔥", "Yedi gün", "7 gün üst üste atık attın"),
    ("ogretmen", "🧑‍🏫", "Model öğretmeni", "10 kez geri bildirim verdin"),
]
NICK_RE = re.compile(r"^[A-Za-z0-9_çğıöşüÇĞİÖŞÜ]{3,20}$")


# ------------------------------------------------------------------ yardımcılar
def pin_hash(pin: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()
    return h, salt


def gecerli_nick(nick: str) -> bool:
    return bool(NICK_RE.match(nick or ""))


def gecerli_pin(pin: str) -> bool:
    return bool(re.fullmatch(r"\d{4}", pin or ""))


def seviye(puan: int) -> dict:
    i = max(k for k, (esik, _, _) in enumerate(SEVIYELER) if puan >= esik)
    esik, ad, emo = SEVIYELER[i]
    sonraki = SEVIYELER[i + 1][0] if i + 1 < len(SEVIYELER) else None
    oran = 1.0 if sonraki is None else (puan - esik) / (sonraki - esik)
    return {"no": i, "ad": ad, "emoji": emo, "sonraki": sonraki, "oran": oran,
            "sonraki_ad": SEVIYELER[i + 1][1] if sonraki else None}


def rozetler(ist: dict) -> set[str]:
    n, tur = ist["adet"], ist["turler"]
    k = set()
    if n >= 1: k.add("ilk")
    if n >= 10: k.add("on")
    if n >= 50: k.add("elli")
    if n >= 100: k.add("yuz")
    if tur.get("cam"): k.add("cam")
    if len([t for t, v in tur.items() if v]) >= 5: k.add("bes_kutu")
    if ist["seri"] >= 7: k.add("seri7")
    if ist["geri_bildirim"] >= 10: k.add("ogretmen")
    return k


def seri_hesapla(gunler: list[str]) -> int:
    """Bugünden (ya da dünden) geriye kesintisiz gün sayısı."""
    g = sorted({dt.date.fromisoformat(x) for x in gunler}, reverse=True)
    if not g:
        return 0
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    if (bugun - g[0]).days > 1:
        return 0
    s = 1
    for a, b in zip(g, g[1:]):
        if (a - b).days == 1:
            s += 1
        else:
            break
    return s


def _simdi() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _gun(ts: str) -> str:  # UTC zaman damgası -> İstanbul günü
    t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone(dt.timedelta(hours=3))).date().isoformat()


def _istatistik(atislar: list[dict], gb_sayisi: int) -> dict:
    tur = {c: 0 for c in ("plastik", "kagit_karton", "cam", "metal", "diger")}
    for a in atislar:
        tur[a["sinif"]] = tur.get(a["sinif"], 0) + 1
    puan = sum(a["puan"] for a in atislar)
    gunler = [_gun(a["zaman"]) for a in atislar]
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    son14 = [(bugun - dt.timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    gunluk = [(g, gunler.count(g)) for g in son14]
    son = sorted(atislar, key=lambda a: a["zaman"], reverse=True)[:6]
    return {"puan": puan, "adet": len(atislar), "turler": tur, "seri": seri_hesapla(gunler),
            "geri_bildirim": gb_sayisi, "gunluk": gunluk, "son": son,
            "bugun": gunler.count(bugun.isoformat()), "hafta": sum(n for _, n in gunluk[-7:])}


# ------------------------------------------------------------------ depolama
class SQLiteDepo:
    kalici = False

    def __init__(self, yol: Path):
        self.yol, self.kilit = Path(yol), threading.Lock()
        self.foto_dir = self.yol.parent / "geri_bildirim_foto"
        with self._baglan() as c:
            c.executescript("""
            create table if not exists kullanicilar(id integer primary key autoincrement, nick text unique collate nocase,
              pin_hash text, pin_salt text, fakulte text, tema text default 'kampus', olusturma text);
            create table if not exists atislar(id integer primary key autoincrement, kullanici_id integer, sinif text,
              guven real, puan integer, foto_hash text, dusuk_guven integer, zaman text);
            create table if not exists geri_bildirimler(id integer primary key autoincrement, kullanici_id integer,
              tahmin text, guven real, dogru integer, gercek text, foto_yolu text, zaman text);
            """)

    def _baglan(self):
        c = sqlite3.connect(self.yol, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def kullanici(self, nick):
        with self._baglan() as c:
            r = c.execute("select * from kullanicilar where nick = ?", (nick,)).fetchone()
            return dict(r) if r else None

    def kullanici_ekle(self, nick, h, salt, fakulte):
        with self.kilit, self._baglan() as c:
            c.execute("insert into kullanicilar(nick,pin_hash,pin_salt,fakulte,olusturma) values(?,?,?,?,?)",
                      (nick, h, salt, fakulte, _simdi()))
        return self.kullanici(nick)

    def tema_kaydet(self, uid, tema):
        with self._baglan() as c:
            c.execute("update kullanicilar set tema=? where id=?", (tema, uid))

    def fakulte_kaydet(self, uid, fakulte):
        with self._baglan() as c:
            c.execute("update kullanicilar set fakulte=? where id=?", (fakulte, uid))

    def atislar(self, uid):
        with self._baglan() as c:
            return [dict(r) for r in c.execute("select sinif,puan,foto_hash,zaman from atislar where kullanici_id=?", (uid,))]

    def atis_ekle(self, uid, sinif, guven, puan, foto_hash, dusuk):
        with self.kilit, self._baglan() as c:
            c.execute("insert into atislar(kullanici_id,sinif,guven,puan,foto_hash,dusuk_guven,zaman) values(?,?,?,?,?,?,?)",
                      (uid, sinif, guven, puan, foto_hash, int(dusuk), _simdi()))

    def geri_bildirim_sayisi(self, uid):
        with self._baglan() as c:
            return c.execute("select count(*) from geri_bildirimler where kullanici_id=?", (uid,)).fetchone()[0]

    def geri_bildirim_ekle(self, uid, tahmin, guven, dogru, gercek, foto_yolu):
        with self.kilit, self._baglan() as c:
            c.execute("insert into geri_bildirimler(kullanici_id,tahmin,guven,dogru,gercek,foto_yolu,zaman) values(?,?,?,?,?,?,?)",
                      (uid, tahmin, guven, int(dogru), gercek, foto_yolu, _simdi()))

    def foto_yukle(self, veri: bytes, ad: str) -> str:
        self.foto_dir.mkdir(parents=True, exist_ok=True)
        (self.foto_dir / ad).write_bytes(veri)
        return str(self.foto_dir / ad)

    def topluluk(self):
        with self._baglan() as c:
            toplam = c.execute("select count(*) from atislar").fetchone()[0]
            fak = [dict(r) for r in c.execute(
                "select k.fakulte, sum(a.puan) puan, count(*) adet, count(distinct k.id) kisi from atislar a "
                "join kullanicilar k on k.id=a.kullanici_id where k.fakulte is not null and k.fakulte!='' "
                "group by k.fakulte order by puan desc")]
            lid = [dict(r) for r in c.execute(
                "select k.nick, k.fakulte, sum(a.puan) puan from atislar a join kullanicilar k on k.id=a.kullanici_id "
                "group by k.id order by puan desc limit 10")]
        return {"toplam": toplam, "fakulteler": fak, "liderler": lid}


class SupabaseDepo:
    kalici = True
    KOVA = "geri-bildirim"

    def __init__(self, url: str, anahtar: str):
        self.url = url.rstrip("/")
        self.h = {"apikey": anahtar, "Content-Type": "application/json"}
        if anahtar.startswith("eyJ"):  # eski tip JWT "service_role" anahtarı; yeni "sb_secret_" anahtarları yalnızca apikey ile gider
            self.h["Authorization"] = f"Bearer {anahtar}"

    def _get(self, tablo, **q):
        r = requests.get(f"{self.url}/rest/v1/{tablo}", headers=self.h, params=q, timeout=15)
        r.raise_for_status()
        return r.json()

    def _post(self, tablo, veri, donus=False):
        h = dict(self.h, Prefer="return=representation" if donus else "return=minimal")
        r = requests.post(f"{self.url}/rest/v1/{tablo}", headers=h, data=json.dumps(veri), timeout=15)
        r.raise_for_status()
        return r.json() if donus else None

    def kullanici(self, nick):
        r = self._get("kullanicilar", select="*", nick=f"ilike.{nick}")
        r = [x for x in r if x["nick"].lower() == nick.lower()]
        return r[0] if r else None

    def kullanici_ekle(self, nick, h, salt, fakulte):
        return self._post("kullanicilar", {"nick": nick, "pin_hash": h, "pin_salt": salt, "fakulte": fakulte}, donus=True)[0]

    def tema_kaydet(self, uid, tema):
        r = requests.patch(f"{self.url}/rest/v1/kullanicilar", headers=self.h, params={"id": f"eq.{uid}"},
                           data=json.dumps({"tema": tema}), timeout=15)
        r.raise_for_status()

    def fakulte_kaydet(self, uid, fakulte):
        r = requests.patch(f"{self.url}/rest/v1/kullanicilar", headers=self.h, params={"id": f"eq.{uid}"},
                           data=json.dumps({"fakulte": fakulte}), timeout=15)
        r.raise_for_status()

    def atislar(self, uid):
        return self._get("atislar", select="sinif,puan,foto_hash,zaman", kullanici_id=f"eq.{uid}")

    def atis_ekle(self, uid, sinif, guven, puan, foto_hash, dusuk):
        self._post("atislar", {"kullanici_id": uid, "sinif": sinif, "guven": float(guven), "puan": puan,
                               "foto_hash": foto_hash, "dusuk_guven": bool(dusuk)})

    def geri_bildirim_sayisi(self, uid):
        h = dict(self.h, Prefer="count=exact")
        r = requests.head(f"{self.url}/rest/v1/geri_bildirimler", headers=h, params={"kullanici_id": f"eq.{uid}"}, timeout=15)
        rng = r.headers.get("content-range", "*/0")
        return int(rng.split("/")[-1] or 0)

    def geri_bildirim_ekle(self, uid, tahmin, guven, dogru, gercek, foto_yolu):
        self._post("geri_bildirimler", {"kullanici_id": uid, "tahmin": tahmin, "guven": float(guven), "dogru": bool(dogru),
                                        "gercek": gercek, "foto_yolu": foto_yolu})

    def foto_yukle(self, veri: bytes, ad: str) -> str:
        h = {k: v for k, v in self.h.items() if k != "Content-Type"}
        h.update({"Content-Type": "image/jpeg", "x-upsert": "true"})
        r = requests.post(f"{self.url}/storage/v1/object/{self.KOVA}/{ad}", headers=h, data=veri, timeout=30)
        r.raise_for_status()
        return f"{self.KOVA}/{ad}"

    def topluluk(self):
        r = requests.post(f"{self.url}/rest/v1/rpc/ayristir_topluluk", headers=self.h, data="{}", timeout=15)
        r.raise_for_status()
        return r.json()


def depo_ac(secrets_obj, yerel_yol: Path):
    url = key = None
    try:
        url, key = secrets_obj.get("SUPABASE_URL"), secrets_obj.get("SUPABASE_SERVICE_KEY")
    except Exception:
        pass
    url, key = url or os.environ.get("SUPABASE_URL"), key or os.environ.get("SUPABASE_SERVICE_KEY")
    if url and key:
        return SupabaseDepo(url, key)
    return SQLiteDepo(yerel_yol)


# ------------------------------------------------------------------ oyun işlemleri
def hesap_ac(depo, nick, pin, fakulte):
    if not gecerli_nick(nick):
        return None, "Takma ad 3–20 karakter olmalı; yalnızca harf, rakam ve _ kullanılabilir."
    if not gecerli_pin(pin):
        return None, "PIN 4 rakamdan oluşmalı."
    if depo.kullanici(nick):
        return None, "Bu takma ad alınmış, başka bir tane dene."
    h, salt = pin_hash(pin)
    return depo.kullanici_ekle(nick, h, salt, fakulte or None), None


def giris(depo, nick, pin):
    u = depo.kullanici(nick or "")
    if not u or not gecerli_pin(pin):
        return None
    h, _ = pin_hash(pin, u["pin_salt"])
    return u if hmac.compare_digest(h, u["pin_hash"]) else None


def istatistik(depo, uid):
    return _istatistik(depo.atislar(uid), depo.geri_bildirim_sayisi(uid))


def _parcalar(h):
    """Atık ve kutu fotoğrafı özetleri (QR kutu kimliği "q..." hariç: aynı kutu tekrar kullanılabilir)."""
    return {x for x in (h or "").split(":") if x and not x.startswith("q")}


def kutuya_at(depo, uid, sinif, guven, foto_hash, dusuk_guven, qr_id=None):
    """Puanı ekler (kutu doğrulandıktan sonra çağrılır). foto_hash = "<atık>:<kutu>[:q<etiket kimliği>]".
    Döner: (eklenen puan, mesaj)."""
    atis = depo.atislar(uid)
    yeni = _parcalar(foto_hash)
    if any(yeni & _parcalar(a["foto_hash"]) for a in atis):
        return 0, "Bu fotoğraf zaten sayıldı; yeni bir atıkla tekrar dene."
    if qr_id:
        sinir = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=QR_BEKLEME_SN)
        if any(f"q{qr_id}" in (a["foto_hash"] or "").split(":") and
               dt.datetime.fromisoformat(a["zaman"].replace("Z", "+00:00")) > sinir for a in atis):
            return 0, "Bu kutuya az önce atık attın; bir dakika sonra yeni atıkla tekrar dene."
    bir_saat = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
    son = [a for a in atis if dt.datetime.fromisoformat(a["zaman"].replace("Z", "+00:00")) > bir_saat]
    if len(son) >= SAATLIK_SINIR:
        return 0, f"Saatte en fazla {SAATLIK_SINIR} atık sayılıyor; biraz sonra devam et."
    puan = (PUAN_ATIK if qr_id else PUAN_QRSIZ) + (PUAN_YENI_TUR if not any(a["sinif"] == sinif for a in atis) else 0)
    depo.atis_ekle(uid, sinif, guven, puan, foto_hash, dusuk_guven)
    return puan, None


# ------------------------------------------------------------------ sahneler (SVG)
def _agac(x, y, s, renk="#2e8b3e", gecikme=0.0, koyu="#1f6b2e"):
    return (f'<g class="sway" style="transform-origin:{x}px {y}px;animation-delay:{gecikme:.1f}s">'
            f'<rect x="{x - 3 * s:.1f}" y="{y - 26 * s:.1f}" width="{6 * s:.1f}" height="{26 * s:.1f}" rx="{2 * s:.1f}" fill="#7a5230"/>'
            f'<circle cx="{x:.1f}" cy="{y - 34 * s:.1f}" r="{17 * s:.1f}" fill="{renk}"/>'
            f'<circle cx="{x - 11 * s:.1f}" cy="{y - 26 * s:.1f}" r="{11 * s:.1f}" fill="{koyu}"/>'
            f'<circle cx="{x + 11 * s:.1f}" cy="{y - 27 * s:.1f}" r="{12 * s:.1f}" fill="{renk}"/></g>')


def _cam(x, y, s, gecikme=0.0):
    return (f'<g class="sway" style="transform-origin:{x}px {y}px;animation-delay:{gecikme:.1f}s">'
            f'<rect x="{x - 2.5 * s:.1f}" y="{y - 14 * s:.1f}" width="{5 * s:.1f}" height="{14 * s:.1f}" fill="#6b4a2b"/>'
            f'<polygon points="{x},{y - 62 * s:.1f} {x - 18 * s:.1f},{y - 14 * s:.1f} {x + 18 * s:.1f},{y - 14 * s:.1f}" fill="#1f6b3a"/>'
            f'<polygon points="{x},{y - 70 * s:.1f} {x - 13 * s:.1f},{y - 36 * s:.1f} {x + 13 * s:.1f},{y - 36 * s:.1f}" fill="#2e8b4e"/></g>')


def _cicek(x, y, renk):
    return (f'<g><line x1="{x}" y1="{y}" x2="{x}" y2="{y - 9}" stroke="#3a7d2c" stroke-width="1.5"/>'
            f'<circle cx="{x}" cy="{y - 10}" r="3.2" fill="{renk}"/><circle cx="{x}" cy="{y - 10}" r="1.2" fill="#ffd54a"/></g>')


def _kus(gecikme, y):
    return (f'<g class="fly" style="animation-delay:{gecikme}s"><path d="M0,{y} q6,-6 12,0 q6,-6 12,0" '
            f'stroke="#2b2b2b" stroke-width="2" fill="none"/></g>')


def sahne(tema: str, seviye_no: int, oran: float = 0.0) -> str:
    """Seviyeye göre büyüyen sahne. seviye_no 0..6."""
    L = seviye_no
    W, H = 640, 300
    gid = f"{tema}{L}"  # aynı sayfada birden çok sahne olursa gradyan kimlikleri çakışmasın
    css = ("<style>.sway{animation:sway 4s ease-in-out infinite}@keyframes sway{0%,100%{transform:rotate(-1.5deg)}"
           "50%{transform:rotate(1.5deg)}}.fly{animation:fly 14s linear infinite}@keyframes fly{from{transform:translate(-40px,0)}"
           "to{transform:translate(700px,-20px)}}.wave{animation:wave 3s ease-in-out infinite}@keyframes wave{0%,100%"
           "{transform:translateX(0)}50%{transform:translateX(-12px)}}.fish{animation:fish 9s linear infinite}@keyframes fish"
           "{from{transform:translateX(-60px)}to{transform:translateX(700px)}}.grow{animation:grow 1.2s ease-out both}"
           "@keyframes grow{from{transform:scale(.2);opacity:0}to{transform:scale(1);opacity:1}}"
           ".cloud{animation:cloud 46s linear infinite}@keyframes cloud{from{transform:translateX(-200px)}to{transform:translateX(760px)}}"
           ".leaf{animation:leaf 7s ease-in infinite}@keyframes leaf{0%{transform:translate(0,0) rotate(0);opacity:0}"
           "10%{opacity:1}100%{transform:translate(38px,70px) rotate(300deg);opacity:0}}"
           ".twk{animation:twk 2.6s ease-in-out infinite}@keyframes twk{0%,100%{opacity:.25}50%{opacity:1}}"
           ".ff{animation:ff 5s ease-in-out infinite}@keyframes ff{0%,100%{transform:translate(0,0);opacity:.2}"
           "50%{transform:translate(14px,-12px);opacity:1}}"
           ".bfly{animation:bfly 12s ease-in-out infinite}@keyframes bfly{0%{transform:translate(0,0)}25%{transform:translate(80px,-30px)}"
           "50%{transform:translate(170px,0)}75%{transform:translate(90px,25px)}100%{transform:translate(0,0)}}"
           ".flap{animation:flap .35s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}"
           "@keyframes flap{from{transform:scaleX(1)}to{transform:scaleX(.25)}}"
           "@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>")
    p = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" '
         f'aria-label="Seviye {L + 1}: {SEVIYELER[L][1]}" style="width:100%;height:auto;border-radius:20px;display:block">', css]
    t = min(1.0, (L + oran) / 6)  # 0 gri -> 1 canlı
    mix = lambda a, b: "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    if tema == "deniz":
        p.append(f'<defs><linearGradient id="g{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{mix((170, 175, 180), (120, 200, 240))}"/>'
                 f'<stop offset="1" stop-color="{mix((205, 208, 210), (215, 240, 250))}"/></linearGradient></defs>')
        p.append(f'<rect width="{W}" height="{H}" fill="url(#g{gid})"/>')
        p.append(f'<rect y="120" width="{W}" height="120" fill="{mix((95, 110, 120), (30, 140, 200))}"/>')
        p.append(f'<g class="wave"><path d="M-20,120 q20,-8 40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 v8 h-700z" fill="{mix((140, 150, 158), (120, 200, 235))}"/></g>')
        p.append(f'<path d="M0,240 q160,-25 320,-8 t320,-6 V{H} H0z" fill="{mix((175, 165, 150), (240, 220, 170))}"/>')
        cop = max(0, 6 - L)  # kıyıdaki çöpler azalır
        for i in range(cop):
            x = 60 + i * 95
            p.append(f'<rect x="{x}" y="{252 + (i % 2) * 10}" width="16" height="8" rx="2" fill="#9aa0a6" transform="rotate({(i * 37) % 40 - 20} {x} 256)"/>')
        if L >= 2:
            for i in range(min(L - 1, 5)):
                x = 70 + i * 120
                p.append(f'<g class="grow"><path d="M{x},238 c-8,-20 -2,-30 0,-42 c2,12 10,20 0,42" fill="#ff7f6e"/>'
                         f'<path d="M{x + 14},238 c-6,-14 0,-22 2,-30 c2,9 6,16 -2,30" fill="#ffb36b"/></g>')
        for i in range(min(L, 5)):
            y = 150 + (i % 3) * 25
            p.append(f'<g class="fish" style="animation-delay:{-i * 2.1:.1f}s"><ellipse cx="0" cy="{y}" rx="12" ry="6" fill="{["#ffcc4d", "#ff8a65", "#4fc3f7", "#ba68c8", "#81c784"][i]}"/>'
                     f'<polygon points="-12,{y} -20,{y - 6} -20,{y + 6}" fill="#f4a63a"/></g>')
        if L >= 6:
            p.append('<g class="fish" style="animation-delay:-4s;animation-duration:16s"><ellipse cx="0" cy="200" rx="22" ry="13" fill="#5d8a4e"/>'
                     '<circle cx="24" cy="198" r="6" fill="#6f9a5c"/></g>')
    else:
        orman = tema == "orman"
        gece, bahar = tema == "gece", tema == "bahar"
        if gece:
            p.append(f'<defs><linearGradient id="g{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1d3a"/>'
                     '<stop offset="1" stop-color="#2c4a7a"/></linearGradient></defs>')
        else:
            p.append(f'<defs><linearGradient id="g{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{mix((160, 165, 170), (110, 190, 235))}"/>'
                     f'<stop offset="1" stop-color="{mix((200, 202, 205), (220, 240, 250))}"/></linearGradient></defs>')
        p.append(f'<rect width="{W}" height="{H}" fill="url(#g{gid})"/>')
        if gece:  # yıldızlar ve ay
            for i in range(28):
                x, y = (i * 97) % 630 + 5, (i * 53) % 120 + 8
                p.append(f'<circle class="twk" style="animation-delay:{-(i % 7) * 0.4:.1f}s" cx="{x}" cy="{y}" r="{1 + (i % 3) * 0.5}" fill="#fff"/>')
            p.append('<circle cx="560" cy="56" r="24" fill="#f4f1d0"/><circle cx="571" cy="49" r="22" fill="#14284a"/>')
        elif L >= 2:
            p.append(f'<circle cx="560" cy="58" r="26" fill="#ffd54a" opacity="{0.5 + 0.08 * L:.2f}"/>')
        if not gece:  # süzülen bulutlar
            for i, (y, sc, d) in enumerate(((40, 1.0, 0), (78, 0.7, -17), (24, 0.55, -31))):
                p.append(f'<g class="cloud" style="animation-delay:{d}s;animation-duration:{46 + 9 * i}s"><g fill="#fff" opacity="{0.55 + 0.35 * t:.2f}" '
                         f'transform="translate(0 {y}) scale({sc})"><ellipse cx="40" cy="14" rx="34" ry="13"/><ellipse cx="70" cy="8" rx="24" ry="14"/>'
                         '<ellipse cx="18" cy="10" rx="16" ry="10"/></g></g>')
        if not orman:  # kampüs binaları
            pen = "#ffd66b" if gece else "#c9d3dc"
            p.append(f'<g fill="{"#3b4a63" if gece else "#8d939a"}" opacity=".9"><rect x="40" y="110" width="120" height="110"/><rect x="175" y="80" width="90" height="140"/>'
                     f'<rect x="420" y="100" width="150" height="120"/></g><g fill="{pen}">' +
                     "".join(f'<rect x="{x}" y="{y}" width="12" height="14" opacity="{(0.95 if (x + y) % 3 else 0.25) if gece else 1}"/>'
                             for xs, ys in ((range(55, 150, 24), range(125, 205, 26)), (range(190, 255, 24), range(95, 205, 26)),
                                            (range(435, 560, 24), range(115, 205, 26))) for x in xs for y in ys) + '</g>')
        else:
            p.append(f'<path d="M0,190 q120,-70 240,-20 t240,-30 t200,10 V230 H0z" fill="{mix((150, 155, 150), (120, 170, 120))}"/>')
        zemin = "#2f5a3a" if gece else mix((150, 150, 150), (110, 180, 90))
        p.append(f'<rect y="215" width="{W}" height="{H - 215}" fill="{zemin}"/>')
        if not orman:
            p.append(f'<path d="M290,{H} L330,215 L370,215 L420,{H}z" fill="{"#5b6170" if gece else mix((175, 175, 175), (215, 200, 170))}"/>')
        renk, koyu = ("#f48fb1", "#e06c97") if bahar else ("#2e8b3e", "#1f6b2e")
        # oyuncunun ağacı (merkez)
        cx, cy = (320, 262) if orman else (250, 262)
        if L == 0:
            p.append(f'<g class="grow"><ellipse cx="{cx}" cy="{cy}" rx="22" ry="7" fill="#6b4a2b"/><ellipse cx="{cx}" cy="{cy - 5}" rx="6" ry="4" fill="#a0703f"/></g>')
        elif L == 1:
            p.append(f'<g class="grow sway" style="transform-origin:{cx}px {cy}px"><ellipse cx="{cx}" cy="{cy}" rx="22" ry="7" fill="#6b4a2b"/>'
                     f'<path d="M{cx},{cy} v-22" stroke="#3a8d2c" stroke-width="3"/><ellipse cx="{cx - 8}" cy="{cy - 22}" rx="8" ry="4" fill="#4caf50"/>'
                     f'<ellipse cx="{cx + 8}" cy="{cy - 26}" rx="8" ry="4" fill="#66bb6a"/></g>')
        else:
            boy = {2: 0.75, 3: 1.25, 4: 1.35, 5: 1.45, 6: 1.5}[L]
            p.append('<g class="grow">' + _agac(cx, cy, boy, renk, koyu=koyu) + '</g>')
            # ağaçtan düşen yapraklar / çiçek yaprakları
            for i in range(3 + 2 * (L - 2) if (bahar or L >= 3) and not gece else 0):
                x, y = cx - 22 + (i * 17) % 44, cy - 52 * boy + (i % 3) * 8
                p.append(f'<ellipse class="leaf" style="animation-delay:{-i * 1.3:.1f}s;animation-duration:{6 + i % 4}s" cx="{x:.0f}" cy="{y:.0f}" '
                         f'rx="3.4" ry="2" fill="{"#f8bbd0" if bahar else ["#7cb342", "#c0ca33", "#ffb74d"][i % 3]}"/>')
        # çevre: koru / orman / ekosistem
        diger = []
        if L >= 4:
            diger += [(cx - 110, 250, 0.9), (cx + 120, 255, 1.0)]
        if L >= 5:
            diger += [(cx - 200, 262, 1.1), (cx + 210, 262, 1.05), (cx + 60, 286, 0.8)]
        if L >= 6:
            diger += [(cx - 60, 292, 0.7), (cx + 300, 285, 0.9), (60, 288, 0.8)]
        for i, (x, y, s_) in enumerate(diger):
            if 0 < x < W:
                p.append('<g class="grow">' + (_cam(x, y, s_, i * 0.4) if orman else _agac(x, y, s_, renk, i * 0.4, koyu)) + '</g>')
        if L >= 3:
            for i in range(4 + 3 * (L - 3)):
                x = 30 + (i * 83) % 600
                p.append(_cicek(x, 290 - (i % 3) * 8, ["#ff6f91", "#ffd54a", "#b39ddb", "#ffffff"][i % 4]))
        if gece:  # ateş böcekleri
            for i in range(2 + 2 * L):
                x, y = 40 + (i * 71) % 560, 200 + (i * 29) % 80
                p.append(f'<circle class="ff" style="animation-delay:{-i * 0.7:.1f}s" cx="{x}" cy="{y}" r="2.2" fill="#fff59d"/>')
        elif L >= 2:  # kelebekler
            for i in range(min(3, L - 1)):
                x, y = 90 + i * 170, 180 - i * 15
                p.append(f'<g class="bfly" style="animation-delay:{-i * 4}s"><g class="flap"><path d="M{x},{y} c-8,-9 -14,-2 -8,4 c-6,4 2,10 8,2 '
                         f'c6,8 14,2 8,-2 c6,-6 0,-13 -8,-4z" fill="{["#ff8a65", "#ba68c8", "#4fc3f7"][i]}"/></g></g>')
        if L >= 6:
            p.append(f'<path d="M0,280 q160,-18 320,0 t320,0" stroke="#4fc3f7" stroke-width="7" fill="none" opacity=".85"/>')
            if orman:
                p.append('<g><ellipse cx="470" cy="276" rx="16" ry="9" fill="#a0703f"/><circle cx="486" cy="266" r="6" fill="#a0703f"/>'
                         '<path d="M486,260 l4,-10 M490,262 l6,-8" stroke="#6b4a2b" stroke-width="2"/></g>')
        if not gece:
            for i in range(max(0, L - 3)):
                p.append(_kus(-i * 3.5, 60 + i * 18))
    p.append("</svg>")
    return "".join(p)


def topluluk_sahnesi(toplam_atik: int, etiket: str = "Kampüs ormanı") -> str:
    """Ortak orman: her 10 atık bir ağaç (en fazla 60); kalan atıklar fidan olarak görünür. En yeni ağaç büyüyerek gelir."""
    n, kalan = min(60, toplam_atik // 10), toplam_atik % 10
    W, H = 640, 200
    p = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" '
         f'aria-label="{etiket}: {n} ağaç ve {kalan} fidan" style="width:100%;height:auto;border-radius:20px;display:block">'
         '<style>.sway{animation:sway 5s ease-in-out infinite}@keyframes sway{0%,100%{transform:rotate(-1deg)}'
         '50%{transform:rotate(1deg)}}.cloud{animation:cloud 50s linear infinite}@keyframes cloud{from{transform:translateX(-200px)}'
         'to{transform:translateX(760px)}}.fly{animation:fly 16s linear infinite}@keyframes fly{from{transform:translate(-40px,0)}'
         'to{transform:translate(700px,-16px)}}.yeni{animation:yeni 2.4s ease-out both;transform-box:fill-box;transform-origin:bottom}'
         '@keyframes yeni{0%{transform:scale(.1);opacity:0}60%{transform:scale(1.15);opacity:1}100%{transform:scale(1)}}'
         '@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>'
         '<defs><linearGradient id="tg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#bfe3f5"/>'
         '<stop offset="1" stop-color="#eaf6ee"/></linearGradient></defs>'
         f'<rect width="{W}" height="{H}" fill="url(#tg)"/><circle cx="590" cy="34" r="18" fill="#ffd54a" opacity=".9"/>' +
         "".join(f'<g class="cloud" style="animation-delay:{d}s"><g fill="#fff" opacity=".85" transform="translate(0 {y}) scale({sc})">'
                 '<ellipse cx="40" cy="14" rx="34" ry="13"/><ellipse cx="70" cy="8" rx="24" ry="14"/></g></g>'
                 for y, sc, d in ((14, 0.8, 0), (36, 0.55, -24))) +
         '<g fill="#b8c2ca"><rect x="70" y="62" width="110" height="78"/><rect x="190" y="40" width="70" height="100"/>'
         '<rect x="430" y="56" width="130" height="84"/></g><g fill="#dfe7ee">' +
         "".join(f'<rect x="{x}" y="{y}" width="10" height="12"/>' for x in range(82, 172, 20) for y in range(74, 132, 22)) +
         "".join(f'<rect x="{x}" y="{y}" width="10" height="12"/>' for x in range(200, 252, 20) for y in range(52, 132, 22)) +
         "".join(f'<rect x="{x}" y="{y}" width="10" height="12"/>' for x in range(442, 552, 20) for y in range(68, 132, 22)) +
         f'</g><rect y="138" width="{W}" height="{H - 138}" fill="#a5d6a7"/>']
    yerler = []
    for i in range(60):
        sira = i // 15
        x = 25 + (i % 15) * 42 + (sira % 2) * 21
        yerler.append((x, 150 + sira * 14, 0.5 + 0.07 * sira))
    dikili = yerler[:n]
    for i, (x, y, s) in enumerate(sorted(dikili, key=lambda t: t[1])):
        a = _agac(x, y, s, gecikme=(i % 7) * 0.5)
        p.append(f'<g class="yeni">{a}</g>' if dikili and (x, y, s) == dikili[-1] else a)
    if n < 60:
        for j in range(kalan):  # sıradaki ağaca doğru fidanlar
            x = 40 + j * 62
            p.append(f'<g class="sway" style="transform-origin:{x}px 192px"><path d="M{x},192 v-12" stroke="#3a8d2c" stroke-width="2.5"/>'
                     f'<ellipse cx="{x - 5}" cy="180" rx="5" ry="2.6" fill="#4caf50"/><ellipse cx="{x + 5}" cy="177" rx="5" ry="2.6" fill="#66bb6a"/></g>')
    if n >= 5:
        p.append(_kus(-2, 30) + _kus(-9, 46))
    p.append("</svg>")
    return "".join(p)


def fakulte_durumu(tp: dict, fakulte: str | None) -> dict | None:
    """Fakültenin sıralaması, toplamı ve bir üstteki fakülteye farkı."""
    if not fakulte:
        return None
    fl = tp.get("fakulteler") or []
    for i, f in enumerate(fl):
        if f["fakulte"] == fakulte:
            ust = fl[i - 1] if i > 0 else None
            return {"sira": i + 1, "toplam_fak": len(fl), "puan": f["puan"], "adet": f["adet"], "kisi": f.get("kisi", 0),
                    "ust": ust["fakulte"] if ust else None, "fark": (ust["puan"] - f["puan"] + 1) if ust else 0}
    return {"sira": None, "toplam_fak": len(fl), "puan": 0, "adet": 0, "kisi": 0, "ust": None, "fark": 0}
