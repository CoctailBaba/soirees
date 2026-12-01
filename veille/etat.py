"""Lecture / écriture de data/etat.json : la mémoire du projet entre deux exécutions."""
import json
from pathlib import Path

FICHIER = Path(__file__).resolve().parent.parent / "data" / "etat.json"

VIDE = {"sources": [], "liens_vus": {}, "evenements": [], "telegram_offset": 0}


def charger(chemin: Path = FICHIER) -> dict:
    if not chemin.exists():
        return json.loads(json.dumps(VIDE))
    etat = json.loads(chemin.read_text(encoding="utf-8"))
    for k, v in VIDE.items():
        etat.setdefault(k, json.loads(json.dumps(v)))
    return etat


def sauvegarder(etat: dict, chemin: Path = FICHIER):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(etat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
