"""Petit client pour l'API des bots Telegram (sans bibliothèque externe)."""
import json
import os
import urllib.parse
import urllib.request


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None):
        self.token = token or os.environ.get("TELEGRAM_TOKEN")
        self.chat_id = str(chat_id or os.environ.get("TELEGRAM_CHAT_ID") or "")
        self.actif = bool(self.token and self.chat_id)

    def _appel(self, methode: str, **params):
        url = f"https://api.telegram.org/bot{self.token}/{methode}"
        donnees = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(url, data=donnees, timeout=30) as rep:
            return json.load(rep)

    def envoyer(self, texte: str):
        """Envoie un message (format HTML de Telegram : <b>, <i>, <a href>)."""
        if not self.actif:
            print("[telegram désactivé]\n" + texte)
            return
        self._appel("sendMessage", chat_id=self.chat_id, text=texte, parse_mode="HTML",
                    disable_web_page_preview="false")

    def messages_recus(self, offset: int) -> tuple[list[str], int]:
        """Retourne les messages texte envoyés au bot depuis la dernière fois, et le nouvel offset.

        Seuls les messages venant de TON compte (TELEGRAM_CHAT_ID) sont pris en compte :
        un inconnu qui écrit au bot ne peut pas modifier ta liste.
        """
        if not self.actif:
            return [], offset
        rep = self._appel("getUpdates", offset=offset, timeout=0, allowed_updates='["message"]')
        textes = []
        for maj in rep.get("result", []):
            offset = max(offset, maj["update_id"] + 1)
            msg = maj.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != self.chat_id:
                continue
            texte = msg.get("text") or msg.get("caption") or ""
            # les liens "cachés" derrière du texte (messages transférés) sont dans les entities
            for ent in msg.get("entities", []) + msg.get("caption_entities", []):
                if ent.get("type") == "text_link":
                    texte += " " + ent["url"]
            if texte.strip():
                textes.append(texte)
        return textes, offset
