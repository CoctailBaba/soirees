"""La logique principale : surveiller les sources, gérer les événements, répondre au bot."""
import html
import re
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

from . import liens as L
from .evenements import details_evenement

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
ECHECS_AVANT_ALERTE = 3


def maintenant() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def date_fr(valeur: str | None) -> str:
    if not valeur:
        return "date à confirmer"
    d = datetime.fromisoformat(valeur)
    texte = f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year}"
    if "T" in valeur:
        texte += f" à {d.hour}h{d.minute:02d}" if d.minute else f" à {d.hour}h"
    return texte


def e(t) -> str:
    return html.escape(str(t or ""))


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
def nom_depuis_url(url: str) -> str:
    p = urlsplit(url)
    h = L.hote(url)
    morceaux = [m for m in p.path.split("/") if m]
    if h in ("linktr.ee", "taplink.cc", "beacons.ai", "lnk.bio") and morceaux:
        return morceaux[0]
    if h.endswith((".taplink.ws", ".taplink.cc", ".carrd.co")):
        return h.split(".")[0]
    if h == "helloasso.com" and len(morceaux) >= 2 and morceaux[0] == "associations":
        return morceaux[1]
    if h == "google.com" and morceaux[:1] == ["alerts"]:
        return "Google Alertes"
    return h


def titre_depuis_url(url: str) -> str:
    """Titre de secours : '.../evenements/barge-surfutt-1' -> 'Barge surfutt 1'."""
    morceaux = [m for m in urlsplit(url).path.split("/") if m]
    if not morceaux:
        return nom_depuis_url(url)
    return " ".join(re.split(r"[-_]+", morceaux[-1])).strip().capitalize() or nom_depuis_url(url)


def url_orga_helloasso(url: str) -> str | None:
    """https://www.helloasso.com/associations/bde-x/evenements/soiree -> page de l'asso bde-x."""
    m = re.search(r"helloasso\.com/associations/([^/?#]+)", url)
    return f"https://www.helloasso.com/associations/{m.group(1)}" if m else None


def ajouter_source(etat: dict, url: str, nom: str | None = None) -> tuple[bool, dict]:
    url = L.nettoyer(url)
    for s in etat["sources"]:
        if L.cle(s["url"]) == L.cle(url):
            return False, s
    source = {"nom": nom or nom_depuis_url(url), "url": url, "ajoutee_le": maintenant(), "echecs": 0}
    etat["sources"].append(source)
    return True, source


# --------------------------------------------------------------------------- #
# Événements
# --------------------------------------------------------------------------- #
def trouver_evenement(etat: dict, url: str) -> dict | None:
    k = L.cle(url)
    return next((ev for ev in etat["evenements"] if L.cle(ev["url"]) == k), None)


def ajouter_evenement(etat: dict, url: str, asso: str, texte_bouton: str = "",
                      detection: str = "billetterie", lire_page=details_evenement,
                      soirees_seulement: bool = False) -> tuple[bool | None, dict | None]:
    """Ajoute l'événement à l'agenda. Avec soirees_seulement=True, il n'est gardé que si
    le bouton, l'adresse du lien, le titre, la description ou le lieu parle de soirée / Barge / Moulin / Cave.

    Retourne (True, ev) si ajouté, (False, ev_existant ou None) si déjà là ou pas une soirée,
    et (None, None) si on ne peut pas trancher (page illisible et aucun mot-clé) : à réessayer plus tard."""
    existant = trouver_evenement(etat, url)
    if existant:
        return False, existant
    info = lire_page(url)
    if soirees_seulement and not L.est_soiree(texte_bouton, L.mots_de_l_url(url), info.get("titre"),
                                              info.get("description"), info.get("lieu")):
        if info.get("illisible"):
            print(f"  · page illisible, on réessaiera au prochain passage : {url}")
            return None, None
        print(f"  · ignoré (pas une soirée) : {info.get('titre') or url}")
        return False, None
    ev = {
        "url": L.nettoyer(url),
        "titre": info.get("titre") or texte_bouton or titre_depuis_url(url),
        "bouton": texte_bouton,
        "date": info.get("date"),
        "fin": info.get("fin"),
        "lieu": info.get("lieu"),
        "image": info.get("image"),
        "asso": asso,
        "detection": detection,  # 'billetterie', 'mot_cle' ou 'telegram'
        "detecte_le": maintenant(),
    }
    etat["evenements"].append(ev)
    return True, ev


def a_venir(etat: dict) -> list[dict]:
    """Événements à venir (ou sans date), triés : datés d'abord, puis 'à confirmer'."""
    auj = date.today().isoformat()
    futurs = [ev for ev in etat["evenements"] if not ev.get("date") or (ev.get("fin") or ev["date"])[:10] >= auj]
    return sorted(futurs, key=lambda ev: (ev.get("date") is None, ev.get("date") or "", ev["detecte_le"]))


def message_evenement(ev: dict, entete: str = "🎉 <b>Nouvelle soirée</b>") -> str:
    lignes = [f"{entete} — {e(ev['asso'])}", f"<b>{e(ev['titre'])}</b>", f"📅 {date_fr(ev.get('date'))}"]
    if ev.get("lieu"):
        lignes.append(f"📍 {e(ev['lieu'])}")
    lignes.append(f'🎟 <a href="{e(ev["url"])}">Prendre ma place</a>')
    if ev.get("detection") == "mot_cle":
        lignes.append("<i>(repéré grâce au texte du bouton, à vérifier)</i>")
    return "\n".join(lignes)


# --------------------------------------------------------------------------- #
# La veille : un passage sur toutes les sources
# --------------------------------------------------------------------------- #
def verifier_source(etat: dict, source: dict, bot, telecharger=None, lire_page=details_evenement):
    print(f"→ {source['nom']} ({source['url']})")
    try:
        trouves = L.extraire_liens((telecharger or L.telecharger)(source["url"]), base=source["url"])
    except Exception as err:
        source["echecs"] = source.get("echecs", 0) + 1
        print(f"  ! échec n°{source['echecs']} : {err}")
        if source["echecs"] == ECHECS_AVANT_ALERTE:
            if getattr(err, "code", None) == 403:
                conseil = ("Le site bloque les robots (erreur 403) : je ne pourrai pas le lire. "
                           "Envoie-moi directement les liens de billetterie que tu vois en story, "
                           "ou /suppr pour arrêter de surveiller cette page.")
            else:
                conseil = "Le lien a peut-être changé : renvoie-moi le nouveau."
            bot.envoyer(f"⚠️ Je n'arrive plus à lire la page de <b>{e(source['nom'])}</b> "
                        f"({ECHECS_AVANT_ALERTE} essais ratés).\n{e(source['url'])}\n{conseil}")
        return
    source["echecs"] = 0

    k_source = L.cle(source["url"])
    premiere_fois = k_source not in etat["liens_vus"]
    vus = set(etat["liens_vus"].get(k_source, []))
    nouveaux = []
    a_reessayer = set()

    for url, texte in trouves.items():
        if L.cle(url) in vus:
            continue
        detection = L.classer(url, texte)
        if detection:
            ajoute, ev = ajouter_evenement(etat, url, source["nom"], texte, detection, lire_page,
                                           soirees_seulement=True)
            if ajoute is None:
                a_reessayer.add(L.cle(url))
            if ajoute:
                nouveaux.append(ev)
                # Lien HelloAsso vers un événement : on surveille aussi toute la page de l'asso
                orga = url_orga_helloasso(url)
                if orga:
                    ajouter_source(etat, orga, f"{source['nom']} (HelloAsso)")

    # on garde aussi les anciens liens : un lien retiré puis remis ne re-déclenche pas d'alerte
    # sauf ceux dont la page était illisible : on retentera au prochain passage
    etat["liens_vus"][k_source] = sorted((vus | {L.cle(u) for u in trouves}) - a_reessayer)

    if premiere_fois:
        resume = f"✅ <b>{e(source['nom'])}</b> est maintenant surveillé ({len(trouves)} liens lus)."
        if nouveaux:
            resume += "\nSoirées déjà en vente :\n" + "\n".join(
                f'• <a href="{e(ev["url"])}">{e(ev["titre"])}</a> — {date_fr(ev.get("date"))}' for ev in nouveaux)
        else:
            resume += "\nAucune soirée en vente pour l'instant, je te préviens dès qu'il y en a une."
        bot.envoyer(resume)
    else:
        for ev in nouveaux:
            bot.envoyer(message_evenement(ev))
    print(f"  {len(trouves)} liens, {len(nouveaux)} nouvelle(s) soirée(s)")


def veille(etat: dict, bot, **kw):
    for source in list(etat["sources"]):
        verifier_source(etat, source, bot, **kw)


# --------------------------------------------------------------------------- #
# Le bot Telegram : ce que tu lui envoies
# --------------------------------------------------------------------------- #
AIDE = """<b>Ce que je comprends :</b>
• Un lien Linktree / Taplink / page d'asso → je surveille cette page
• Un lien de billetterie (HelloAsso, Billetweb…) vu dans une story → je l'ajoute à l'agenda
• /liste — les pages surveillées
• /agenda — les prochaines soirées
• /date 3 14/12 21h — corriger la date de la soirée n°3
• /retirer 3 — enlever la soirée n°3 de l'agenda
• /suppr 2 — arrêter de surveiller la page n°2"""


def _numero(texte: str) -> int | None:
    m = re.search(r"\b(\d+)\b", texte)
    return int(m.group(1)) if m else None


def _parse_date_commande(arg: str) -> str | None:
    """'14/12 21h', '14/12/2026 21h30', '2026-12-14' -> '2026-12-14T21:00'."""
    m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", arg)
    if not m:
        m2 = re.search(r"(20\d\d)-(\d{2})-(\d{2})", arg)
        if not m2:
            return None
        j, mo, a = int(m2.group(3)), int(m2.group(2)), int(m2.group(1))
    else:
        j, mo = int(m.group(1)), int(m.group(2))
        a = int(m.group(3)) if m.group(3) else None
        if a and a < 100:
            a += 2000
        if not a:  # pas d'année : la prochaine occurrence de cette date
            auj = date.today()
            a = auj.year if (mo, j) >= (auj.month, auj.day) else auj.year + 1
    try:
        resultat = date(a, mo, j).isoformat()
    except ValueError:
        return None
    h = re.search(r"(\d{1,2})\s*[h:]\s*(\d{2})?", arg[m.end():] if m else "")
    if h:
        resultat += f"T{int(h.group(1)):02d}:{int(h.group(2) or 0):02d}"
    return resultat


def traiter_message(etat: dict, texte: str, bot, lire_page=details_evenement, url_agenda: str = ""):
    t = texte.strip()
    cmd = t.split()[0].lower().split("@")[0] if t.startswith("/") else ""

    if cmd in ("/start", "/aide", "/help"):
        return bot.envoyer(AIDE)

    if cmd == "/liste":
        if not etat["sources"]:
            return bot.envoyer("Aucune page surveillée. Envoie-moi un lien Linktree pour commencer.")
        return bot.envoyer("<b>Pages surveillées :</b>\n" + "\n".join(
            f"{i}. {e(s['nom'])} — {e(s['url'])}" for i, s in enumerate(etat["sources"], 1)))

    if cmd == "/suppr":
        n = _numero(t[len(cmd):])
        if not n or not 1 <= n <= len(etat["sources"]):
            return bot.envoyer("Numéro inconnu. Tape /liste pour voir les numéros.")
        s = etat["sources"].pop(n - 1)
        etat["liens_vus"].pop(L.cle(s["url"]), None)
        return bot.envoyer(f"🗑 Je ne surveille plus <b>{e(s['nom'])}</b>.")

    if cmd == "/agenda":
        evs = a_venir(etat)
        if not evs:
            return bot.envoyer("Aucune soirée à venir pour l'instant.")
        lignes = [f'{i}. <b>{e(ev["titre"])}</b> ({e(ev["asso"])}) — {date_fr(ev.get("date"))} · '
                  f'<a href="{e(ev["url"])}">billets</a>' for i, ev in enumerate(evs, 1)]
        if url_agenda:
            lignes.append(f'\n📆 <a href="{e(url_agenda)}">Ouvrir l\'agenda</a>')
        return bot.envoyer("\n".join(lignes))

    if cmd in ("/date", "/retirer"):
        evs = a_venir(etat)
        reste = t[len(cmd):].strip()
        n = _numero(reste.split()[0]) if reste else None
        if not n or not 1 <= n <= len(evs):
            return bot.envoyer("Numéro inconnu. Tape /agenda pour voir les numéros.")
        ev = evs[n - 1]
        if cmd == "/retirer":
            etat["evenements"].remove(ev)
            return bot.envoyer(f"🗑 « {e(ev['titre'])} » retiré de l'agenda.")
        nouvelle = _parse_date_commande(reste[len(reste.split()[0]):])
        if not nouvelle:
            return bot.envoyer("Je n'ai pas compris la date. Exemple : /date 3 14/12 21h")
        ev["date"] = nouvelle
        return bot.envoyer(f"📅 « {e(ev['titre'])} » : {date_fr(nouvelle)}")

    urls = [L.nettoyer(u) for u in L.RE_URL.findall(t)]
    if not urls:
        return bot.envoyer("Envoie-moi un lien (ou /aide).")

    for url in urls:
        h = L.hote(url)
        if h.endswith("instagram.com"):
            bot.envoyer("Je ne peux pas lire Instagram directement 😕\n"
                        "Envoie-moi plutôt le lien qui est dans la bio de l'asso (Linktree…), "
                        "ou le lien de la billetterie que tu as vu en story.")
        elif L.classer(url) == "billetterie":
            ajoute, ev = ajouter_evenement(etat, url, "ajouté par toi", detection="telegram", lire_page=lire_page)
            orga = url_orga_helloasso(url)
            if orga:
                ev["asso"] = nom_depuis_url(orga)
                nv, src = ajouter_source(etat, orga, f"{nom_depuis_url(orga)} (HelloAsso)")
                if nv:
                    bot.envoyer(f"👀 Je surveille aussi toute la page HelloAsso de <b>{e(src['nom'])}</b> : "
                                "leurs prochaines soirées seront détectées toutes seules.")
            if ajoute:
                msg = message_evenement(ev, "📌 <b>Ajouté à l'agenda</b>")
                if not ev.get("date"):
                    msg += "\n\nJe n'ai pas trouvé la date : tape /agenda puis /date &lt;n°&gt; JJ/MM HHh"
                bot.envoyer(msg)
            else:
                bot.envoyer(f"Déjà dans l'agenda : « {e(ev['titre'])} ».")
        else:
            nouveau, src = ajouter_source(etat, url)
            if nouveau:
                bot.envoyer(f"👍 J'ajoute <b>{e(src['nom'])}</b>. Je lis la page tout de suite…")
                verifier_source(etat, src, bot, lire_page=lire_page)
            else:
                bot.envoyer(f"<b>{e(src['nom'])}</b> est déjà surveillé.")


def traiter_telegram(etat: dict, bot, **kw):
    # Une coupure réseau passagère vers Telegram ne doit pas empêcher la veille des pages :
    # on garde l'ancien offset, les messages seront relus au prochain passage.
    try:
        messages, etat["telegram_offset"] = bot.messages_recus(etat.get("telegram_offset", 0))
    except Exception as err:
        print(f"⚠️ lecture des messages Telegram impossible, on réessaiera : {err}")
        return
    for texte in messages:
        print(f"📩 message reçu : {texte[:80]}")
        try:
            traiter_message(etat, texte, bot, **kw)
        except Exception as err:
            bot.envoyer(f"Oups, erreur en traitant ton message : {e(err)}")
