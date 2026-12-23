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


class Siniflandirici:
    def __init__(self, kafa_yolu):
        from open_clip.factory import get_model_config
        from open_clip.model import _build_vision_tower

        torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
        cfg = get_model_config(MODEL_ADI)
        with torch.device("meta"):  # boş iskelet: ağırlıklar doğrudan fp16 olarak yerleşir, fazladan kopya yok
            vis = _build_vision_tower(cfg["embed_dim"], cfg["vision_cfg"], quick_gelu=True)
        vis.load_state_dict(_gorsel_agirliklar(), assign=True)
        self.vis = vis.eval()
        self.dtype = torch.float16
        k = np.load(kafa_yolu)
        self.W, self.b, self.T, self.alfa = k["W"], k["b"], k["T"], float(k["alfa"])
        self.siniflar = [str(s) for s in k["siniflar"]]
        # İşlemci bf16'yı donanımda destekliyorsa çok daha hızlıdır; fp16 yavaşsa bf16'ya geç (doğruluk farkı ihmal edilebilir)
        x = torch.zeros(1, 3, BOYUT, BOYUT)
        self._ileri(x)
        t = time.perf_counter(); self._ileri(x); sure = time.perf_counter() - t
        if sure > 0.6:
            self.vis = self.vis.to(torch.bfloat16); self.dtype = torch.bfloat16
            self._ileri(x)
            t = time.perf_counter(); self._ileri(x)
            if time.perf_counter() - t > sure:  # bf16 daha yavaşsa geri dön
                self.vis = self.vis.to(torch.float16); self.dtype = torch.float16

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

    def olasilik(self, img):
        v = self._ileri(self.on_isle(img.convert("RGB")))
        v = v / (np.linalg.norm(v) + 1e-8)
        def sm(z):
            z = z - z.max(); e = np.exp(z); return e / e.sum()
        return (1 - self.alfa) * sm(self.W @ v + self.b) + self.alfa * sm(100.0 * self.T @ v)
