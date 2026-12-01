# Contexte pour Claude Code

Projet étudiant : détecter les nouvelles billetteries de soirées d'assos (UTT, Troyes) à partir de leurs pages « lien en bio »,
notifier via Telegram, et publier une page agenda statique (GitHub Pages, dossier `docs/`).

## Règles
- Python 3.12, **bibliothèque standard uniquement** (pas de pip) : urllib, json, re, html.parser.
- Code, commentaires et messages en **français**.
- Pas d'IA ni d'appel à un LLM dans la détection : règles simples (domaines + mots-clés) dans `veille/liens.py`.
- Ne jamais scraper Instagram.
- Seules les **soirées** comptent (`est_soiree()` : barge, moulin, cave, soirée, gala, party). Pas les sorties sportives ni les adhésions.
- Toute nouvelle règle de détection = un test dans `tests/test_veille.py`. Lancer `python -m pytest` avant de committer.

## Architecture
- `main.py` : un passage (Telegram → veille → sauvegarde → page agenda). Lancé par `.github/workflows/veille.yml` toutes les 10 min.
- `veille/liens.py` : téléchargement, extraction des liens d'une page, `classer()` (billetterie / mot-clé / rien).
- `veille/evenements.py` : titre/date/lieu depuis la page de billetterie (JSON-LD, og:title, date dans le texte).
- `veille/coeur.py` : logique de veille + commandes du bot.
- `veille/agenda.py` + `agenda_gabarit.html` : génère `docs/index.html` (données JSON embarquées).
- `data/etat.json` : sources, liens déjà vus, événements, offset Telegram. Commité par le workflow.

## Idées pour la suite
- Lire la vraie API HelloAsso v5 (`/organizations/{slug}/forms?formTypes=Event`) au lieu de la page publique.
- Export `.ics` optionnel, rappel Telegram la veille de l'ouverture des ventes.
