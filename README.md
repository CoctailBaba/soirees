# 🎟 Soirées : ne plus jamais rater une billetterie

Surveille les pages « lien en bio » (Linktree, Taplink, page HelloAsso…) des assos que tu suis.
Dès qu'un lien de billetterie apparaît, tu reçois une notification Telegram et la soirée s'ajoute à ta page agenda.

- **Pas d'IA, pas de serveur** : un script Python lancé toutes les 10 min par GitHub Actions (gratuit).
- **Pas d'Instagram** : on surveille ce qu'il y a *au bout* du lien en bio.
- **Tout est automatique** : tu n'as rien à demander. Dès qu'une soirée apparaît, la notif arrive toute seule (1 à 20 min de délai).
- **Uniquement les soirées** : un lien n'est gardé que si son bouton, son titre, sa description ou son lieu contient
  *barge, moulin, cave, soirée, gala* ou *party*. Les sorties ski, tournois, adhésions… sont ignorés.
- **Billetteries reconnues** : HelloAsso, Billetweb, tickets.uttnetgroup.fr, Weezevent, Shotgun, Yurplan, Eventbrite.

## Installation (≈ 15 min)

### 1. Créer le bot Telegram
1. Dans Telegram, écris à **@BotFather** → `/newbot` → choisis un nom. Il te donne un **token** (`123456:ABC...`).
2. Écris n'importe quel message à ton nouveau bot.
3. Ouvre `https://api.telegram.org/bot<TOKEN>/getUpdates` dans ton navigateur : repère `"chat":{"id": 123456789` → c'est ton **chat id**.

### 2. Mettre le projet sur GitHub
1. Crée un dépôt **public** sur GitHub (public = GitHub Actions et GitHub Pages illimités et gratuits ; tes secrets restent secrets).
2. Envoie ce dossier dessus :
   ```bash
   git init && git add . && git commit -m "Premier commit"
   git branch -M main
   git remote add origin https://github.com/<toi>/soirees.git
   git push -u origin main
   ```
3. Dans le dépôt : **Settings → Secrets and variables → Actions → New repository secret**
   - `TELEGRAM_TOKEN` = le token du bot
   - `TELEGRAM_CHAT_ID` = ton chat id
4. **Settings → Pages** → Source : *Deploy from a branch* → branche `main`, dossier `/docs`.
5. **Actions** → « Veille des soirées » → **Run workflow** pour le premier passage.

Ton agenda est en ligne sur `https://<toi>.github.io/soirees/`.
Sur ton téléphone : ouvre-le puis « Ajouter à l'écran d'accueil » : il s'ouvre comme une appli.

## Utiliser le bot

| Tu envoies… | Le bot… |
|---|---|
| `https://linktr.ee/une-asso` | surveille cette page (réponse en ≤ 10 min) |
| un lien HelloAsso vu en story | l'ajoute à l'agenda **et** surveille toute la page HelloAsso de l'asso |
| un lien Billetweb vu en story | l'ajoute à l'agenda |
| `/liste` · `/suppr 2` | pages surveillées · arrêter d'en surveiller une |
| `/agenda` · `/date 3 14/12 21h` · `/retirer 3` | prochaines soirées · corriger une date · enlever une soirée |

Le bot ne sert qu'à **ajouter** des choses. Les notifications de nouvelles soirées arrivent sans que tu fasses rien.

Astuce : dans une story, appui long sur le lien → « Copier », puis colle-le au bot.

## En local
```bash
python -m pytest          # les tests (hors ligne)
python main.py --sans-telegram   # un passage, les messages s'affichent dans le terminal
```

## Limites connues
- Le bot répond à tes messages au prochain passage (≤ 10-20 min), pas instantanément : il n'y a pas de serveur allumé en permanence.
- Une soirée dont ni le titre ni la description ne contient un des mots-clés passera à travers : envoie son lien au bot, et ajoute le mot manquant dans `RE_SOIREE` (`veille/liens.py`).
- Un lien publié **uniquement** en story, sans jamais apparaître sur une page, n'est pas détectable : renvoie-le au bot.
- Si une billetterie ne publie pas sa date de façon lisible, la soirée arrive en « date à confirmer » → `/date`.
- **HelloAsso bloque les robots** (protection Cloudflare, erreur 403) : une page d'asso HelloAsso ne peut pas être surveillée directement. Un lien HelloAsso trouvé sur un Linktree/Taplink est quand même détecté grâce au texte du bouton ou à l'adresse (`…/evenements/barge-…`), mais sans date : utilise `/date`. Solution durable : l'API officielle HelloAsso v5.
- Taplink construit sa page en JavaScript : l'extraction est prévue pour, mais à vérifier sur la vraie page au premier passage.
