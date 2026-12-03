"""VYNT Acces : refus des adresses du réseau local quand l'outil est partagé sur un réseau.

Installé sur un serveur, l'outil peut être lancé par n'importe quel appareil du réseau. Sans garde-fou, il servirait
à visiter ce que seul le serveur peut joindre : sa propre interface (localhost), les autres conteneurs, le routeur,
puis à en montrer le contenu dans le rapport et les captures (attaque dite « SSRF »).

Activé par VYNT_ADRESSES_PRIVEES=refuser (c'est le cas dans l'image Docker, et dès que le serveur écoute
sur le réseau). Trois niveaux de défense :
  1. l'adresse demandée est résolue (DNS) avant l'analyse : un nom public qui pointe vers 192.168.x.x est refusé ;
  2. pendant l'analyse, chaque requête de la page (images, cadres, scripts, WebSocket) vers une adresse
     interdite est bloquée. L'analyse continue (une image cassée ne montre rien), sauf si c'est la page
     elle-même qui est visée ;
  3. chaque réponse est vérifiée sur l'adresse IP réellement jointe : une redirection ou un DNS piégé
     (« DNS rebinding ») vers le réseau local arrête l'analyse, et rien n'est enregistré.
"""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlsplit


class AdresseInterdite(RuntimeError):
    """Analyse refusée ou arrêtée : l'adresse mène au réseau local. Le message se montre tel quel."""


def blocage_actif() -> bool:
    return os.environ.get("VYNT_ADRESSES_PRIVEES", "autoriser").strip().lower() == "refuser"


def ip_interdite(ip: str) -> bool:
    """Vrai pour toute adresse qui n'est pas publique : privée, locale, lien local, partagée (CGNAT, certains VPN),
    réservée, multicast. Les adresses IPv4 écrites en IPv6 (::ffff:127.0.0.1) sont ramenées à l'IPv4."""
    a = ipaddress.ip_address(ip.split("%", 1)[0])
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return not a.is_global or a.is_multicast


def _ipv4_navigateur(hote: str) -> str | None:
    """Lit une IPv4 comme le fait le navigateur (norme URL du WHATWG) : 2130706433, 0x7f.1 ou 0177.0.0.1 valent
    tous 127.0.0.1. Sans cela, ces écritures passeraient la vérification et le navigateur irait quand même."""
    parts = hote.split(".")
    if parts and parts[-1] == "":
        parts.pop()
    if not 1 <= len(parts) <= 4:
        return None
    nombres = []
    for x in parts:
        try:
            if x[:2].lower() == "0x":
                n = int(x[2:] or "0", 16)
            elif len(x) > 1 and x.startswith("0"):
                n = int(x[1:], 8)
            else:
                n = int(x, 10)
        except ValueError:
            return None
        nombres.append(n)
    *debut, fin = nombres
    if any(n > 255 for n in debut) or fin >= 256 ** (5 - len(nombres)):
        return None
    valeur = fin
    for i, n in enumerate(debut):
        valeur += n << (8 * (3 - i))
    return str(ipaddress.IPv4Address(valeur))


_cache: dict[str, str | None] = {}


def hote_interdit(hote: str) -> str | None:
    """Adresse IP interdite vers laquelle pointe ce nom, ou None. Un nom introuvable n'est pas refusé ici :
    le navigateur échouera ensuite avec « site introuvable »."""
    hote = (hote or "").strip("[]").lower()
    if not hote:
        return None
    if hote in _cache:
        return _cache[hote]
    ipv4 = _ipv4_navigateur(hote)
    try:
        ips = {ipv4} if ipv4 else {ai[4][0] for ai in socket.getaddrinfo(hote, None)}
    except (socket.gaierror, UnicodeError, ValueError, OSError):
        ips = set()
    trouvee = next((ip for ip in sorted(ips) if ip_interdite(ip)), None)
    if len(_cache) > 2000:
        _cache.clear()
    _cache[hote] = trouvee
    return trouvee


def url_interdite(url: str) -> str | None:
    """Pour une adresse http(s) ou ws(s) : l'IP interdite qu'elle vise, ou None. Les autres schémas (data:, blob:)
    ne passent pas par le réseau."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https", "ws", "wss"):
        return None
    return hote_interdit(p.hostname or "")


def message(ip: str) -> str:
    return (f"Cette adresse mène au réseau local ou à la machine elle-même ({ip}). Sur une installation partagée, "
            "VYNT Acces refuse ces adresses pour ne pas servir à visiter les appareils du réseau.")


def _page_principale(requete) -> bool:
    try:
        return requete.is_navigation_request() and requete.frame.parent_frame is None
    except Exception:  # requête d'un service worker : pas de cadre
        return False


class Garde:
    """Branche les défenses 2 et 3 sur un contexte Playwright. Appeler verifier() après chaque étape :
    lève AdresseInterdite si la page a joint une adresse interdite."""

    def __init__(self, contexte):
        self.violation: str | None = None
        self.bloquees: list[str] = []
        contexte.route("**/*", self._requete)
        if hasattr(contexte, "route_web_socket"):  # Playwright 1.48 et plus
            contexte.route_web_socket("**/*", self._websocket)
        contexte.on("response", self._reponse)

    def _requete(self, route):
        ip = url_interdite(route.request.url)
        if ip:
            if _page_principale(route.request):
                self.violation = self.violation or ip
            self.bloquees.append(route.request.url[:200])
            route.abort("blockedbyclient")
        else:
            route.continue_()

    def _websocket(self, ws):
        ip = url_interdite(ws.url)
        if ip:
            self.bloquees.append(ws.url[:200])
            ws.close()
        else:
            ws.connect_to_server()

    def _reponse(self, reponse):
        try:
            adresse = reponse.server_addr()
        except Exception:  # réponse servie par le cache ou déjà fermée
            adresse = None
        ip = (adresse or {}).get("ipAddress")
        if ip:
            try:
                if ip_interdite(ip):
                    self.violation = self.violation or ip
            except ValueError:
                pass

    def verifier(self) -> None:
        if self.violation:
            raise AdresseInterdite("Analyse arrêtée : la page a voulu joindre une adresse du réseau local "
                                   f"({self.violation}). Sur une installation partagée, ces adresses sont refusées.")
