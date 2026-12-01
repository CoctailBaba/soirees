"""Un passage complet. Lancé toutes les 10 minutes par GitHub Actions (ou à la main : python main.py).

1. lit les messages que tu as envoyés au bot Telegram (ajout d'asso, commandes)
2. relit chaque page surveillée et repère les nouveaux liens de soirée
3. t'envoie une notification pour chaque nouvelle soirée
4. régénère la page agenda (docs/index.html)
"""
import os
import sys

from veille import agenda, etat as E
from veille.coeur import traiter_telegram, veille
from veille.telegram import Telegram


def main():
    etat = E.charger()
    bot = Telegram()
    url_agenda = os.environ.get("AGENDA_URL", "")

    if "--sans-telegram" not in sys.argv:
        traiter_telegram(etat, bot, url_agenda=url_agenda)
    veille(etat, bot)

    E.sauvegarder(etat)
    agenda.generer(etat)
    print(f"Terminé : {len(etat['sources'])} pages surveillées, {len(etat['evenements'])} soirées dans l'agenda.")


if __name__ == "__main__":
    main()
