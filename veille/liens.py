"""Télécharger une page, en extraire les liens, et décider si un lien mène à une soirée.

Aucune IA ici : uniquement des règles simples (domaines de billetterie + mots-clés).
"""
import html
import json
import re
import urllib.request
from html.parser import HTMLParser
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


def telecharger(url: str, timeout: int = 20) -> str:
    """Retourne le HTML d'une page."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "fr-FR,fr"})
    with urllib.request.urlopen(req, timeout=timeout) as rep:
        return rep.read().decode(rep.headers.get_content_charset() or "utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# Nettoyage des URL
# --------------------------------------------------------------------------- #
PARAMS_PISTAGE = ("utm_", "fbclid", "igshid", "gclid", "mc_", "_ga", "si")


def nettoyer(url: str) -> str:
    """Enlève les paramètres de pistage (utm_..., fbclid...) et le # final."""
    url = html.unescape(url.strip()).rstrip(".,);]")
    p = urlsplit(url)
    params = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
              if not k.lower().startswith(PARAMS_PISTAGE)]
    chemin = p.path.rstrip("/") or ""
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), chemin, urlencode(params), ""))


def deballer_google(url: str) -> str:
    """Google (Alertes, recherche) emballe les liens : https://www.google.com/url?...&url=VRAIE_ADRESSE.
    Retourne la vraie adresse, ou l'URL telle quelle si ce n'est pas un lien emballé."""
    p = urlsplit(html.unescape(url))
    if re.fullmatch(r"(www\.)?google\.[a-z.]+", p.netloc.lower()) and p.path == "/url":
        params = parse_qs(p.query)
        vraie = (params.get("url") or params.get("q") or [""])[0]
        if vraie.startswith("http"):
            return vraie
    return url


def cle(url: str) -> str:
    """Identifiant pour comparer deux liens (sans http/https ni www.)."""
    p = urlsplit(nettoyer(url))
    hote = p.netloc.removeprefix("www.")
    return hote + p.path + (("?" + p.query) if p.query else "")


def hote(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


# --------------------------------------------------------------------------- #
# Extraction des liens d'une page (Linktree, Taplink, page HelloAsso...)
# --------------------------------------------------------------------------- #
class _Ancres(HTMLParser):
    """Récupère les <a href="...">texte</a>."""

    def __init__(self):
        super().__init__()
        self.liens: list[tuple[str, str]] = []
        self._href = None
        self._texte: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._texte = []

    def handle_data(self, data):
        if self._href is not None:
            self._texte.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.liens.append((self._href, " ".join("".join(self._texte).split())))
            self._href = None


def _paires_json(obj, sortie: list):
    """Parcourt un JSON et récupère tous les objets qui ont une 'url' et un 'title'
    (Linktree : {"title", "url"} ; Taplink : {"title", "value"})."""
    if isinstance(obj, dict):
        url = obj.get("url") or obj.get("href") or obj.get("link") or obj.get("value")
        titre = obj.get("title") or obj.get("name") or obj.get("text")
        if isinstance(url, str) and url.startswith("http") and isinstance(titre, str):
            sortie.append((url, titre))
        for v in obj.values():
            _paires_json(v, sortie)
    elif isinstance(obj, list):
        for v in obj:
            _paires_json(v, sortie)


FICHIERS_IGNORES = re.compile(r"\.(png|jpe?g|gif|svg|webp|ico|css|js|woff2?|ttf|mp4)(\?|$)", re.I)
RE_URL = re.compile(r"https?://[^\s\"'<>\\]+")
# Taplink : les boutons sont dans <script>window.data = {...};</script>
RE_DONNEES_JS = re.compile(r"window\.data\s*=\s*(\{.*?\});?\s*</script>", re.S)
RE_CHEMIN_HELLOASSO = re.compile(r"(?<![\w.])(/associations/[a-z0-9-]+/evenements/[a-z0-9-]+)")


RE_BALISE = re.compile(r"<[^>]+>")


def _texte_brut(t: str) -> str:
    """'Soirée &lt;b&gt;Barge&lt;/b&gt;' -> 'Soirée Barge' (les titres Google sont du HTML échappé)."""
    t = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", t, flags=re.S)
    return " ".join(RE_BALISE.sub("", html.unescape(RE_BALISE.sub("", html.unescape(t)))).split())


def est_flux(page: str) -> bool:
    debut = page.lstrip()[:500]
    return bool(re.search(r"<(feed|rss)[\s>]", debut))


def extraire_flux(page: str) -> dict[str, str]:
    """Flux Atom (Google Alertes) ou RSS : {vraie_adresse_de_l_article: titre}."""
    resultat: dict[str, str] = {}
    for bloc in re.findall(r"<(?:entry|item)[\s>].*?</(?:entry|item)>", page, re.S):
        titre = re.search(r"<title[^>]*>(.*?)</title>", bloc, re.S)
        lien = (re.search(r"<link[^>]*\bhref=\"([^\"]+)\"", bloc)               # Atom
                or re.search(r"<link>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</link>", bloc, re.S))  # RSS
        if not lien:
            continue
        url = deballer_google(html.unescape(lien.group(1).strip()))
        if url.startswith("http") and not FICHIERS_IGNORES.search(url):
            resultat[nettoyer(url)] = _texte_brut(titre.group(1)) if titre else ""
    return resultat


def extraire_liens(page_html: str, base: str = "") -> dict[str, str]:
    """Retourne {url_nettoyée: texte_du_bouton} pour tous les liens trouvés.

    Quatre méthodes, de la plus précise à la plus large :
      1. les balises <a> classiques (les liens relatifs "/..." sont complétés avec `base`),
      2. les données JSON embarquées (Linktree, Next.js, window.data de Taplink...),
      3. toute URL qui traîne dans le code (pages construites en JavaScript, ex. Taplink),
      4. pour HelloAsso : les chemins "/associations/x/evenements/y" cachés dans les données de la page.
    Un flux RSS/Atom (Google Alertes) est traité à part : seuls les liens des articles comptent.
    """
    if est_flux(page_html):
        return extraire_flux(page_html)
    trouves: list[tuple[str, str]] = []

    analyseur = _Ancres()
    analyseur.feed(page_html)
    trouves += [(urljoin(base, h) if base else h, t) for h, t in analyseur.liens]

    blocs = re.findall(r"<script[^>]*type=\"application/(?:ld\+)?json\"[^>]*>(.*?)</script>", page_html, re.S)
    for bloc in blocs + RE_DONNEES_JS.findall(page_html):
        try:
            _paires_json(json.loads(bloc), trouves)
        except json.JSONDecodeError:
            pass

    brut = page_html.replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")
    trouves += [(u, "") for u in RE_URL.findall(brut)]
    trouves += [("https://www.helloasso.com" + c, "") for c in RE_CHEMIN_HELLOASSO.findall(brut)]
    orga = re.search(r"helloasso\.com/associations/([a-z0-9-]+)", base)
    if orga:  # données du type {"formSlug": "barge-ski", "formType": "Event"}
        for bloc in re.findall(r"\{[^{}]*\"formType\"\s*:\s*\"Event\"[^{}]*\}", brut):
            m = re.search(r"\"formSlug\"\s*:\s*\"([a-z0-9-]+)\"", bloc)
            titre = re.search(r"\"title\"\s*:\s*\"([^\"]+)\"", bloc)
            if m:
                trouves.append((f"https://www.helloasso.com/associations/{orga.group(1)}/evenements/{m.group(1)}",
                                titre.group(1) if titre else ""))

    resultat: dict[str, str] = {}
    for url, texte in trouves:
        if not url.startswith("http") or FICHIERS_IGNORES.search(url):
            continue
        u = nettoyer(deballer_google(url))
        if texte or u not in resultat:  # on garde le texte du bouton s'il existe
            resultat[u] = texte or resultat.get(u, "")
    return resultat


# --------------------------------------------------------------------------- #
# Est-ce une soirée ?
# --------------------------------------------------------------------------- #
def _helloasso(chemin):
    return "/evenements/" in chemin or "/billetteries/" in chemin


def _billetweb(chemin):
    return chemin not in ("", "/") and not chemin.startswith(("/bo", "/multi_event", "/organisateur", "/aide"))


# domaine -> règle sur le chemin de l'URL (None = tout lien de ce domaine compte)
BILLETTERIES = {
    "helloasso.com": _helloasso,
    "billetweb.fr": _billetweb,
    "tickets.uttnetgroup.fr": None,
    "weezevent.com": None,
    "widget.weezevent.com": None,
    "shotgun.live": lambda c: "/events/" in c,
    "yurplan.com": lambda c: "/event/" in c,
    "eventbrite.fr": lambda c: c.startswith("/e/"),
    "eventbrite.com": lambda c: c.startswith("/e/"),
    "pumpkin-app.com": None,
}

# Une soirée = un de ces mots dans le texte du bouton, le titre, la description ou le lieu.
# La Barge, le Moulin et la Cave : les 3 lieux où ont lieu presque toutes les soirées.
RE_SOIREE = re.compile(r"\b(barges?|moulin|caves?|soir[ée]es?|galas?|party)\b", re.I)


def est_soiree(*textes) -> bool:
    return bool(RE_SOIREE.search(" ".join(t for t in textes if t)))


def mots_de_l_url(url: str) -> str:
    """'https://…/evenements/barge-surfutt-1' -> 'evenements barge surfutt 1'.
    Le nom de l'événement est souvent dans l'adresse : utile quand la page est illisible."""
    return " ".join(re.split(r"[/_.-]+", urlsplit(url).path))


# Si un de ces mots apparaît, ce n'est pas une soirée (adhésion, photos, formulaire...)
MOTS_EXCLUS = ("cotisation", "adhésion", "adhesion", "carte", "recrutement", "photo", "sondage",
               "don ", "dons", "boutique", "pull", "inscription au tournoi", "désinscription")
HOTES_EXCLUS = ("photos.google.com", "photos.app.goo.gl", "drive.google.com", "docs.google.com",
                "forms.gle", "youtube.com", "youtu.be", "discord.gg", "instagram.com", "facebook.com",
                "tiktok.com", "linkedin.com", "linktr.ee", "taplink.cc", "taplink.ws", "revolut.com")


def classer(url: str, texte: str = "") -> str | None:
    """'billetterie' si le lien pointe vers un site de billetterie connu,
    'mot_cle' si le texte du bouton parle d'une soirée, sinon None.
    Attention : une billetterie n'est pas forcément une soirée (sortie ski, tournoi...).
    Le tri final se fait dans coeur.py avec est_soiree(), une fois la page de l'événement lue."""
    h = hote(url)
    chemin = urlsplit(url).path
    tout = f"{texte} {url}".lower()

    if any(h == x or h.endswith("." + x) for x in HOTES_EXCLUS):
        return None
    if any(m in tout for m in MOTS_EXCLUS):
        return None

    for domaine, regle in BILLETTERIES.items():
        if h == domaine or h.endswith("." + domaine):
            if regle is None or regle(chemin):
                return "billetterie"
            return None

    if texte and est_soiree(texte):
        return "mot_cle"
    return None
