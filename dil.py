"""Ayrıştır – dil seçimi (Türkçe / English).

Metinler kodda Türkçe yazılır ve t() ile sarılır; İngilizce karşılıkları ceviri_en.py içindeki EN sözlüğündedir.
Değişkenli metinler format alanlarıyla yazılır: t("{n} atık attın", n=5).
Sözlükte karşılığı olmayan metin Türkçe kalır ve EKSIK kümesine eklenir (testler bunu denetler).
"""
from __future__ import annotations

from ceviri_en import EN

DILLER = {"tr": "TR", "en": "EN"}
EKSIK: set[str] = set()


def aktif() -> str:
    try:
        import streamlit as st

        return st.session_state.get("dil", "tr")
    except Exception:
        return "tr"


def t(metin: str, **alan) -> str:
    if aktif() == "en":
        k = EN.get(metin)
        if k is None:
            EKSIK.add(metin)
            k = metin
        metin = k
    return metin.format(**alan) if alan else metin


def sayi(x: float, ondalik: int = 1) -> str:
    """Türkçede ondalık virgül (79,6), İngilizcede nokta (79.6)."""
    s = f"{x:.{ondalik}f}"
    return s if aktif() == "en" else s.replace(".", ",")


def yuzde(x: float, ondalik: int = 1) -> str:
    """Türkçede %79,6, İngilizcede 79.6%."""
    return f"{sayi(x, ondalik)}%" if aktif() == "en" else f"%{sayi(x, ondalik)}"
