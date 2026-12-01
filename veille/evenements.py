"""Lire la page d'une billetterie pour en tirer le titre, la date et le lieu de la soirée."""
import html
import json
import re
from datetime import datetime

from .liens import telecharger

MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}


def _meta(page: str, nom: str) -> str | None:
    m = re.search(rf'<meta[^>]+(?:property|name)="{nom}"[^>]+content="([^"]*)"', page, re.I) or \
        re.search(rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{nom}"', page, re.I)
    return html.unescape(m.group(1)).strip() if m else None


def _json_ld_events(page: str):
    """Les sites de billetterie décrivent souvent l'événement au format schema.org (JSON-LD)."""
    for bloc in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try:
            data = json.loads(bloc)
        except json.JSONDecodeError:
            continue
        pile = data if isinstance(data, list) else [data]
        while pile:
            obj = pile.pop()
            if isinstance(obj, dict):
                t = obj.get("@type")
                types = t if isinstance(t, list) else [t]
                if any(isinstance(x, str) and x.endswith("Event") for x in types):
                    yield obj
                pile += [v for v in obj.values() if isinstance(v, (dict, list))]
            elif isinstance(obj, list):
                pile += obj


def date_dans_texte(texte: str) -> str | None:
    """Cherche une date du type 'samedi 14 décembre 2026' ou '14/12/2026' dans un texte."""
    t = texte.lower()
    m = re.search(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(MOIS) + r")\s+(20\d\d)", t)
    if m:
        return f"{m.group(3)}-{MOIS[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", t)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def analyser_page_evenement(page: str) -> dict:
    """Extrait {titre, date, fin, lieu, image} d'une page de billetterie (champs à None si absents)."""
    info = {"titre": None, "date": None, "fin": None, "lieu": None, "image": None, "description": None}

    for ev in _json_ld_events(page):
        info["titre"] = info["titre"] or ev.get("name")
        info["description"] = info["description"] or ev.get("description")
        info["date"] = info["date"] or ev.get("startDate")
        info["fin"] = info["fin"] or ev.get("endDate")
        lieu = ev.get("location")
        if isinstance(lieu, dict):
            info["lieu"] = info["lieu"] or lieu.get("name")
        img = ev.get("image")
        info["image"] = info["image"] or (img[0] if isinstance(img, list) and img else img if isinstance(img, str) else None)

    info["titre"] = info["titre"] or _meta(page, "og:title")
    if not info["titre"]:
        m = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
        info["titre"] = html.unescape(m.group(1)).strip() if m else None
    info["image"] = info["image"] or _meta(page, "og:image")
    info["description"] = info["description"] or _meta(page, "og:description") or _meta(page, "description")

    if not info["date"]:
        texte = " ".join(filter(None, [info["titre"], _meta(page, "og:description"), _meta(page, "description")]))
        info["date"] = date_dans_texte(texte)
    if not info["date"]:  # dernier recours : le texte visible de la page
        visible = re.sub(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", page, flags=re.S | re.I)
        info["date"] = date_dans_texte(html.unescape(visible)[:20000])

    if info["date"]:
        info["date"] = _normaliser_date(info["date"])
    if info["fin"]:
        info["fin"] = _normaliser_date(info["fin"])
    return info


def _normaliser_date(valeur: str) -> str | None:
    """Garde 'AAAA-MM-JJ' ou 'AAAA-MM-JJTHH:MM' (sans fuseau, heure locale de l'événement)."""
    valeur = str(valeur).strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?", valeur)
    if not m:
        return None
    try:
        datetime.strptime(m.group(1), "%Y-%m-%d")
    except ValueError:
        return None
    return m.group(1) + (f"T{m.group(2)}" if m.group(2) and m.group(2) != "00:00" else "")


def details_evenement(url: str) -> dict:
    try:
        return analyser_page_evenement(telecharger(url))
    except Exception as e:  # la billetterie est injoignable : on garde quand même le lien
        print(f"  ! impossible de lire {url} : {e}")
        return {"titre": None, "date": None, "fin": None, "lieu": None, "image": None, "description": None,
                "illisible": True}
