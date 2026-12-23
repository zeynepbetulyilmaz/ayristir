"""Ayrıştır sınıflandırıcısı: CLIP ViT-L/14 (Apple DFN-2B) görüntü kulesi + doğrusal sınıflandırıcı + sıfır-atış metin eşleşmesi.

- Görüntü kulesi ağırlıkları ilk açılışta Hugging Face'ten (apple/DFN2B-CLIP-ViT-L-14) indirilir,
  yalnızca görüntü kısmı fp16 olarak diske kaydedilir (~580 MB) ve sonraki açılışlarda oradan okunur.
- Sınıflandırıcı (models/clip_l14_kafa.npz): TrashNet + 549 özgün fotoğraf üzerinde eğitilmiş lojistik regresyon
  ağırlıkları (W, b) ve 5 sınıfın metin vektörleri (T). Olasılık = (1-alfa)·softmax(Wv+b) + alfa·softmax(100·v·T).
- Ölçüm (nesne bazlı 3 katlı çapraz doğrulama, 549 foto / 48 atık): %79,6 – bkz. outputs/model_karti.json.

Lisans notu: DFN2B-CLIP ağırlıkları Apple'ın yalnızca araştırma amaçlı kullanıma izin veren lisansıyla dağıtılır.
"""
import os
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HF_REPO = "apple/DFN2B-CLIP-ViT-L-14"
HF_FILE = "open_clip_pytorch_model.bin"
MODEL_ADI = "ViT-L-14-quickgelu"
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
BOYUT = 224


def _onbellek():
    d = Path(os.environ.get("AYRISTIR_MODEL_DIR", Path.home() / ".cache" / "ayristir"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ayikla(hedef):
    """Tam CLIP dosyasını indirip yalnızca görüntü kulesini fp16 olarak kaydeder (ayrı süreçte çalışır)."""
    from huggingface_hub import hf_hub_download
    yol = hf_hub_download(HF_REPO, HF_FILE)
    sd = torch.load(yol, mmap=True, weights_only=True, map_location="cpu")  # dosya belleğe eşlenir, kopyalanmaz
    vis = {k[len("visual."):]: v.to(torch.float16).clone() for k, v in sd.items() if k.startswith("visual.")}
    del sd
    torch.save(vis, str(hedef) + ".tmp")
    os.replace(str(hedef) + ".tmp", hedef)
    try:  # 1,7 GB'lık tam dosyaya artık gerek yok
        os.remove(os.path.realpath(yol))
    except OSError:
        pass


def _gorsel_agirliklar():
    """fp16 görüntü kulesi ağırlıkları (dict). Yoksa ayrı bir süreçte indirip ayıklar:
    böylece ayıklama sırasındaki bellek tepesi uygulamanın sürecine yansımaz."""
    hedef = _onbellek() / "dfn2b_l14_visual_fp16.pt"
    if not hedef.exists():
        import subprocess, sys
        subprocess.run([sys.executable, "-c", f"import clip_model as m, pathlib; m._ayikla(pathlib.Path({str(hedef)!r}))"],
                       check=True, cwd=str(Path(__file__).resolve().parent))
    return torch.load(hedef, weights_only=True, map_location="cpu", mmap=True)


def gercek_cekirdek():
    """Kapsayıcıya ayrılan çekirdek sayısı (os.cpu_count sunucunun tümünü gösterebilir)."""
    n = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    try:  # cgroup v2 kotası, ör. "200000 100000" -> 2 çekirdek
        kota, donem = open("/sys/fs/cgroup/cpu.max").read().split()[:2]
        if kota != "max":
            n = min(n, max(1, int(-(-int(kota) // int(donem)))))
    except (OSError, ValueError):
        pass
    try:  # cgroup v1
        kota = int(open("/sys/fs/cgroup/cpu/cpu.cfs_quota_us").read())
        donem = int(open("/sys/fs/cgroup/cpu/cpu.cfs_period_us").read())
        if kota > 0:
            n = min(n, max(1, -(-kota // donem)))
    except (OSError, ValueError):
        pass
    return max(1, min(4, n))


_R = None


def benzerlik_ozeti(v):
    """128 bitlik görüntü parmak izi (rastgele düzlemlerle SimHash, 32 onaltılık karakter). Aynı atığın yeni fotoğrafları
    birkaç bit farklı, farklı atıklar çok farklı çıkar (549 fotoğrafta ≤20 bit eşiği: farklı atıkların %1,1'i karışıyor).
    Modül düzeyinde: sunucuda önbellekteki eski model nesnesi de kullanabilsin."""
    global _R
    if _R is None or _R.shape[0] != len(v):
        _R = np.random.default_rng(20261224).standard_normal((len(v), 128)).astype(np.float32)
    return np.packbits(np.asarray(v, np.float32) @ _R > 0).tobytes().hex()


class Siniflandirici:
    def __init__(self, kafa_yolu):
        from open_clip.factory import get_model_config
        from open_clip.model import _build_vision_tower

        self.cekirdek = gercek_cekirdek()
        torch.set_num_threads(self.cekirdek)  # fazlası aynı çekirdekler için çekişir ve yavaşlatır
        cfg = get_model_config(MODEL_ADI)
        sd = _gorsel_agirliklar()  # fp16, diskten eşlenmiş

        def kur(dt):
            with torch.device("meta"):  # boş iskelet: ağırlıklar doğrudan istenen hassasiyette yerleşir
                v = _build_vision_tower(cfg["embed_dim"], cfg["vision_cfg"], quick_gelu=True)
            v.load_state_dict({k: t.to(dt) for k, t in sd.items()}, assign=True)
            return v.eval()

        # Hızlı hassasiyet işlemciye bağlı: bf16 donanım desteği (AVX512-BF16/AMX) varsa bf16 (az bellek, hızlı),
        # yoksa fp32 (bf16 yazılımla taklit edilip çok yavaşlar). Tek model kurulur; bellek tepesi düşük kalır.
        bayrak = ""
        try:
            bayrak = open("/proc/cpuinfo").read()
        except OSError:
            pass
        dt = torch.bfloat16 if ("avx512_bf16" in bayrak or "amx_bf16" in bayrak) else torch.float32
        if os.environ.get("AYRISTIR_DTYPE") in ("float32", "bfloat16", "float16"):
            dt = getattr(torch, os.environ["AYRISTIR_DTYPE"])
        self.vis, self.dtype = kur(dt), dt
        x = torch.zeros(1, 3, BOYUT, BOYUT)
        with torch.no_grad():
            self.vis(x.to(dt))
            t = time.perf_counter(); self.vis(x.to(dt)); self.olcum = round(time.perf_counter() - t, 2)
        del sd
        self.bilgi = f"{str(self.dtype).replace('torch.', '')}, {self.cekirdek} çekirdek, ısınma ölçümü {self.olcum} sn"
        k = np.load(kafa_yolu)
        self.W, self.b, self.T, self.alfa = k["W"], k["b"], k["T"], float(k["alfa"])
        self.siniflar = [str(s) for s in k["siniflar"]]
        km = Path(kafa_yolu).with_name("kutu_metin.npz")  # kutu doğrulama metin vektörleri (src/kutu_metin.py)
        self.kutu_gruplar, self.kutu_T = (None, None)
        if km.exists():
            z = np.load(km)
            self.kutu_gruplar, self.kutu_T = [str(g) for g in z["gruplar"]], z["T"]

    @torch.no_grad()
    def _ileri(self, x):
        return self.vis(x.to(self.dtype))[0].float().numpy()

    @staticmethod
    def on_isle(img):
        """open_clip ile aynı: kısa kenar 224 (bicubic), ortadan 224x224, normalize."""
        w, h = img.size
        s = BOYUT / min(w, h)
        img = img.resize((max(BOYUT, round(w * s)), max(BOYUT, round(h * s))), Image.BICUBIC)
        w, h = img.size
        l, t = int(round((w - BOYUT) / 2.0)), int(round((h - BOYUT) / 2.0))
        img = img.crop((l, t, l + BOYUT, t + BOYUT))
        a = (np.asarray(img, np.float32) / 255.0 - MEAN) / STD
        return torch.from_numpy(a.transpose(2, 0, 1).copy())[None]

    def vektor(self, img):
        v = self._ileri(self.on_isle(img.convert("RGB")))
        return v / (np.linalg.norm(v) + 1e-8)

    @staticmethod
    def _sm(z):
        z = z - z.max(); e = np.exp(z); return e / e.sum()

    def olasilik(self, img, v=None):
        v = self.vektor(img) if v is None else v
        return (1 - self.alfa) * self._sm(self.W @ v + self.b) + self.alfa * self._sm(100.0 * self.T @ v)

    # Kutu doğrulama eşikleri. Gerçek kampüs kutusu fotoğraflarıyla ayarlanmadı (bkz. README); ilk sürüm.
    KUTU_ESIK = 0.6       # kutu gruplarının toplam olasılığı en az bu kadar
    TUR_PAYI = 0.4        # hedef kutu türünün, kutu olasılığı içindeki payı
    EKRAN_ESIK = 0.25     # ekran/basılı fotoğraf olasılığı bunu aşarsa reddet
    BENZER_ESIK = 0.80    # kutu fotoğrafı atığın fotoğrafına bu kadar benziyorsa reddet

    def qr_ekranda_mi(self, img):
        """QR etiketi bir telefon/bilgisayar ekranında mı (1) yoksa bir kutunun üzerinde mi (0)?"""
        if self.kutu_T is None or "q_ekran" not in self.kutu_gruplar:
            return 0.0
        i = [self.kutu_gruplar.index("q_ekran"), self.kutu_gruplar.index("q_etiket")]
        return float(self._sm(100.0 * self.kutu_T[i] @ self.vektor(img))[0])

    def kutu_kontrol(self, img, hedef, atik_vektor=None):
        """Canlı çekilen kutu fotoğrafı, atığın gitmesi gereken kutuya mı ait?
        Döner: (kabul, mesaj, ayrıntı). Model yalnızca çerçevenin içine bakar (kare, ortadan)."""
        if self.kutu_T is None:
            return True, "", {}
        v = self.vektor(img)
        gr = [x for x in self.kutu_gruplar if not x.startswith("q_")]  # q_: yalnızca QR ekran denetimi
        P = self._sm(100.0 * self.kutu_T[[self.kutu_gruplar.index(x) for x in gr]] @ v)
        g = dict(zip(gr, P.round(4).tolist()))
        kutular = [x for x in gr if not x.startswith("x_")]
        kutu = sum(g[x] for x in kutular)
        en = max(kutular, key=g.get)
        ayr = {"skorlar": g, "kutu": round(kutu, 3), "en_olasi": en}
        if atik_vektor is not None:
            ayr["atik_benzerlik"] = round(float(v @ atik_vektor), 3)
            if ayr["atik_benzerlik"] >= self.BENZER_ESIK:
                return False, "Bu fotoğraf atığın kendisine çok benziyor. Atığı attığın kutuyu çek.", ayr
        if g.get("x_ekran", 0) >= self.EKRAN_ESIK:
            return False, "Ekran ya da basılı bir fotoğraf gibi görünüyor. Kutunun kendisini canlı çek.", ayr
        if kutu < self.KUTU_ESIK or gr[int(P.argmax())].startswith("x_"):
            return False, "Fotoğrafta atık kutusu göremedim. Kutuyu yeşil karenin içine alıp tekrar çek.", ayr
        gri = {"metal", "diger"}  # açık gri ve koyu gri kutular ışığa göre karışabiliyor
        if en == hedef or g[hedef] / kutu >= self.TUR_PAYI or {en, hedef} <= gri:
            return True, "", ayr
        return False, f"_tur_:{en}", ayr  # arayüz kutu adını Türkçe yazar

