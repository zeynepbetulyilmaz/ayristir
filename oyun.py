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

import sahneler

FAKULTELER = [  # Mersin Üniversitesi (tanitim.mersin.edu.tr, 2026)
    "Denizcilik Fakültesi", "Diş Hekimliği Fakültesi", "Eczacılık Fakültesi", "Eğitim Fakültesi", "Fen Fakültesi",
    "Güzel Sanatlar Fakültesi", "Hemşirelik Fakültesi", "İktisadi ve İdari Bilimler Fakültesi", "İlahiyat Fakültesi",
    "İletişim Fakültesi", "İnsan ve Toplum Bilimleri Fakültesi", "Mimarlık Fakültesi", "Mühendislik Fakültesi",
    "Müzik ve Sahne Sanatları Fakültesi", "Sağlık Bilimleri Fakültesi", "Spor Bilimleri Fakültesi",
    "Su Ürünleri Fakültesi", "Tıp Fakültesi", "Turizm Fakültesi", "Yüksekokul / Meslek Yüksekokulu",
    "Personel", "Ziyaretçi",
]
TEMALAR = {"kampus": "🏫 Kampüs", "bahar": "🌸 Bahar", "gece": "🌙 Kampüste gece"}
TEMA_KILIDI = {"bahar": 2, "gece": 3}  # tema -> açılması için gereken seviye no (Fidan, Ağaç)
KUTU_SURE_DK = 10       # atığın fotoğrafından sonra kutu fotoğrafı için süre

PUAN_TANIT = 5          # atığı tanıtmak (fotoğrafını çekip sınıflandırmak); her fotoğraf bir kez
PUAN_ATIK = 10          # atığın kutuya atıldığı doğrulandı (QR etiketi ya da kutunun fotoğrafı)
PUAN_QRSIZ = PUAN_ATIK  # eski ad (uyumluluk)
BENZER_BIT = 20         # görüntü parmak izleri en fazla bu kadar bit farklıysa "aynı atık" sayılır (bkz. clip_model.benzerlik_ozeti)
GUNLUK_TANIT = 20       # günde en fazla bu kadar tanıtma puanlanır (galeriden fotoğrafla puan toplanmasın)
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


def tanitma_mi(a: dict) -> bool:
    """Tanıtma kaydı mı (foto_hash "t<özet>"), yoksa kutuya atış mı ("<atık>:<kutu>...")?"""
    return (a.get("foto_hash") or "").startswith("t")


def _istatistik(kayitlar: list[dict], gb_sayisi: int) -> dict:
    atislar = [a for a in kayitlar if not tanitma_mi(a)]
    tanitlar = [a for a in kayitlar if tanitma_mi(a)]
    tur = {c: 0 for c in ("plastik", "kagit_karton", "cam", "metal", "diger")}
    for a in atislar:
        tur[a["sinif"]] = tur.get(a["sinif"], 0) + 1
    puan = sum(a["puan"] for a in kayitlar)
    gunler = [_gun(a["zaman"]) for a in atislar]
    etkin = [_gun(a["zaman"]) for a in kayitlar]
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    son14 = [(bugun - dt.timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    gunluk = [(g, gunler.count(g)) for g in son14]
    son = sorted(kayitlar, key=lambda a: a["zaman"], reverse=True)[:8]
    return {"puan": puan, "adet": len(atislar), "tanit": len(tanitlar), "turler": tur, "seri": seri_hesapla(etkin),
            "geri_bildirim": gb_sayisi, "gunluk": gunluk, "son": son,
            "bugun": etkin.count(bugun.isoformat()), "hafta": sum(n for _, n in gunluk[-7:])}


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
            toplam = c.execute("select count(*) from atislar where coalesce(foto_hash,'') not like 't%'").fetchone()[0]
            fak = [dict(r) for r in c.execute(
                "select k.fakulte, sum(a.puan) puan, count(case when coalesce(a.foto_hash,'') not like 't%' then 1 end) adet, "
                "count(distinct k.id) kisi from atislar a "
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
    """Atık ve kutu fotoğrafı özetleri (QR kutu kimliği "q..." ve parmak izi "s..." hariç)."""
    return {x for x in (h or "").split(":") if x and not x.startswith(("q", "s"))}


def _iz(h):
    """Kayıttaki görüntü parmak izi (":s<32 onaltılık>") ya da None."""
    for x in (h or "").split(":"):
        if x.startswith("s") and len(x) == 33:
            return x[1:]
    return None


def _ayni_atik_bugun(kayitlar, iz, tanitma):
    """Bugün, aynı türden (tanıtma ya da atış) bir kayıtta bu atığın benzeri var mı?"""
    if not iz:
        return False
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date().isoformat()
    for a in kayitlar:
        if tanitma_mi(a) == tanitma and _gun(a["zaman"]) == bugun:
            e = _iz(a["foto_hash"])
            if e and bin(int(e, 16) ^ int(iz, 16)).count("1") <= BENZER_BIT:
                return True
    return False


def kutuya_at(depo, uid, sinif, guven, foto_hash, dusuk_guven, qr_id=None, iz=None):
    """Puanı ekler (kutu doğrulandıktan sonra çağrılır). foto_hash = "<atık>:<kutu>[:q<etiket kimliği>]".
    Döner: (eklenen puan, mesaj)."""
    atis = depo.atislar(uid)
    yeni = _parcalar(foto_hash)
    if any(yeni & _parcalar(a["foto_hash"]) for a in atis):
        return 0, "Bu fotoğraf zaten sayıldı; yeni bir atıkla tekrar dene."
    if _ayni_atik_bugun(atis, iz, tanitma=False):
        return 0, "Bu atığı bugün zaten kutuya attın; aynı atığın yeni fotoğrafı puan vermez."
    if iz:
        foto_hash = f"{foto_hash}:s{iz}"
    if qr_id:
        sinir = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=QR_BEKLEME_SN)
        if any(f"q{qr_id}" in (a["foto_hash"] or "").split(":") and
               dt.datetime.fromisoformat(a["zaman"].replace("Z", "+00:00")) > sinir for a in atis):
            return 0, "Bu kutuya az önce atık attın; bir dakika sonra yeni atıkla tekrar dene."
    bir_saat = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
    atilan = [a for a in atis if not tanitma_mi(a)]
    son = [a for a in atilan if dt.datetime.fromisoformat(a["zaman"].replace("Z", "+00:00")) > bir_saat]
    if len(son) >= SAATLIK_SINIR:
        return 0, f"Saatte en fazla {SAATLIK_SINIR} atık sayılıyor; biraz sonra devam et."
    puan = PUAN_ATIK + (PUAN_YENI_TUR if not any(a["sinif"] == sinif for a in atilan) else 0)
    depo.atis_ekle(uid, sinif, guven, puan, foto_hash, dusuk_guven)
    return puan, None


def tanit(depo, uid, sinif, guven, foto_ozet, dusuk_guven, iz=None):
    """Atığı tanıtma puanı: her fotoğraf bir kez, aynı atığın yeni fotoğrafı aynı gün bir kez daha puan vermez,
    günde en fazla GUNLUK_TANIT. Döner: (eklenen puan, mesaj)."""
    atis = depo.atislar(uid)
    kayit = "t" + foto_ozet
    if any((a["foto_hash"] or "").split(":")[0] == kayit for a in atis):
        return 0, "Bu fotoğraf zaten sayıldı; yeni bir atıkla tekrar dene."
    if _ayni_atik_bugun(atis, iz, tanitma=True):
        return 0, "Bu atığı bugün zaten tanıttın; yeni bir atıkla devam et."
    if iz:
        kayit += f":s{iz}"
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date().isoformat()
    if sum(1 for a in atis if tanitma_mi(a) and _gun(a["zaman"]) == bugun) >= GUNLUK_TANIT:
        return 0, "Bugünkü tanıtma puanı sınırına ulaştın; atığı kutuya atarak puan kazanmaya devam edebilirsin."
    depo.atis_ekle(uid, sinif, guven, PUAN_TANIT, kayit, dusuk_guven)
    return PUAN_TANIT, None


# ------------------------------------------------------------------ sahneler (SVG)
def sahne(tema: str, seviye_no: int, oran: float = 0.0, ms: str | None = None, yb: bool | None = None, etiket: str = "") -> str:
    """Seviyeye göre büyüyen kişisel sahne (bkz. sahneler.py; mevsim tarihten seçilir)."""
    return sahneler.sahne(tema, seviye_no, oran, etiket or f"Seviye {seviye_no + 1}: {SEVIYELER[seviye_no][1]}", ms, yb)


def topluluk_sahnesi(toplam_atik: int, etiket: str = "Kampüs ormanı", ms: str | None = None, yb: bool | None = None) -> str:
    """Ortak kampüs/fakülte ormanı: her 10 atık bir ağaç."""
    return sahneler.topluluk_sahnesi(toplam_atik, f"{etiket}: {min(48, toplam_atik // 10)} ağaç, {toplam_atik % 10} fidan", ms, yb)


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
