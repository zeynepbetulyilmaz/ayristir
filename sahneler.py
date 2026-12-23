"""Ayrıştır – oyunlaştırma sahneleri (SVG): kişisel sahne ve ortak kampüs/fakülte ormanı.

Mersin Üniversitesi kampüsünden esinlenen bir arka plan: Toros dağları, deniz, rektörlük kulesi, cam cepheli
fakülte binası, kubbeli kütüphane, palmiyeler, aydınlatma direkleri ve Sıfır Atık kutu seti.
Mevsim tarihe göre kendiliğinden seçilir (İstanbul saati): kışın Toroslarda kar ve kar yağışı, ilkbaharda
çiçekler ve kelebekler, yazın parlak güneş, sonbaharda turuncu yapraklar. Yılbaşı haftalarında ışık süsleri.
Tüm hareketler CSS animasyonudur; "hareketi azalt" ayarında durur.
"""
from __future__ import annotations

import datetime as dt

MEVSIMLER = {"kis": "❄️", "ilkbahar": "🌸", "yaz": "☀️", "sonbahar": "🍂"}


def mevsim(tarih: dt.date | None = None) -> str:
    t = tarih or dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    return {12: "kis", 1: "kis", 2: "kis", 3: "ilkbahar", 4: "ilkbahar", 5: "ilkbahar",
            6: "yaz", 7: "yaz", 8: "yaz"}.get(t.month, "sonbahar")


def yilbasi(tarih: dt.date | None = None) -> bool:
    t = tarih or dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    return (t.month == 12 and t.day >= 18) or (t.month == 1 and t.day <= 6)


CSS = ("<style>"
       ".sway{animation:sway 4.5s ease-in-out infinite}@keyframes sway{0%,100%{transform:rotate(-1.4deg)}50%{transform:rotate(1.4deg)}}"
       ".cloud{animation:cloud 60s linear infinite}@keyframes cloud{from{transform:translateX(-220px)}to{transform:translateX(780px)}}"
       ".fly{animation:fly 16s linear infinite}@keyframes fly{from{transform:translate(-40px,0)}to{transform:translate(700px,-24px)}}"
       ".boat{animation:boat 70s linear infinite}@keyframes boat{from{transform:translateX(-60px)}to{transform:translateX(700px)}}"
       ".flag{animation:flag 1.6s ease-in-out infinite;transform-box:fill-box;transform-origin:left center}"
       "@keyframes flag{0%,100%{transform:skewY(0)}50%{transform:skewY(6deg) scaleX(.92)}}"
       ".snow{animation:snow linear infinite}@keyframes snow{from{transform:translate(0,-20px)}to{transform:translate(18px,320px)}}"
       ".leaf{animation:leaf 8s ease-in infinite}@keyframes leaf{0%{transform:translate(0,0) rotate(0);opacity:0}10%{opacity:1}"
       "100%{transform:translate(46px,110px) rotate(320deg);opacity:0}}"
       ".twk{animation:twk 2.6s ease-in-out infinite}@keyframes twk{0%,100%{opacity:.25}50%{opacity:1}}"
       ".glow{animation:glow 3s ease-in-out infinite}@keyframes glow{0%,100%{opacity:.55}50%{opacity:.9}}"
       ".ff{animation:ff 5s ease-in-out infinite}@keyframes ff{0%,100%{transform:translate(0,0);opacity:.2}50%{transform:translate(14px,-12px);opacity:1}}"
       ".bfly{animation:bfly 12s ease-in-out infinite}@keyframes bfly{0%{transform:translate(0,0)}25%{transform:translate(80px,-30px)}"
       "50%{transform:translate(170px,0)}75%{transform:translate(90px,25px)}100%{transform:translate(0,0)}}"
       ".flap{animation:flap .35s ease-in-out infinite alternate;transform-box:fill-box;transform-origin:center}"
       "@keyframes flap{from{transform:scaleX(1)}to{transform:scaleX(.25)}}"
       ".rays{animation:rays 40s linear infinite;transform-box:fill-box;transform-origin:center}@keyframes rays{to{transform:rotate(360deg)}}"
       ".grow{animation:grow 1.2s ease-out both;transform-box:fill-box;transform-origin:bottom}"
       "@keyframes grow{from{transform:scale(.2);opacity:0}to{transform:scale(1);opacity:1}}"
       ".yeni{animation:yeni 2.4s ease-out both;transform-box:fill-box;transform-origin:bottom}"
       "@keyframes yeni{0%{transform:scale(.1);opacity:0}60%{transform:scale(1.15);opacity:1}100%{transform:scale(1)}}"
       ".bulb{animation:bulb 1.2s steps(2) infinite}@keyframes bulb{50%{opacity:.25}}"
       "@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>")

# mevsime göre ağaç tepesi renkleri (açık, koyu)
YAPRAK = {"kis": ("#3f8f6a", "#2c6e52"), "ilkbahar": ("#5fb85a", "#3f9445"), "yaz": ("#2e9a3e", "#1f7a2e"),
          "sonbahar": ("#e0892f", "#c2561f")}


def _mix(a, b, t):
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def agac(x, y, s, renk="#2e8b3e", koyu="#1f6b2e", gecikme=0.0, kar=False):
    """Yuvarlak tepeli ağaç; kar=True ise tepede kar örtüsü."""
    p = (f'<g class="sway" style="transform-origin:{x}px {y}px;animation-delay:{gecikme:.1f}s">'
         f'<rect x="{x - 3 * s:.1f}" y="{y - 26 * s:.1f}" width="{6 * s:.1f}" height="{26 * s:.1f}" rx="{2 * s:.1f}" fill="#7a5230"/>'
         f'<circle cx="{x:.1f}" cy="{y - 34 * s:.1f}" r="{17 * s:.1f}" fill="{renk}"/>'
         f'<circle cx="{x - 11 * s:.1f}" cy="{y - 26 * s:.1f}" r="{11 * s:.1f}" fill="{koyu}"/>'
         f'<circle cx="{x + 11 * s:.1f}" cy="{y - 27 * s:.1f}" r="{12 * s:.1f}" fill="{renk}"/>')
    if kar:
        p += (f'<path d="M{x - 15 * s:.1f},{y - 40 * s:.1f} q{15 * s:.1f},{-16 * s:.1f} {30 * s:.1f},0 '
              f'q{-15 * s:.1f},{-6 * s:.1f} {-30 * s:.1f},0z" fill="#ffffff" opacity=".9"/>')
    return p + "</g>"


def cam_agaci(x, y, s, gecikme=0.0, kar=False):
    p = (f'<g class="sway" style="transform-origin:{x}px {y}px;animation-delay:{gecikme:.1f}s">'
         f'<rect x="{x - 2.5 * s:.1f}" y="{y - 14 * s:.1f}" width="{5 * s:.1f}" height="{14 * s:.1f}" fill="#6b4a2b"/>'
         f'<polygon points="{x},{y - 62 * s:.1f} {x - 18 * s:.1f},{y - 14 * s:.1f} {x + 18 * s:.1f},{y - 14 * s:.1f}" fill="#1f6b3a"/>'
         f'<polygon points="{x},{y - 70 * s:.1f} {x - 13 * s:.1f},{y - 36 * s:.1f} {x + 13 * s:.1f},{y - 36 * s:.1f}" fill="#2e8b4e"/>')
    if kar:
        p += f'<polygon points="{x},{y - 70 * s:.1f} {x - 6 * s:.1f},{y - 54 * s:.1f} {x + 6 * s:.1f},{y - 54 * s:.1f}" fill="#fff"/>'
    return p + "</g>"


def palmiye(x, y, s, gecikme=0.0):
    yap = "".join(f'<path d="M{x},{y - 70 * s:.1f} q{dx * 0.5 * s:.1f},{-14 * s:.1f} {dx * s:.1f},{dy * s:.1f}" '
                  f'stroke="#2f8a3c" stroke-width="{5 * s:.1f}" fill="none" stroke-linecap="round"/>'
                  for dx, dy in ((-34, 6), (-26, -10), (30, 8), (24, -12), (-6, -18), (8, 14)))
    return (f'<g class="sway" style="transform-origin:{x}px {y}px;animation-delay:{gecikme:.1f}s">'
            f'<path d="M{x},{y} q{-6 * s:.1f},{-36 * s:.1f} 0,{-70 * s:.1f}" stroke="#9c6b3c" stroke-width="{6 * s:.1f}" fill="none"/>'
            f'{yap}<circle cx="{x}" cy="{y - 70 * s:.1f}" r="{3.4 * s:.1f}" fill="#7a5230"/></g>')


def _kus(gecikme, y, renk="#2b2b2b"):
    return (f'<g class="fly" style="animation-delay:{gecikme}s"><path d="M0,{y} q6,-6 12,0 q6,-6 12,0" '
            f'stroke="{renk}" stroke-width="2" fill="none"/></g>')


def _cicek(x, y, renk):
    return (f'<g><line x1="{x}" y1="{y}" x2="{x}" y2="{y - 9}" stroke="#3a7d2c" stroke-width="1.5"/>'
            f'<circle cx="{x}" cy="{y - 10}" r="3.2" fill="{renk}"/><circle cx="{x}" cy="{y - 10}" r="1.2" fill="#ffd54a"/></g>')


def kampus_arkaplan(W, H, zemin, gid, ms, gece=False, t=1.0, yb=False, ad="kampus"):
    """Gökyüzünden çimene kadar kampüs. zemin: çimenin başladığı y. Döner: SVG parçaları listesi."""
    p = []
    kis, yaz, sonb = ms == "kis", ms == "yaz", ms == "sonbahar"
    # gökyüzü
    if gece:
        ust, alt = "#0b1d3a", "#2c4a7a"
    else:
        canli = {"kis": ((120, 170, 215), (225, 236, 245)), "ilkbahar": ((110, 190, 235), (225, 244, 250)),
                 "yaz": ((70, 165, 235), (210, 238, 252)), "sonbahar": ((140, 175, 205), (240, 228, 210))}[ms]
        ust, alt = _mix((160, 165, 170), canli[0], t), _mix((200, 202, 205), canli[1], t)
    p.append(f'<defs><linearGradient id="gk{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ust}"/>'
             f'<stop offset="1" stop-color="{alt}"/></linearGradient>'
             f'<linearGradient id="gc{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{"#2a3d5e" if gece else "#9fd3ef"}"/>'
             f'<stop offset="1" stop-color="{"#1c2a44" if gece else "#4f8fbf"}"/></linearGradient>'
             f'<linearGradient id="gz{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="'
             f'{"#2f5a3a" if gece else _mix((150, 150, 150), {"kis": (122, 170, 120), "sonbahar": (150, 165, 95)}.get(ms, (112, 182, 92)), t)}"/>'
             f'<stop offset="1" stop-color="{"#22432b" if gece else _mix((130, 130, 130), (80, 150, 70), t)}"/></linearGradient>'
             f'<radialGradient id="gl{gid}"><stop offset="0" stop-color="#fff3b0" stop-opacity=".9"/>'
             f'<stop offset="1" stop-color="#fff3b0" stop-opacity="0"/></radialGradient></defs>')
    p.append(f'<rect width="{W}" height="{H}" fill="url(#gk{gid})"/>')
    # güneş / ay
    if gece:
        for i in range(30):
            x, y = (i * 97) % (W - 10) + 5, (i * 53) % int(zemin * 0.45) + 6
            p.append(f'<circle class="twk" style="animation-delay:{-(i % 7) * 0.4:.1f}s" cx="{x}" cy="{y}" r="{1 + (i % 3) * 0.5}" fill="#fff"/>')
        p.append(f'<circle cx="{W - 80}" cy="44" r="22" fill="#f4f1d0"/><circle cx="{W - 70}" cy="38" r="20" fill="#14284a"/>')
    elif t > 0.25:
        r = 30 if yaz else 22
        if yaz:
            p.append(f'<g class="rays" opacity=".45">' + "".join(
                f'<rect x="{W - 82}" y="{46 - 54}" width="4" height="22" rx="2" fill="#ffd54a" transform="rotate({a} {W - 80} 46)"/>'
                for a in range(0, 360, 30)) + '</g>')
        p.append(f'<circle cx="{W - 80}" cy="46" r="{r + 14}" fill="url(#gl{gid})"/>'
                 f'<circle cx="{W - 80}" cy="46" r="{r}" fill="{"#ffe082" if kis else "#ffd54a"}" opacity="{0.55 + 0.4 * t:.2f}"/>')
    # bulutlar
    if not gece:
        for i, (y, sc, d) in enumerate(((24, 0.9, 0), (58, 0.65, -21), (14, 0.5, -40))):
            p.append(f'<g class="cloud" style="animation-delay:{d}s;animation-duration:{60 + 10 * i}s"><g fill="#fff" '
                     f'opacity="{(0.95 if kis else 0.8) * (0.6 + 0.4 * t):.2f}" transform="translate(0 {y}) scale({sc})">'
                     '<ellipse cx="40" cy="14" rx="34" ry="13"/><ellipse cx="70" cy="8" rx="24" ry="14"/><ellipse cx="18" cy="10" rx="16" ry="10"/></g></g>')
    # Toros dağları (iki kat) + kar
    u = zemin - 0.42 * zemin  # dağların taban çizgisi
    uzak = "#3c5578" if gece else _mix((170, 175, 180), (128, 152, 178), t)
    yakin = "#2f4663" if gece else _mix((150, 155, 160), (104, 132, 150), t)
    p.append(f'<path d="M0,{u} L60,{u - 34} L110,{u - 18} L170,{u - 52} L230,{u - 26} L300,{u - 60} L360,{u - 30} '
             f'L430,{u - 48} L500,{u - 22} L560,{u - 44} L{W},{u - 20} L{W},{u + 30} L0,{u + 30}z" fill="{uzak}"/>')
    if kis:
        for px, py in ((170, u - 52), (300, u - 60), (430, u - 48), (60, u - 34), (560, u - 44)):
            p.append(f'<path d="M{px},{py} l-14,12 l6,-2 l8,5 l6,-6 l8,4z" fill="#ffffff" opacity=".95"/>')
    p.append(f'<path d="M0,{u + 8} q80,-30 160,-6 t170,-12 t160,4 t150,-10 V{u + 40} H0z" fill="{yakin}"/>')
    # deniz şeridi ve yelkenli
    dz = u + 22
    p.append(f'<rect y="{dz}" width="{W}" height="{zemin - dz}" fill="{"#1d3557" if gece else _mix((150, 160, 168), (78, 160, 210), t)}"/>')
    p.append("".join(f'<rect x="{(i * 71) % W}" y="{dz + 4 + (i % 3) * 5}" width="{18 + (i % 4) * 6}" height="1.6" rx=".8" fill="#fff" opacity=".45"/>'
                     for i in range(10)))
    if not gece:
        p.append(f'<g class="boat"><path d="M0,{dz + 9} h20 l-4,5 h-12z" fill="#fff"/><path d="M10,{dz + 9} v-16 l9,14z" fill="#f4f4f4"/>'
                 f'<path d="M10,{dz - 7} v16 l-7,-2z" fill="#ff8a65"/></g>')
    # binalar
    b0 = zemin
    duvar = "#3b4a63" if gece else _mix((141, 147, 154), (226, 220, 208), t)
    duvar2 = "#34425a" if gece else _mix((130, 136, 142), (205, 198, 186), t)
    pen = "#ffd66b" if gece else _mix((201, 211, 220), (150, 190, 215), t)
    # rektörlük + kule + bayrak
    p.append(f'<rect x="36" y="{b0 - 82}" width="138" height="82" rx="3" fill="{duvar}"/>'
             f'<rect x="30" y="{b0 - 88}" width="150" height="8" rx="2" fill="{duvar2}"/>'
             f'<rect x="91" y="{b0 - 132}" width="28" height="50" fill="{duvar2}"/><rect x="87" y="{b0 - 138}" width="36" height="7" rx="2" fill="{duvar}"/>'
             f'<circle cx="105" cy="{b0 - 114}" r="8" fill="#fff" stroke="#6b7280" stroke-width="1.5"/>'
             f'<path d="M105,{b0 - 114} v-5 M105,{b0 - 114} h4" stroke="#374151" stroke-width="1.4"/>'
             f'<line x1="105" y1="{b0 - 138}" x2="105" y2="{b0 - 162}" stroke="#6b7280" stroke-width="1.6"/>'
             f'<path class="flag" d="M105,{b0 - 162} h16 v10 h-16z" fill="#e30a17"/>'
             f'<circle cx="111" cy="{b0 - 157}" r="2.6" fill="#fff"/><circle cx="112" cy="{b0 - 157}" r="2.1" fill="#e30a17"/>'
             f'<rect x="96" y="{b0 - 26}" width="18" height="26" rx="2" fill="{"#1f2a3d" if gece else "#8b6b4a"}"/>')
    p.append("".join(f'<rect x="{x}" y="{y}" width="11" height="13" rx="1.5" fill="{pen}" '
                     f'opacity="{(0.95 if (x + y) % 3 else 0.3) if gece else 0.95}"/>'
                     for x in list(range(46, 90, 20)) + list(range(126, 170, 20)) for y in range(int(b0 - 72), int(b0 - 20), 24)))
    # kubbeli kütüphane
    p.append(f'<rect x="196" y="{b0 - 46}" width="96" height="46" rx="3" fill="{duvar}"/>'
             f'<path d="M214,{b0 - 46} a30,26 0 0 1 60,0z" fill="{"#4a6b8a" if gece else _mix((150, 160, 168), (96, 156, 186), t)}"/>'
             f'<rect x="240" y="{b0 - 30}" width="8" height="30" fill="{duvar2}"/>' +
             "".join(f'<rect x="{x}" y="{b0 - 36}" width="10" height="22" rx="5" fill="{pen}" opacity="{0.9 if gece else 0.95}"/>'
                     for x in (206, 222, 262, 278)))
    # cam cepheli fakülte
    p.append(f'<rect x="430" y="{b0 - 104}" width="162" height="104" rx="3" fill="url(#gc{gid})"/>'
             f'<rect x="424" y="{b0 - 110}" width="174" height="8" rx="2" fill="{duvar2}"/>' +
             "".join(f'<line x1="{x}" y1="{b0 - 102}" x2="{x}" y2="{b0}" stroke="{"#41587a" if gece else "#e8f4fb"}" stroke-width="1.4" opacity=".8"/>'
                     for x in range(448, 592, 18)) +
             "".join(f'<line x1="430" y1="{y}" x2="592" y2="{y}" stroke="{"#41587a" if gece else "#e8f4fb"}" stroke-width="1.2" opacity=".7"/>'
                     for y in range(int(b0 - 84), int(b0), 20)) +
             (f'<path d="M448,{b0 - 100} l40,0 l-60,96 l-0,-30z" fill="#fff" opacity=".18"/>' if not gece else
              "".join(f'<rect x="{x + 3}" y="{y + 3}" width="12" height="14" fill="#ffd66b" opacity=".85"/>'
                      for x in range(448, 590, 36) for y in range(int(b0 - 84), int(b0 - 10), 40))))
    if kis:  # çatılarda kar
        p.append(f'<rect x="30" y="{b0 - 91}" width="150" height="4" rx="2" fill="#fff"/><rect x="87" y="{b0 - 141}" width="36" height="4" rx="2" fill="#fff"/>'
                 f'<rect x="424" y="{b0 - 113}" width="174" height="4" rx="2" fill="#fff"/><path d="M214,{b0 - 46} a30,26 0 0 1 60,0 a30,20 0 0 0 -60,0z" fill="#fff" opacity=".9"/>')
    if yb:  # yılbaşı ışıkları
        renk = ["#ff5252", "#ffd54a", "#69f0ae", "#40c4ff", "#ff80ab"]
        p.append(f'<path d="M30,{b0 - 80} q75,14 150,0" stroke="#5b5b5b" stroke-width="1" fill="none"/>' +
                 "".join(f'<circle class="bulb" style="animation-delay:{-(i % 3) * 0.4:.1f}s" cx="{36 + i * 12}" '
                         f'cy="{b0 - 80 + 7 * (1 - ((36 + i * 12 - 105) / 75) ** 2):.1f}" r="2.6" fill="{renk[i % 5]}"/>' for i in range(13)))
    # çimen, yol, kutu seti, direkler, palmiyeler
    p.append(f'<rect y="{zemin}" width="{W}" height="{H - zemin}" fill="url(#gz{gid})"/>')
    yol = "#5b6170" if gece else _mix((175, 175, 175), (222, 208, 180), t)
    p.append(f'<path d="M300,{zemin} C300,{zemin + 30} 360,{zemin + 40} 352,{H} L420,{H} C430,{zemin + 40} 340,{zemin + 30} 336,{zemin}z" fill="{yol}"/>')
    if kis:
        p.append("".join(f'<ellipse cx="{x}" cy="{zemin + 6 + (i % 3) * 18}" rx="{18 + (i % 2) * 10}" ry="3" fill="#fff" opacity=".55"/>'
                         for i, x in enumerate(range(30, W, 70))))
    kutular = [("#F2C200", "♻"), ("#1E5AA8", ""), ("#2E8B3E", ""), ("#B8BCC2", ""), ("#4A4D52", "")]
    kx, ky = 372, zemin + 14
    p.append("".join(f'<g><rect x="{kx + i * 13}" y="{ky}" width="11" height="15" rx="2" fill="{c}"/>'
                     f'<rect x="{kx + i * 13 - 1}" y="{ky - 2}" width="13" height="3" rx="1" fill="{c}" opacity=".8"/></g>'
                     for i, (c, _) in enumerate(kutular)))
    for lx in (300, 352):
        p.append(f'<g><line x1="{lx - 18}" y1="{zemin + 2}" x2="{lx - 18}" y2="{zemin - 30}" stroke="#4b5563" stroke-width="2"/>'
                 f'<rect x="{lx - 23}" y="{zemin - 34}" width="10" height="5" rx="2" fill="#4b5563"/>' +
                 (f'<circle class="glow" cx="{lx - 18}" cy="{zemin - 28}" r="14" fill="url(#gl{gid})"/>' if gece else "") + '</g>')
    p.append(palmiye(16, zemin + 4, 0.95) + palmiye(W - 18, zemin + 4, 1.0, 0.8) + palmiye(404, zemin - 2, 0.7, 1.6))
    return p


def hava(W, H, ms, gece=False, yogun=1.0):
    """Mevsim efekti: kar, çiçek yaprakları ya da sonbahar yaprakları; yazın kelebekler."""
    p = []
    if ms == "kis":
        for i in range(int(34 * yogun)):
            x = (i * 53) % W
            p.append(f'<circle class="snow" style="animation-duration:{7 + (i % 5) * 1.6:.1f}s;animation-delay:{-(i * 0.9) % 9:.1f}s" '
                     f'cx="{x}" cy="0" r="{1.4 + (i % 3) * 0.7:.1f}" fill="#fff" opacity=".9"/>')
    elif ms == "sonbahar":
        for i in range(int(14 * yogun)):
            x, y = (i * 47) % W, 40 + (i * 31) % int(H * 0.6)
            p.append(f'<ellipse class="leaf" style="animation-delay:{-i * 0.9:.1f}s;animation-duration:{7 + i % 4}s" cx="{x}" cy="{y}" '
                     f'rx="4" ry="2.2" fill="{["#e0892f", "#c2561f", "#f2b33d"][i % 3]}"/>')
    elif ms == "ilkbahar" and not gece:
        for i in range(int(10 * yogun)):
            x, y = (i * 61) % W, 30 + (i * 37) % int(H * 0.6)
            p.append(f'<ellipse class="leaf" style="animation-delay:{-i * 1.1:.1f}s;animation-duration:{8 + i % 4}s" cx="{x}" cy="{y}" '
                     f'rx="3.4" ry="2" fill="#f8bbd0"/>')
    if ms in ("ilkbahar", "yaz") and not gece:
        for i in range(3):
            x, y = 90 + i * 170, H * 0.62 - i * 14
            p.append(f'<g class="bfly" style="animation-delay:{-i * 4}s"><g class="flap"><path d="M{x:.0f},{y:.0f} c-8,-9 -14,-2 -8,4 '
                     f'c-6,4 2,10 8,2 c6,8 14,2 8,-2 c6,-6 0,-13 -8,-4z" fill="{["#ff8a65", "#ba68c8", "#4fc3f7"][i]}"/></g></g>')
    return p


def sahne(tema: str, seviye_no: int, oran: float = 0.0, etiket: str = "", ms: str | None = None, yb: bool | None = None) -> str:
    """Seviyeye göre büyüyen kişisel sahne. seviye_no 0..6. ms ve yb verilmezse tarihten seçilir."""
    ms = ms or mevsim()
    yb = yilbasi() if yb is None else yb
    L = seviye_no
    W, H = 640, 300
    gid = f"{tema}{L}{ms}"
    t = min(1.0, 0.35 + (L + oran) / 6 * 0.65)  # 0 gri -> 1 canlı (kampüs hep tanınır kalsın)
    p = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{etiket}" '
         'style="width:100%;height:auto;border-radius:20px;display:block">', CSS]
    renk, koyu = YAPRAK[ms]
    kar = ms == "kis"
    if tema == "deniz":
        p.append(f'<defs><linearGradient id="g{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_mix((170, 175, 180), (120, 200, 240), t)}"/>'
                 f'<stop offset="1" stop-color="{_mix((205, 208, 210), (215, 240, 250), t)}"/></linearGradient></defs>'
                 f'<rect width="{W}" height="{H}" fill="url(#g{gid})"/>'
                 f'<path d="M0,120 L80,92 L150,108 L230,80 L320,104 L400,86 L480,102 L560,84 L640,100 V122 H0z" fill="{_mix((160, 165, 170), (120, 148, 172), t)}"/>')
        if kar:
            p.append("".join(f'<path d="M{x},{y} l-10,9 l6,-1 l5,3 l5,-4 l6,2z" fill="#fff"/>' for x, y in ((230, 80), (400, 86), (560, 84), (80, 92))))
        p.append(f'<rect y="120" width="{W}" height="120" fill="{_mix((95, 110, 120), (30, 140, 200), t)}"/>')
        p.append(f'<path d="M-20,120 q20,-8 40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 t40,0 v8 h-700z" '
                 f'fill="{_mix((140, 150, 158), (120, 200, 235), t)}"/>')
        p.append(f'<path d="M0,240 q160,-25 320,-8 t320,-6 V{H} H0z" fill="{_mix((175, 165, 150), (240, 220, 170), t)}"/>')
        for i in range(max(0, 6 - L)):  # kıyıdaki çöpler azalır
            x = 60 + i * 95
            p.append(f'<rect x="{x}" y="{252 + (i % 2) * 10}" width="16" height="8" rx="2" fill="#9aa0a6" transform="rotate({(i * 37) % 40 - 20} {x} 256)"/>')
        for i in range(min(L - 1, 5) if L >= 2 else 0):
            x = 70 + i * 120
            p.append(f'<g class="grow"><path d="M{x},238 c-8,-20 -2,-30 0,-42 c2,12 10,20 0,42" fill="#ff7f6e"/>'
                     f'<path d="M{x + 14},238 c-6,-14 0,-22 2,-30 c2,9 6,16 -2,30" fill="#ffb36b"/></g>')
        for i in range(min(L, 5)):
            y = 150 + (i % 3) * 25
            p.append(f'<g class="fly" style="animation-delay:{-i * 2.1:.1f}s;animation-duration:10s"><ellipse cx="0" cy="{y}" rx="12" ry="6" '
                     f'fill="{["#ffcc4d", "#ff8a65", "#4fc3f7", "#ba68c8", "#81c784"][i]}"/><polygon points="-12,{y} -20,{y - 6} -20,{y + 6}" fill="#f4a63a"/></g>')
        if L >= 6:
            p.append('<g class="fly" style="animation-delay:-4s;animation-duration:18s"><ellipse cx="0" cy="200" rx="22" ry="13" fill="#5d8a4e"/>'
                     '<circle cx="24" cy="198" r="6" fill="#6f9a5c"/></g>')
        p += hava(W, H, ms, yogun=0.7)
        p.append("</svg>")
        return "".join(p)

    gece, bahar, orman = tema == "gece", tema == "bahar", tema == "orman"
    if bahar:
        renk, koyu = "#f48fb1", "#e06c97"
    zemin = 212
    if orman:
        p.append(f'<defs><linearGradient id="g{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{_mix((160, 165, 170), (110, 190, 235), t)}"/>'
                 f'<stop offset="1" stop-color="{_mix((200, 202, 205), (220, 240, 250), t)}"/></linearGradient></defs>'
                 f'<rect width="{W}" height="{H}" fill="url(#g{gid})"/>'
                 f'<path d="M0,150 L70,110 L140,135 L220,95 L300,128 L380,100 L460,130 L540,98 L640,126 V200 H0z" fill="{_mix((160, 165, 170), (118, 142, 166), t)}"/>')
        if kar:
            p.append("".join(f'<path d="M{x},{y} l-12,10 l6,-1 l6,4 l6,-5 l6,2z" fill="#fff"/>' for x, y in ((70, 110), (220, 95), (380, 100), (540, 98))))
        p.append(f'<path d="M0,190 q120,-70 240,-20 t240,-30 t200,10 V230 H0z" fill="{_mix((150, 155, 150), (120, 170, 120), t)}"/>'
                 f'<rect y="215" width="{W}" height="{H - 215}" fill="{_mix((150, 150, 150), (110, 180, 90), t)}"/>')
        if t > 0.4:
            p.append(f'<circle cx="560" cy="58" r="24" fill="#ffd54a" opacity="{0.5 + 0.4 * t:.2f}"/>')
    else:
        p += kampus_arkaplan(W, H, zemin, gid, "ilkbahar" if bahar else ms, gece=gece, t=t, yb=yb and not bahar)
    # oyuncunun ağacı
    cx, cy = (320, 266) if orman else (232, 268)
    if L == 0:
        p.append(f'<g class="grow"><ellipse cx="{cx}" cy="{cy}" rx="22" ry="7" fill="#6b4a2b"/><ellipse cx="{cx}" cy="{cy - 5}" rx="6" ry="4" fill="#a0703f"/></g>')
    elif L == 1:
        p.append(f'<g class="grow sway" style="transform-origin:{cx}px {cy}px"><ellipse cx="{cx}" cy="{cy}" rx="22" ry="7" fill="#6b4a2b"/>'
                 f'<path d="M{cx},{cy} v-22" stroke="#3a8d2c" stroke-width="3"/><ellipse cx="{cx - 8}" cy="{cy - 22}" rx="8" ry="4" fill="#4caf50"/>'
                 f'<ellipse cx="{cx + 8}" cy="{cy - 26}" rx="8" ry="4" fill="#66bb6a"/></g>')
    else:
        boy = {2: 0.75, 3: 1.2, 4: 1.3, 5: 1.4, 6: 1.5}[L]
        p.append('<g class="grow">' + agac(cx, cy, boy, renk, koyu, kar=kar and not bahar) + '</g>')
    diger = []
    if L >= 4:
        diger += [(cx - 110, 262, 0.85), (cx + 125, 270, 0.95)]
    if L >= 5:
        diger += [(cx - 185, 288, 1.0), (cx + 230, 290, 1.0), (cx + 60, 294, 0.75)]
    if L >= 6:
        diger += [(cx - 50, 298, 0.7), (cx + 330, 292, 0.85), (60, 296, 0.8)]
    for i, (x, y, s) in enumerate(diger):
        if 0 < x < W:
            p.append('<g class="grow">' + (cam_agaci(x, y, s, i * 0.4, kar) if orman else agac(x, y, s, renk, koyu, i * 0.4, kar and not bahar)) + '</g>')
    if L >= 3 and not (ms == "kis" and not bahar):
        for i in range(4 + 3 * (L - 3)):
            x = 30 + (i * 83) % 600
            p.append(_cicek(x, 296 - (i % 3) * 8, ["#ff6f91", "#ffd54a", "#b39ddb", "#ffffff"][i % 4]))
    if gece:
        for i in range(2 + 2 * L):
            x, y = 40 + (i * 71) % 560, 222 + (i * 29) % 70
            p.append(f'<circle class="ff" style="animation-delay:{-i * 0.7:.1f}s" cx="{x}" cy="{y}" r="2.2" fill="#fff59d"/>')
    elif L >= 4:
        for i in range(L - 3):
            p.append(_kus(-i * 3.5, 50 + i * 16))
    if L >= 6 and orman:
        p.append('<g><ellipse cx="470" cy="280" rx="16" ry="9" fill="#a0703f"/><circle cx="486" cy="270" r="6" fill="#a0703f"/>'
                 '<path d="M486,264 l4,-10 M490,266 l6,-8" stroke="#6b4a2b" stroke-width="2"/></g>')
    p += hava(W, H, "ilkbahar" if bahar else ms, gece, yogun=1.0)
    p.append("</svg>")
    return "".join(p)


def topluluk_sahnesi(toplam_atik: int, etiket: str = "", ms: str | None = None, yb: bool | None = None) -> str:
    """Ortak orman: her 10 atık bir ağaç (en fazla 48); kalan atıklar fidan olarak görünür. En yeni ağaç büyüyerek gelir."""
    ms = ms or mevsim()
    yb = yilbasi() if yb is None else yb
    n, kalan = min(48, toplam_atik // 10), toplam_atik % 10
    W, H, zemin = 640, 250, 172
    gid = f"top{ms}"
    p = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{etiket}" '
         'style="width:100%;height:auto;border-radius:20px;display:block">', CSS]
    p += kampus_arkaplan(W, H, zemin, gid, ms, t=1.0, yb=yb)
    renk, koyu = YAPRAK[ms]
    kar = ms == "kis"
    yerler = []
    for i in range(48):
        sira = i // 16
        x = 24 + (i % 16) * 39 + (sira % 2) * 19
        yerler.append((x, zemin + 30 + sira * 22, 0.5 + 0.1 * sira))
    dikili = yerler[:n]
    for i, (x, y, s) in enumerate(sorted(dikili, key=lambda q: q[1])):
        a = agac(x, y, s, renk, koyu, (i % 7) * 0.5, kar)
        p.append(f'<g class="yeni">{a}</g>' if (x, y, s) == dikili[-1] else a)
    if n < 48:
        for j in range(kalan):  # sıradaki ağaca doğru fidanlar
            x = 40 + j * 60
            p.append(f'<g class="sway" style="transform-origin:{x}px {H - 6}px"><path d="M{x},{H - 6} v-12" stroke="#3a8d2c" stroke-width="2.5"/>'
                     f'<ellipse cx="{x - 5}" cy="{H - 18}" rx="5" ry="2.6" fill="#4caf50"/><ellipse cx="{x + 5}" cy="{H - 21}" rx="5" ry="2.6" fill="#66bb6a"/></g>')
    if n >= 5:
        p.append(_kus(-2, 30) + _kus(-9, 46))
    p += hava(W, H, ms, yogun=0.8)
    p.append("</svg>")
    return "".join(p)
