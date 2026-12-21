"""VYNT Acces : stockage des scans et file d'attente.

Chaque scan a son dossier dans VYNT_DONNEES (par défaut donnees/scans/<id>/) :
  etat.json                  statut du scan (en_attente, en_cours, termine, echec)
  rapport-accessibilite.json le rapport du moteur, tel qu'il est sorti du scan
  grille.json                les réponses de la personne dans la grille d'évaluation
  capture.png, captures/     captures prises pendant le scan
Un scan peut faire partie d'un audit multi-pages (champ « audit » de etat.json, voir audits.py).
Un seul scan tourne à la fois : un navigateur par scan, c'est lourd pour un petit serveur.
"""
from __future__ import annotations

import json
import os
import queue
import re
import secrets
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import audit_pages  # noqa: E402
import reseau  # noqa: E402

DONNEES = Path(os.environ.get("VYNT_DONNEES") or ROOT / "donnees")
FILE_MAX = 5  # scans en attente au plus
RAPPORT = "rapport-accessibilite.json"
GRILLE = "grille.json"


class UrlRefusee(ValueError):
    """URL que l'outil refuse de scanner, avec un message à montrer tel quel."""


def valider_url(brute: str) -> str:
    """Accepte seulement une adresse web http(s) complète. Refuse file:, data:, javascript: et les autres :
    un scan de file:///etc/passwd lirait les fichiers du serveur, même en usage local."""
    url = (brute or "").strip()
    if not url:
        raise UrlRefusee("Indiquez l'adresse de la page à analyser.")
    if "://" not in url:
        # « javascript:… », « mailto:… », « file:… » : schéma refusé. « exemple.fr:8080 » reste une adresse.
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url) and not re.match(r"^[^:/]+:\d+(/|$)", url):
            raise UrlRefusee("Seules les adresses qui commencent par http:// ou https:// sont acceptées.")
        url = "https://" + url
    p = urlsplit(url)
    if p.scheme not in ("http", "https"):
        raise UrlRefusee("Seules les adresses qui commencent par http:// ou https:// sont acceptées.")
    if not p.hostname:
        raise UrlRefusee("Adresse incomplète : le nom du site manque. Exemple : https://exemple.fr")
    if p.username or p.password:
        raise UrlRefusee("Les adresses qui contiennent un identifiant ou un mot de passe ne sont pas acceptées.")
    if len(url) > 2000:
        raise UrlRefusee("Adresse trop longue (2 000 caractères au plus).")
    if reseau.blocage_actif() and (ip := reseau.hote_interdit(p.hostname)):
        raise UrlRefusee(reseau.message(ip))
    return url


def adresse_privee(url: str) -> bool:
    """Vrai si l'hôte est une adresse IP privée ou locale écrite telle quelle. Sert à prévenir quand le blocage
    est désactivé (usage sur sa propre machine) ; le blocage, avec résolution DNS, est dans reseau.py."""
    hote = urlsplit(url).hostname or ""
    if hote in ("localhost",) or hote.endswith(".local"):
        return True
    try:
        return reseau.ip_interdite(hote)
    except ValueError:
        return False


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dossier(scan_id: str) -> Path:
    if not scan_id or not all(c.isalnum() or c == "-" for c in scan_id):
        raise KeyError(scan_id)
    return DONNEES / "scans" / scan_id


def lire_etat(scan_id: str) -> dict:
    f = _dossier(scan_id) / "etat.json"
    if not f.exists():
        raise KeyError(scan_id)
    return json.loads(f.read_text(encoding="utf-8"))


def _ecrire_json(d: Path, nom: str, donnees: dict) -> None:
    """Écriture atomique : un arrêt brutal laisse l'ancien fichier, jamais un fichier à moitié écrit."""
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / (nom + ".tmp")
    tmp.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / nom)


def _ecrire_etat(etat: dict) -> None:
    _ecrire_json(_dossier(etat["id"]), "etat.json", etat)


def lire_rapport(scan_id: str) -> dict:
    return json.loads((_dossier(scan_id) / RAPPORT).read_text(encoding="utf-8"))


def lire_grille(scan_id: str) -> dict:
    """Réponses enregistrées dans la grille : {"criteres": {"1.1": {"statut", "note"}}, "modifie_le"}."""
    f = _dossier(scan_id) / GRILLE
    if not f.exists():
        return {"criteres": {}, "modifie_le": None}
    return json.loads(f.read_text(encoding="utf-8"))


def ecrire_grille(scan_id: str, criteres: dict) -> dict:
    grille = {"criteres": criteres, "modifie_le": _maintenant()}
    _ecrire_json(_dossier(scan_id), GRILLE, grille)
    return grille


def fichier(scan_id: str, chemin: str) -> Path:
    """Fichier d'un scan (capture), sans pouvoir sortir de son dossier."""
    base = _dossier(scan_id).resolve()
    p = (base / chemin).resolve()
    if base not in p.parents or not p.is_file():
        raise KeyError(chemin)
    return p


def lister() -> list[dict]:
    racine = DONNEES / "scans"
    if not racine.exists():
        return []
    etats = []
    for d in racine.iterdir():
        try:
            etats.append(lire_etat(d.name))
        except (KeyError, ValueError, OSError):
            continue
    return sorted(etats, key=lambda e: e["cree_le"], reverse=True)


# --- Exécution ---------------------------------------------------------------------------------

def analyser(url: str, dossier: Path, progres=None) -> dict:
    """Scan complet d'une URL : axe, structure, vocalisation, matière et captures. Renvoie le rapport.
    progres(cle, detail=None) : étape en cours (audit_pages.ETAPES)."""
    progres = progres or (lambda cle, detail=None: None)
    axe, info, structure, manuel = audit_pages.scan_live(url, dossier, progres=progres)
    progres("rapport")
    rapport = audit_pages.build_report(axe, info, structure=structure, manuel=manuel)
    (dossier / RAPPORT).write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")
    return rapport


_file: queue.Queue[str] = queue.Queue()
_verrou = threading.Lock()
_ouvrier: threading.Thread | None = None
# Remplaçable dans les tests pour ne pas lancer de navigateur
moteur = analyser


def etape(etat: dict) -> dict | None:
    """Étape en cours d'un scan, pour l'affichage : {cle, numero, total, libelle, explication, detail}, ou None."""
    cle = etat.get("etape")
    if etat.get("statut") != "en_cours" or cle not in audit_pages.CLES_ETAPES:
        return None
    n = audit_pages.CLES_ETAPES.index(cle)
    _cle, libelle, explication = audit_pages.ETAPES[n]
    return {"cle": cle, "numero": n + 1, "total": len(audit_pages.ETAPES), "libelle": libelle,
            "explication": explication, "detail": etat.get("etape_detail") or ""}


def _suivi(etat: dict):
    """Fonction progres() d'un scan : enregistre l'étape en cours dans etat.json, lu par la page d'attente."""
    def progres(cle: str, detail: str | None = None) -> None:
        if cle == etat.get("etape") and (detail or "") == etat.get("etape_detail", ""):
            return
        if cle != etat.get("etape"):
            etat["etape_depuis"] = _maintenant()
        etat.update(etape=cle, etape_detail=detail or "")
        _ecrire_etat(etat)
    return progres


def _travailler() -> None:
    while True:
        scan_id = _file.get()
        try:
            etat = lire_etat(scan_id)
            etat.update(statut="en_cours", debut=_maintenant())
            _ecrire_etat(etat)
            rapport = moteur(etat["url"], _dossier(scan_id), _suivi(etat))
            syn = rapport["synthese"]
            for k in ("etape", "etape_detail", "etape_depuis"):
                etat.pop(k, None)
            etat.update(statut="termine", fin=_maintenant(), titre=rapport.get("page", {}).get("titre", ""),
                        constats=syn["constats"], p1=syn["par_priorite"]["P1"])
        except Exception as e:  # le scan échoue, l'appli continue
            etat = {**lire_etat(scan_id), "statut": "echec", "fin": _maintenant(), "erreur": _message_erreur(e)}
            etat["etape_echec"] = etat.pop("etape", None)  # étape où l'analyse s'est arrêtée, pour le message
            for k in ("etape_detail", "etape_depuis"):
                etat.pop(k, None)
        _ecrire_etat(etat)
        _file.task_done()


def _message_erreur(e: Exception) -> str:
    if isinstance(e, reseau.AdresseInterdite):
        return str(e)
    t = str(e)
    if "Executable doesn't exist" in t or "playwright install" in t:
        # Après une mise à jour de Playwright (pip install), son Chromium doit être téléchargé à nouveau
        return ("Le navigateur utilisé pour l'analyse n'est pas installé. Arrêtez le serveur (Ctrl+C), lancez "
                "« python -m playwright install chromium », redémarrez le serveur, puis relancez l'analyse.")
    if "ERR_NAME_NOT_RESOLVED" in t or "ERR_TUNNEL_CONNECTION_FAILED" in t:
        return "Le site est introuvable : vérifiez l'adresse."
    if "ERR_CONNECTION_REFUSED" in t or "ERR_CONNECTION" in t:
        return "Le site ne répond pas (connexion refusée ou coupée)."
    if "Timeout" in t:
        return "Le site a mis trop de temps à répondre (plus de 30 secondes)."
    if "ERR_CERT" in t:
        return "Le certificat de sécurité du site n'est pas valide."
    return "Le scan a échoué : " + t.splitlines()[0][:300] if t else "Le scan a échoué."


def demarrer() -> None:
    """Lance l'ouvrier, et marque comme échoués les scans interrompus par un arrêt du serveur."""
    global _ouvrier
    with _verrou:
        if _ouvrier and _ouvrier.is_alive():
            return
        for e in lister():
            if e["statut"] in ("en_attente", "en_cours"):
                e.update(statut="echec", fin=_maintenant(), erreur="Scan interrompu par un arrêt du serveur.")
                _ecrire_etat(e)
        _ouvrier = threading.Thread(target=_travailler, name="vynt-scans", daemon=True)
        _ouvrier.start()


def en_file() -> int:
    """Nombre de scans en attente."""
    return _file.qsize()


def enregistrer(url: str, audit: str | None = None) -> dict:
    """Crée un scan pour une URL déjà validée et le met dans la file, sans limite de file.
    audit : identifiant de l'audit multi-pages dont la page fait partie (audits.py)."""
    scan_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    etat = {"id": scan_id, "url": url, "statut": "en_attente", "cree_le": _maintenant(),
            "adresse_privee": adresse_privee(url)}
    if audit:
        etat["audit"] = audit
    _ecrire_etat(etat)
    _file.put(scan_id)
    return etat


def creer(url: str) -> dict:
    """Enregistre un scan et le met dans la file. Lève UrlRefusee si l'URL ou la file ne conviennent pas."""
    url = valider_url(url)
    if _file.qsize() >= FILE_MAX:
        raise UrlRefusee("Trop de scans en attente : réessayez dans une minute.")
    return enregistrer(url)


def relancer(scan_id: str) -> dict:
    """Remet dans la file un scan en échec, sous le même identifiant (il garde sa place dans son audit)."""
    etat = lire_etat(scan_id)
    if etat["statut"] != "echec":
        raise UrlRefusee("Seule une analyse échouée peut être relancée.")
    if _file.qsize() >= FILE_MAX:
        raise UrlRefusee("Trop de scans en attente : réessayez dans une minute.")
    etat = {k: v for k, v in etat.items() if k not in ("erreur", "fin", "debut", "etape_echec")}
    etat.update(statut="en_attente", cree_le=_maintenant())
    _ecrire_etat(etat)
    _file.put(scan_id)
    return etat


def attendre() -> None:
    """Attend la fin des scans en file (tests)."""
    _file.join()
