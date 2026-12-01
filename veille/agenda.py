"""Génère docs/index.html : ta page agenda, publiée gratuitement par GitHub Pages."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

SORTIE = Path(__file__).resolve().parent.parent / "docs" / "index.html"
GABARIT = Path(__file__).resolve().parent / "agenda_gabarit.html"


def generer(etat: dict, sortie: Path = SORTIE) -> Path:
    evenements = [
        {k: ev.get(k) for k in ("url", "titre", "date", "fin", "lieu", "image", "asso", "detection", "detecte_le")}
        for ev in etat["evenements"]
    ]
    contenu = {
        "evenements": evenements,
        "assos": sorted({s["nom"] for s in etat["sources"]} | {ev["asso"] for ev in evenements}),
    }
    # On ne réécrit la page que si son contenu a changé : sinon GitHub ferait un commit toutes les 10 min.
    empreinte = hashlib.sha1(json.dumps(contenu, sort_keys=True).encode()).hexdigest()[:12]
    if sortie.exists() and f"<!--{empreinte}-->" in sortie.read_text(encoding="utf-8"):
        return sortie

    donnees = {**contenu, "maj": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    # "</" est échappé pour qu'un titre bizarre ne puisse pas casser la balise <script>
    json_sur = json.dumps(donnees, ensure_ascii=False).replace("</", "<\\/")
    page = GABARIT.read_text(encoding="utf-8").replace("/*__DONNEES__*/null", json_sur)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(page + f"<!--{empreinte}-->\n", encoding="utf-8")
    return sortie
