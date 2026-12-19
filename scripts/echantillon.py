"""VYNT Acces : proposition d'un échantillon de pages à partir de la page d'accueil.

Méthode du RGAA (accessibilite.numerique.gouv.fr, « Évaluation de la conformité », section « Échantillon ») :
l'échantillon comprend au moins, quand elles existent, l'accueil, la page contact, les mentions légales, la page
« accessibilité », le plan du site, l'aide et l'authentification ; puis des pages représentatives des types de
contenu et des processus ; enfin des pages prises au hasard, au moins 10 % de l'échantillon.

L'outil lit les liens de l'accueil, repère les pages exigées par leur intitulé ou leur adresse, et tire les pages
au hasard parmi les autres liens du site. Il propose ; la personne coche, décoche et ajoute avant de lancer.
"""
from __future__ import annotations

import math
import os
import random
import re
import unicodedata
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit, urlunsplit

import reseau

LIENS_MAX = 80  # liens proposés au plus, hors pages exigées
PART_HASARD = 0.10

# Pages exigées par le RGAA : (clé, libellé, mots cherchés dans l'intitulé du lien, mots cherchés dans l'adresse)
# Les mots sont écrits sans accent : intitulés et adresses sont comparés sans accent ni majuscule.
PAGES_EXIGEES = [
    ("contact", "Contact", ["contact", "nous ecrire", "ecrivez-nous", "nous joindre"], ["contact"]),
    ("mentions", "Mentions légales", ["mentions legales", "informations legales", "legal notice", "imprint"],
     ["mentions-legales", "mentions_legales", "mentionslegales", "legal-notice", "legal", "imprint"]),
    ("accessibilite", "Accessibilité", ["accessibilite", "accessibility"], ["accessibilite", "accessibility"]),
    ("plan", "Plan du site", ["plan du site", "sitemap", "site map"], ["plan-du-site", "plan_du_site", "sitemap"]),
    ("aide", "Aide", ["aide", "help", "faq", "questions frequentes"], ["aide", "help", "faq"]),
    ("authentification", "Authentification", ["connexion", "se connecter", "s'identifier", "identifiez-vous",
                                              "mon compte", "login", "sign in", "log in"],
     ["connexion", "login", "signin", "sign-in", "identification", "compte"]),
]

# Liens qui ne sont pas des pages web : fichiers à télécharger
EXTENSIONS_FICHIERS = {".pdf", ".doc", ".docx", ".odt", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".zip", ".rar",
                       ".7z", ".gz", ".csv", ".txt", ".xml", ".json", ".rss", ".atom", ".ics", ".jpg", ".jpeg",
                       ".png", ".gif", ".webp", ".svg", ".mp3", ".mp4", ".webm", ".avi", ".mov", ".epub", ".exe",
                       ".dmg", ".apk"}

LIENS_JS = """() => [...document.querySelectorAll('a[href], area[href]')].map(a => {
  const zone = a.closest('header, [role=banner]') ? 'en-tête'
    : a.closest('nav, [role=navigation]') ? 'navigation'
    : a.closest('footer, [role=contentinfo]') ? 'pied de page' : 'contenu';
  const texte = (a.innerText || a.textContent || a.getAttribute('aria-label') || a.getAttribute('title')
    || (a.querySelector('img[alt]') || {}).alt || '').replace(/\\s+/g, ' ').trim();
  return {href: a.href, texte: texte.slice(0, 200), zone};
})"""


def sans_accent(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


def site_de(url: str) -> str:
    hote = (urlsplit(url).hostname or "").lower()
    return hote[4:] if hote.startswith("www.") else hote


def nettoyer(href: str, base: str) -> str | None:
    """Adresse absolue d'une page web du même site que base, sans ancre ; None pour le reste
    (autre site, mailto:, tel:, javascript:, fichier à télécharger)."""
    url = urljoin(base, (href or "").strip())
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        return None
    if site_de(url) != site_de(base):
        return None
    if PurePosixPath(p.path).suffix.lower() in EXTENSIONS_FICHIERS:
        return None
    return urlunsplit((p.scheme, p.netloc, p.path or "/", p.query, ""))


def score(lien: dict, mots: list[str], chemins: list[str]) -> int:
    """Vraisemblance qu'un lien mène à une page exigée : 0 si rien ne correspond.
    L'intitulé compte plus que l'adresse, un intitulé qui commence par le mot cherché plus qu'un mot au milieu
    (« Accessibilité : partiellement conforme » plutôt que « Notions d'accessibilité »), et le pied de page,
    où ces pages se trouvent d'habitude, départage."""
    texte = sans_accent(lien.get("texte", "")).strip()
    points = 0
    for m in mots:
        if re.search(r"(^|\W)" + re.escape(m) + r"($|\W)", texte):
            points = max(points, 4 if texte.startswith(m) else 2)
    # Adresse : un segment du chemin est le mot cherché, ou commence ou finit par lui
    # (/declaration-accessibilite oui, /notions-accessibilite-numerique non)
    segments = [x for x in re.split(r"[/.]", sans_accent(urlsplit(lien["url"]).path)) if x]
    if any(seg == c or seg.startswith(c + "-") or seg.endswith("-" + c) for seg in segments for c in chemins):
        points += 1
    if points and lien.get("zone") == "pied de page":
        points += 1
    return points


def proposer(accueil: str, liens: list[dict], hasard: random.Random | None = None) -> dict:
    """Échantillon proposé à partir de l'accueil et de ses liens bruts [{"href", "texte", "zone"}].

    Renvoie {"accueil", "exigees": [{cle, libelle, page|None}], "hasard": [page], "autres": [page], "liens_du_site"}
    où page = {"url", "texte", "zone"}. Les pages exigées trouvées et les pages au hasard sont à cocher d'office,
    les autres non."""
    hasard = hasard or random.Random()
    accueil = nettoyer(accueil, accueil) or accueil
    vus = {accueil}
    pages = []
    for brut in liens:
        url = nettoyer(brut.get("href", ""), accueil)
        if not url or url in vus:
            continue
        vus.add(url)
        pages.append({"url": url, "texte": brut.get("texte") or "", "zone": brut.get("zone") or "contenu"})

    trouvees: dict[str, dict] = {}
    for cle, _lib, mots, chemins in PAGES_EXIGEES:
        candidats = [(score(p, mots, chemins), i) for i, p in enumerate(pages) if p not in trouvees.values()]
        meilleur = max(candidats, key=lambda c: (c[0], -c[1]), default=(0, -1))
        if meilleur[0]:
            trouvees[cle] = pages[meilleur[1]]
    autres = [p for p in pages if p not in trouvees.values()][:LIENS_MAX]
    exigees = [{"cle": cle, "libelle": lib, "page": trouvees.get(cle)} for cle, lib, _m, _c in PAGES_EXIGEES]

    # Au moins 10 % de l'échantillon (accueil + pages exigées trouvées), tirées parmi les autres pages
    base = 1 + len(trouvees)
    n = min(len(autres), max(1, math.ceil(base * PART_HASARD))) if autres else 0
    tirees = hasard.sample(autres, n) if n else []
    restantes = [p for p in autres if p not in tirees]
    return {"accueil": accueil, "exigees": exigees, "hasard": tirees, "autres": restantes, "liens_du_site": len(pages)}


def lire_liens(url: str, timeout_ms: int = 30000) -> dict:
    """Charge la page d'accueil dans Chromium (avec la garde du réseau local) et relève ses liens.
    Renvoie {"url_finale", "titre", "liens": [{"href", "texte", "zone"}]}."""
    from playwright.sync_api import sync_playwright
    proteger = reseau.blocage_actif()
    if proteger and (ip := reseau.url_interdite(url)):
        raise reseau.AdresseInterdite(reseau.message(ip))
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=os.environ.get("VYNT_CHROMIUM") or None)
        try:
            contexte = browser.new_context(service_workers="block" if proteger else "allow")
            garde = reseau.Garde(contexte) if proteger else None
            verifier = garde.verifier if garde else (lambda: None)
            page = contexte.new_page()
            try:
                page.goto(url, wait_until="load", timeout=timeout_ms)
            except Exception:
                verifier()
                raise
            page.wait_for_timeout(1000)
            verifier()
            resultat = {"url_finale": page.url, "titre": page.title(), "liens": page.evaluate(LIENS_JS)}
            verifier()
            return resultat
        finally:
            browser.close()
