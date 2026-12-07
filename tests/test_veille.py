"""Tests hors ligne : on simule les pages web et le bot Telegram. Lancer avec : python -m pytest"""
import json
from datetime import date, timedelta
from pathlib import Path

from veille import agenda, coeur, etat as E, liens as L
from veille.evenements import analyser_page_evenement

PROCHAIN = (date.today() + timedelta(days=20)).isoformat()


class FauxBot:
    def __init__(self, messages=()):
        self.envoyes, self.a_recevoir = [], list(messages)

    def envoyer(self, texte):
        self.envoyes.append(texte)

    def messages_recus(self, offset):
        m, self.a_recevoir = self.a_recevoir, []
        return m, offset + len(m)


def page_linktree(boutons):
    data = {"props": {"pageProps": {"account": {"links": [{"title": t, "url": u} for t, u in boutons]}}}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></body></html>'


BOUTONS_BDE = [
    ("Billetterie : R2D A26", "https://billetweb.fr/r2d-gala-a26?utm_source=ig"),
    ("Tableau de perm R2D 2026", "https://docs.google.com/spreadsheets/d/xyz/edit"),
    ("Cotisation externe", "https://www.billetweb.fr/cotisation-externe"),
    ("Carte Tipar", "https://www.billetweb.fr/commande-ta-carte-tipar?src=74916573"),
    ("Le site officiel du BDE", "https://bde.utt.fr"),
    ("🪩 P26 - GALA Studio", "https://photos.google.com/share/abc"),
]

PAGE_TAPLINK = """<html><head><script>window.data = {"blocks":[{"addons":{"link":"https:\\/\\/www.helloasso.com\\/associations\\/surf-utt\\/evenements\\/soiree-hawai?utm_source=ig"}}]};</script></head></html>"""

PAGE_EVENEMENT = f"""<html><head><title>Billetweb</title>
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"Event","name":"Gala R2D A26",
"startDate":"{PROCHAIN}T21:00:00+01:00","location":{{"@type":"Place","name":"Espace Argence"}}}}</script></head></html>"""


def lire_page_factice(url):
    return analyser_page_evenement(PAGE_EVENEMENT if "r2d" in url else "<title>Soirée Hawaï - HelloAsso</title>")


# ------------------------------------------------------------------ liens
def test_nettoyage_retire_le_pistage():
    assert L.nettoyer("https://linktr.ee/combde/?utm_source=ig&utm_medium=social") == "https://linktr.ee/combde"
    assert L.cle("https://www.billetweb.fr/x") == L.cle("http://billetweb.fr/x/")


def test_extraction_linktree():
    trouves = L.extraire_liens(page_linktree(BOUTONS_BDE))
    assert trouves["https://billetweb.fr/r2d-gala-a26"] == "Billetterie : R2D A26"


def test_extraction_taplink_en_javascript():
    trouves = L.extraire_liens(PAGE_TAPLINK)
    assert "https://www.helloasso.com/associations/surf-utt/evenements/soiree-hawai" in trouves


def test_classement():
    assert L.classer("https://billetweb.fr/r2d-gala-a26", "Billetterie : R2D A26") == "billetterie"
    assert L.classer("https://www.billetweb.fr/cotisation-externe", "Cotisation externe") is None
    assert L.classer("https://www.billetweb.fr/commande-ta-carte-tipar", "Carte Tipar") is None
    assert L.classer("https://photos.google.com/share/abc", "🪩 P26 - GALA Studio") is None
    assert L.classer("https://www.helloasso.com/associations/x/adhesions/adhesion-2026") is None
    assert L.classer("https://www.helloasso.com/associations/x/evenements/soiree") == "billetterie"
    assert L.classer("https://tickets.uttnetgroup.fr/") == "billetterie"
    assert L.classer("https://exemple.fr/inscription", "🎉 Soirée de Noël") == "mot_cle"
    assert L.classer("https://bde.utt.fr", "Le site officiel du BDE") is None


# ------------------------------------------------------------------ pages d'événement
def test_lecture_json_ld():
    info = analyser_page_evenement(PAGE_EVENEMENT)
    assert info["titre"] == "Gala R2D A26" and info["date"] == f"{PROCHAIN}T21:00" and info["lieu"] == "Espace Argence"


def test_date_dans_le_texte():
    info = analyser_page_evenement('<meta property="og:title" content="Soirée Hawaï - samedi 12 décembre 2026">')
    assert info["date"] == "2026-12-12"


# ------------------------------------------------------------------ veille
def test_premier_passage_silencieux_puis_alerte_sur_nouveau_lien():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, "https://linktr.ee/combde", "BDE UTT")
    bot = FauxBot()
    pages = {"boutons": BOUTONS_BDE[1:]}  # au début, pas de billetterie
    telecharger = lambda url: page_linktree(pages["boutons"])

    coeur.veille(etat, bot, telecharger=telecharger, lire_page=lire_page_factice)
    assert len(bot.envoyes) == 1 and "maintenant surveillé" in bot.envoyes[0]
    assert etat["evenements"] == []

    pages["boutons"] = BOUTONS_BDE  # l'asso ajoute la billetterie du gala
    coeur.veille(etat, bot, telecharger=telecharger, lire_page=lire_page_factice)
    assert len(bot.envoyes) == 2
    assert "Gala R2D A26" in bot.envoyes[1] and "Prendre ma place" in bot.envoyes[1]
    assert len(etat["evenements"]) == 1

    coeur.veille(etat, bot, telecharger=telecharger, lire_page=lire_page_factice)
    assert len(bot.envoyes) == 2  # pas de doublon


def test_alerte_apres_trois_echecs():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, "https://linktr.ee/x")
    bot = FauxBot()

    def panne(url):
        raise OSError("404")
    for _ in range(4):
        coeur.veille(etat, bot, telecharger=panne)
    assert len(bot.envoyes) == 1 and "n'arrive plus" in bot.envoyes[0]


# ------------------------------------------------------------------ bot Telegram
def test_lien_helloasso_vu_en_story():
    etat = E.charger(Path("/nonexistent"))
    bot = FauxBot(["https://www.helloasso.com/associations/bde-escom/evenements/soiree-noel?utm_source=ig"])
    coeur.traiter_telegram(etat, bot, lire_page=lire_page_factice)
    assert len(etat["evenements"]) == 1 and etat["evenements"][0]["asso"] == "bde-escom"
    assert etat["sources"][0]["url"] == "https://www.helloasso.com/associations/bde-escom"
    assert any("Ajouté à l'agenda" in m for m in bot.envoyes)


def test_coupure_telegram_ne_bloque_pas_la_veille():
    class BotEnPanne(FauxBot):
        def messages_recus(self, offset):
            raise OSError("Connection reset by peer")

    etat = E.charger(Path("/nonexistent"))
    etat["telegram_offset"] = 42
    coeur.traiter_telegram(etat, BotEnPanne())  # ne doit pas lever d'exception
    assert etat["telegram_offset"] == 42  # messages relus au prochain passage


def test_ajout_d_une_asso_par_le_bot(monkeypatch):
    monkeypatch.setattr(L, "telecharger", lambda url: page_linktree(BOUTONS_BDE))
    etat = E.charger(Path("/nonexistent"))
    bot = FauxBot(["Ajoute ça stp https://linktr.ee/combde?utm_source=ig"])
    coeur.traiter_telegram(etat, bot, lire_page=lire_page_factice)
    assert etat["sources"][0]["nom"] == "combde"
    assert any("maintenant surveillé" in m and "Gala R2D A26" in m for m in bot.envoyes)


def test_commandes_agenda_date_retirer_suppr():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, "https://linktr.ee/combde")
    coeur.ajouter_evenement(etat, "https://billetweb.fr/sans-date", "BDE", lire_page=lambda u: {})
    bot = FauxBot(["/agenda", "/date 1 14/12/2030 21h30", "/liste", "/suppr 1"])
    coeur.traiter_telegram(etat, bot)
    assert etat["evenements"][0]["date"] == "2030-12-14T21:30"
    assert "samedi 14 décembre 2030 à 21h30" in bot.envoyes[1]
    assert etat["sources"] == []
    coeur.traiter_telegram(etat, FauxBot(["/retirer 1"]))
    assert etat["evenements"] == []


def test_instagram_refuse_poliment():
    bot = FauxBot(["https://www.instagram.com/bde_utt/"])
    etat = E.charger(Path("/nonexistent"))
    coeur.traiter_telegram(etat, bot)
    assert etat["sources"] == [] and "Instagram" in bot.envoyes[0]


# ------------------------------------------------------------------ page agenda
def test_page_agenda(tmp_path):
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_evenement(etat, "https://billetweb.fr/r2d", "BDE", lire_page=lambda u: {"titre": "</script><b>x", "date": PROCHAIN})
    sortie = agenda.generer(etat, tmp_path / "index.html")
    html = sortie.read_text()
    assert "<\\/script>" in html and "/*__DONNEES__*/" not in html
    avant = html
    agenda.generer(etat, sortie)
    assert sortie.read_text() == avant  # rien n'a changé -> page pas réécrite


# ------------------------------------------------------------------ soirées seulement
def test_mots_de_soiree():
    assert L.est_soiree("Barge Ski'UTT x Surf'UTT")
    assert L.est_soiree("Afterwork", None, None, "Le Moulin")
    assert L.est_soiree("Soirée Halloween")
    assert L.est_soiree("Rdv à la Cave jeudi")
    assert not L.est_soiree("Sortie ski à Val Thorens", "Tournoi de volley")
    assert not L.est_soiree("Caverne", "moulinette")  # mots entiers seulement


AS = "https://www.helloasso.com/associations/association-sportive-de-l-universite-de-technologie-de-troyes"
PAGE_AS = ('<html><a href="/associations/association-sportive-de-l-universite-de-technologie-de-troyes/evenements/barge-ski-utt">Barge</a>'
           '<script>window.__NUXT__={"forms":[{"formSlug":"sortie-montagne","formType":"Event","title":"Sortie Montagn\'UTT"},'
           '{"formSlug":"adhesion-2026","formType":"Membership"}]}</script></html>')


def test_extraction_page_helloasso():
    trouves = L.extraire_liens(PAGE_AS, base=AS)
    assert AS + "/evenements/barge-ski-utt" in trouves
    assert trouves[AS + "/evenements/sortie-montagne"] == "Sortie Montagn'UTT"
    assert not any("adhesion" in u for u in trouves)


def test_seules_les_soirees_sont_gardees():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, AS, "AS UTT")
    bot = FauxBot()
    pages = {"p": "<html></html>"}
    titres = {"barge-ski-utt": "Barge du Ski'UTT", "sortie-montagne": "Sortie Montagn'UTT", "tournoi": "Tournoi TUC"}
    lire = lambda url: {"titre": titres[url.rsplit("/", 1)[1]], "date": PROCHAIN}
    coeur.veille(etat, bot, telecharger=lambda u: pages["p"], lire_page=lire)  # 1er passage : page vide
    pages["p"] = PAGE_AS.replace("</html>", f'<a href="{AS}/evenements/tournoi">Tournoi</a></html>')
    coeur.veille(etat, bot, telecharger=lambda u: pages["p"], lire_page=lire)
    assert [ev["titre"] for ev in etat["evenements"]] == ["Barge du Ski'UTT"]
    assert len(bot.envoyes) == 2 and "Barge du Ski" in bot.envoyes[1]


# ------------------------------------------------------------------ pages illisibles (HelloAsso derrière Cloudflare)
BARGE = AS + "/evenements/barge-surfutt-1"
PAGE_TAPLINK_REELLE = ('<html><body><script>\n\twindow.account = {"nickname":"surfutt"};\n\twindow.data = {"page_id":1,"fields":['
                       '{"section":null,"items":[{"options":{"title":"Barge surfutt","value":"' + BARGE.replace("/", "\\/") +
                       '"},"block_type_name":"link"}]}]};\n</script></body></html>')


def page_illisible(url):
    return {"titre": None, "date": None, "fin": None, "lieu": None, "image": None, "description": None, "illisible": True}


def test_extraction_taplink_texte_du_bouton():
    assert L.extraire_liens(PAGE_TAPLINK_REELLE)[BARGE] == "Barge surfutt"


def test_soiree_reconnue_dans_l_adresse_du_lien():
    assert L.est_soiree(L.mots_de_l_url(BARGE))
    assert L.est_soiree(L.mots_de_l_url(AS + "/evenements/barge-ski-utt"))
    assert not L.est_soiree(L.mots_de_l_url(AS + "/evenements/sortie-montagne"))
    etat = E.charger(Path("/nonexistent"))
    ajoute, ev = coeur.ajouter_evenement(etat, BARGE, "SurfUTT", lire_page=page_illisible, soirees_seulement=True)
    assert ajoute and ev["titre"] == "Barge surfutt 1"


def test_barge_surfutt_detectee_meme_si_helloasso_bloque():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, "https://surfutt.taplink.ws", "SurfUTT")
    bot = FauxBot()
    coeur.veille(etat, bot, telecharger=lambda u: PAGE_TAPLINK_REELLE, lire_page=page_illisible)
    assert len(etat["evenements"]) == 1 and etat["evenements"][0]["titre"] == "Barge surfutt"
    assert "Soirées déjà en vente" in bot.envoyes[0] and "Barge surfutt" in bot.envoyes[0]


def test_lien_illisible_sans_mot_cle_est_reessaye():
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, "https://linktr.ee/x", "X")
    lien = "https://billetweb.fr/evenement-mystere"
    telecharger = lambda u: page_linktree([("Billets", lien)])
    bot = FauxBot()
    coeur.veille(etat, bot, telecharger=telecharger, lire_page=page_illisible)
    assert etat["evenements"] == [] and L.cle(lien) not in etat["liens_vus"]["linktr.ee/x"]
    # la page redevient lisible : c'est une soirée -> notification
    coeur.veille(etat, bot, telecharger=telecharger,
                 lire_page=lambda u: analyser_page_evenement("<title>Soirée mystère</title>"))
    assert len(etat["evenements"]) == 1 and "Nouvelle soirée" in bot.envoyes[-1]
    assert L.cle(lien) in etat["liens_vus"]["linktr.ee/x"]


def test_alerte_403_explique_le_blocage():
    import urllib.error
    etat = E.charger(Path("/nonexistent"))
    coeur.ajouter_source(etat, AS, "AS UTT")
    bot = FauxBot()

    def bloque(url):
        raise urllib.error.HTTPError(url, 403, "Forbidden", {}, None)
    for _ in range(3):
        coeur.veille(etat, bot, telecharger=bloque)
    assert len(bot.envoyes) == 1 and "bloque les robots" in bot.envoyes[0]


# ------------------------------------------------------------------ flux Google Alertes
FLUX_GOOGLE = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:idx="urn:atom-extension:indexing">
<id>tag:google.com,2005:reference:/alerts/feeds/123/456</id><title>Google Alerte - UTT soirée</title>
<link href="https://www.google.com/alerts/feeds/123/456" rel="self"></link>
<entry><id>a1</id>
<title type="html">&lt;b&gt;Gala&lt;/b&gt; de l&amp;#39;&lt;b&gt;UTT&lt;/b&gt; : la billetterie est ouverte</title>
<link href="https://www.google.com/url?rct=j&amp;sa=t&amp;url=https://www.billetweb.fr/gala-utt-2027%3Futm_source%3Dga&amp;ct=ga&amp;cd=CAI&amp;usg=AOv"></link>
<content type="html">Le &lt;b&gt;gala&lt;/b&gt; aura lieu…</content></entry>
<entry><id>a2</id>
<title type="html">Une &lt;b&gt;soirée&lt;/b&gt; étudiante au Moulin ce samedi</title>
<link href="https://www.google.com/url?rct=j&amp;sa=t&amp;url=https://www.lest-eclair.fr/id1/soiree-etudiante&amp;ct=ga&amp;usg=AOv"></link></entry>
<entry><id>a3</id>
<title type="html">Tournoi de volley à l&amp;#39;&lt;b&gt;UTT&lt;/b&gt;</title>
<link href="https://www.google.com/url?rct=j&amp;sa=t&amp;url=https://www.lest-eclair.fr/id2/tournoi-volley&amp;ct=ga&amp;usg=AOv"></link></entry>
</feed>"""
URL_FLUX = "https://www.google.com/alerts/feeds/123/456"


def test_deballer_lien_google():
    assert L.deballer_google("https://www.google.com/url?rct=j&sa=t&url=https://exemple.fr/a%3Fb%3D1&ct=ga") == "https://exemple.fr/a?b=1"
    assert L.deballer_google("https://exemple.fr/x") == "https://exemple.fr/x"


def test_extraction_flux_google_alertes():
    trouves = L.extraire_liens(FLUX_GOOGLE, base=URL_FLUX)
    assert trouves == {
        "https://www.billetweb.fr/gala-utt-2027": "Gala de l'UTT : la billetterie est ouverte",
        "https://www.lest-eclair.fr/id1/soiree-etudiante": "Une soirée étudiante au Moulin ce samedi",
        "https://www.lest-eclair.fr/id2/tournoi-volley": "Tournoi de volley à l'UTT",
    }


def test_flux_google_alertes_filtre_soirees():
    etat = E.charger(Path("/nonexistent"))
    _, src = coeur.ajouter_source(etat, URL_FLUX)
    assert src["nom"] == "Google Alertes"
    bot = FauxBot()
    coeur.veille(etat, bot, telecharger=lambda u: FLUX_GOOGLE, lire_page=lambda u: {})
    titres = sorted(ev["titre"] for ev in etat["evenements"])
    assert titres == ["Gala de l'UTT : la billetterie est ouverte", "Une soirée étudiante au Moulin ce samedi"]
    assert "Soirées déjà en vente" in bot.envoyes[0] and "volley" not in bot.envoyes[0]
