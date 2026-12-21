"""VYNT Acces : audit d'un échantillon de pages d'un même site.

Le RGAA s'évalue sur un échantillon de pages représentatif du site, pas sur une page seule
(accessibilite.numerique.gouv.fr, « Évaluation de la conformité », section « Échantillon »).
Un audit regroupe plusieurs scans : chaque page reste un scan ordinaire, avec son rapport et sa grille.
Ce module ajoute la vue d'ensemble : avancement, erreurs communes à plusieurs pages, critères agrégés et taux du site.

Stockage : VYNT_DONNEES/audits/<id>/etat.json = {id, site, nom, pages: [scan_id, …], cree_le}.

Règles du RGAA pour le taux du site, appliquées dans bilan_site() :
- un critère est applicable s'il l'est sur au moins une page ;
- un critère est validé s'il est validé sur toutes les pages où il s'applique : une seule page non conforme l'invalide ;
- taux de conformité du site = critères validés ÷ critères applicables ;
- taux moyen = moyenne des taux de conformité de chaque page.
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

import echantillon
import grille
import scans

PAGES_MIN = 2
PAGES_MAX = 20  # 10 à 30 secondes par page : 20 pages, c'est déjà 10 minutes sur un petit serveur

# Du plus grave au moins grave : sur le site, un critère prend le pire résultat de ses pages
ORDRE_RESULTAT = ["erreur", "a_verifier", "indice", "manuel", "aucune_erreur", "sans_objet_probable", "non_applicable"]


# --- Échantillon ---------------------------------------------------------------------------------

def site_de(url: str) -> str:
    """Nom du site d'une URL, sans « www. » : https://www.exemple.fr/a et https://exemple.fr/b sont le même site."""
    hote = (urlsplit(url).hostname or "").lower()
    return hote[4:] if hote.startswith("www.") else hote


def normaliser(url: str) -> str:
    """URL validée (scans.valider_url), sans ancre : /contact et /contact#form sont la même page."""
    p = urlsplit(scans.valider_url(url))
    return urlunsplit((p.scheme, p.netloc, p.path or "/", p.query, ""))


def lire_liste(texte: str) -> list[str]:
    """Adresses saisies, une par ligne (lignes vides ignorées)."""
    return [ligne.strip() for ligne in (texte or "").splitlines() if ligne.strip()]


def valider_echantillon(adresses: list[str]) -> list[str]:
    """Liste d'URL prête à scanner : valides, sans doublon, du même site, entre PAGES_MIN et PAGES_MAX.
    Lève scans.UrlRefusee avec un message qui nomme la ligne en cause."""
    if len(adresses) > PAGES_MAX:
        raise scans.UrlRefusee(f"{len(adresses)} adresses : un audit compte {PAGES_MAX} pages au plus.")
    pages: list[str] = []
    for i, brute in enumerate(adresses, start=1):
        try:
            url = normaliser(brute)
        except scans.UrlRefusee as e:
            raise scans.UrlRefusee(f"Ligne {i} ({brute[:80]}) : {e}")
        if url not in pages:
            pages.append(url)
    if len(pages) < PAGES_MIN:
        raise scans.UrlRefusee(f"Indiquez au moins {PAGES_MIN} pages différentes. Pour une seule page, "
                               "lancez une analyse simple.")
    site = site_de(pages[0])
    for i, url in enumerate(pages, start=1):
        if site_de(url) != site:
            raise scans.UrlRefusee(f"Ligne {i} ({url[:80]}) : cette page n'est pas sur le site {site}. "
                                   "Un audit porte sur un seul site.")
    return pages


def lecteur(url: str) -> dict:
    """Liens de la page d'accueil, lus dans Chromium. Remplaçable dans les tests pour ne pas lancer de navigateur."""
    return echantillon.lire_liens(url)


def proposer(url: str) -> dict:
    """Échantillon proposé à partir des liens de la page d'accueil (voir scripts/echantillon.py).
    Lève scans.UrlRefusee si l'adresse est refusée, ou si l'accueil redirige vers un autre site."""
    url = normaliser(url)
    lu = lecteur(url)
    finale = lu.get("url_finale") or url
    if site_de(finale) != site_de(url):
        raise scans.UrlRefusee(f"Cette page redirige vers un autre site ({site_de(finale)}). "
                               "Indiquez directement l'adresse de son accueil.")
    proposition = echantillon.proposer(finale, lu.get("liens") or [])
    proposition["titre"] = lu.get("titre") or ""
    proposition["site"] = site_de(finale)
    return proposition


# --- Stockage ------------------------------------------------------------------------------------

def _dossier(audit_id: str):
    if not audit_id or not all(c.isalnum() or c == "-" for c in audit_id):
        raise KeyError(audit_id)
    return scans.DONNEES / "audits" / audit_id


def lire(audit_id: str) -> dict:
    f = _dossier(audit_id) / "etat.json"
    if not f.exists():
        raise KeyError(audit_id)
    return json.loads(f.read_text(encoding="utf-8"))


def creer(adresses: list[str], nom: str = "") -> dict:
    """Valide l'échantillon, crée un scan par page (dans la file) et enregistre l'audit."""
    pages = valider_echantillon(adresses)
    if scans.en_file() >= scans.FILE_MAX:
        raise scans.UrlRefusee("Trop d'analyses en attente : réessayez quand elles seront terminées.")
    audit_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    audit = {"id": audit_id, "site": site_de(pages[0]), "nom": (nom or "").strip()[:200], "pages": [],
             "cree_le": scans._maintenant()}
    scans._ecrire_json(_dossier(audit_id), "etat.json", audit)  # avant les scans : ils pointent vers l'audit
    audit["pages"] = [scans.enregistrer(url, audit=audit_id)["id"] for url in pages]
    scans._ecrire_json(_dossier(audit_id), "etat.json", audit)
    return audit


def lister() -> list[dict]:
    racine = scans.DONNEES / "audits"
    if not racine.exists():
        return []
    liste = []
    for d in racine.iterdir():
        try:
            liste.append(lire(d.name))
        except (KeyError, ValueError, OSError):
            continue
    return sorted(liste, key=lambda a: a["cree_le"], reverse=True)


def etats_pages(audit: dict) -> list[dict]:
    """État de chaque scan de l'audit, dans l'ordre de l'échantillon (un scan supprimé est ignoré)."""
    etats = []
    for scan_id in audit["pages"]:
        try:
            etats.append(scans.lire_etat(scan_id))
        except (KeyError, ValueError, OSError):
            continue
    return etats


def page_en_cours(etats: list[dict]) -> dict | None:
    """Page de l'audit en cours d'analyse : {numero, url, etape}, ou None."""
    for i, e in enumerate(etats, start=1):
        if e["statut"] == "en_cours":
            return {"numero": i, "url": e["url"], "etape": scans.etape(e)}
    return None


def avancement(etats: list[dict]) -> dict:
    """Statut de l'audit : terminé quand chaque page est terminée ou en échec."""
    faites = sum(1 for e in etats if e["statut"] in ("termine", "echec"))
    echecs = sum(1 for e in etats if e["statut"] == "echec")
    if faites < len(etats):
        statut = "en_cours" if any(e["statut"] == "en_cours" for e in etats) or faites else "en_attente"
    else:
        statut = "termine" if echecs < len(etats) else "echec"
    return {"statut": statut, "faites": faites, "total": len(etats), "echecs": echecs}


# --- Vue d'ensemble ------------------------------------------------------------------------------

def constats_communs(pages: list[dict]) -> list[dict]:
    """Constats regroupés par règle axe sur l'ensemble des pages. pages = [{"id", "url", "rapport"}].
    Une erreur présente sur toutes les pages vient souvent du gabarit commun (en-tête, menu, pied de page) :
    une seule correction règle alors toutes les pages."""
    groupes: dict[str, dict] = {}
    for p in pages:
        for c in p["rapport"].get("constats") or []:
            g = groupes.setdefault(c["regle_axe"], {
                "regle_axe": c["regle_axe"], "titre": c["titre"], "critere_rgaa": c["critere_rgaa"],
                "priorite": c["priorite"], "lien_rgaa": c.get("lien_rgaa"), "recommandation": c.get("recommandation"),
                "pages": [], "elements": 0})
            g["pages"].append({"id": p["id"], "url": p["url"], "constat": c["id"], "elements": c["nombre_elements"]})
            g["elements"] += c["nombre_elements"]
            if c["priorite"] < g["priorite"]:  # « P1 » < « P2 » : on garde la plus haute priorité
                g["priorite"] = c["priorite"]
    total = len(pages)
    for g in groupes.values():
        g["toutes_les_pages"] = total > 1 and len(g["pages"]) == total
    return sorted(groupes.values(), key=lambda g: (-len(g["pages"]), g["priorite"], -g["elements"]))


def couverture_site(pages: list[dict]) -> list[dict]:
    """Les 106 critères avec le pire résultat automatique de l'échantillon et les pages où axe a trouvé une erreur."""
    par_numero: dict[str, dict] = {}
    for p in pages:
        for c in p["rapport"].get("couverture_rgaa") or []:
            s = par_numero.setdefault(c["numero"], {**{k: c[k] for k in ("numero", "thematique", "intitule", "lien",
                                                                          "methode", "methode_fr")},
                                                    "resultat": c["resultat"], "pages_en_erreur": []})
            if ORDRE_RESULTAT.index(c["resultat"]) < ORDRE_RESULTAT.index(s["resultat"]):
                s["resultat"] = c["resultat"]
            s["resultat_fr"] = scans.audit_pages.RESULTATS_FR[s["resultat"]].replace("sur la page", "sur les pages")
            if c["resultat"] == "erreur":
                s["pages_en_erreur"].append(p["id"])
    return list(par_numero.values())


def statut_site(statuts: list[str | None]) -> str:
    """Statut d'un critère sur le site, à partir de ses statuts par page (None = pas encore évalué sur la page)."""
    if "non_conforme" in statuts:
        return "non_conforme"  # invalidé sur une page : invalidé sur le site, même si d'autres pages restent à évaluer
    if None in statuts:
        return grille.NON_EVALUE
    if "conforme" in statuts:
        return "conforme"
    return "non_applicable"  # non applicable sur toutes les pages


def statuts_site(grilles: list[dict], numeros: list[str]) -> dict[str, str]:
    """Statut sur le site de chaque critère, d'après les grilles de chaque page. grilles = [{"criteres": {…}}, …]."""
    resultat = {}
    for n in numeros:
        statuts = [(g.get("criteres", {}).get(n) or {}).get("statut") for g in grilles]
        resultat[n] = statut_site([s if s in grille.STATUTS else None for s in statuts])
    return resultat


def bilan_site(grilles: list[dict], numeros: list[str]) -> dict:
    """Taux du site et taux moyen, d'après les grilles de chaque page."""
    criteres = {n: {"statut": st} for n, st in statuts_site(grilles, numeros).items() if st != grille.NON_EVALUE}
    site = grille.bilan(criteres, len(numeros))
    par_page = [grille.bilan(g.get("criteres") or {}, len(numeros)) for g in grilles]
    taux = [b["taux_conformite"] for b in par_page if b["taux_conformite"] is not None]
    return {
        **site,
        "pages": len(grilles),
        "pages_evaluees": sum(1 for b in par_page if b["evalues"]),
        "pages_completes": sum(1 for b in par_page if b["evalues"] and not b["provisoire"]),
        "taux_moyen": round(sum(taux) / len(taux), 2) if taux else None,
        "taux_moyen_sur": len(taux),
        "regle_taux": "critère validé sur toutes les pages où il s'applique ÷ critères applicables sur au moins "
                      "une page ; taux moyen = moyenne des taux des pages (règles du RGAA)",
    }


def vue(audit: dict) -> dict:
    """Tout ce qu'affiche la page de l'audit et ce que contient son export."""
    etats = etats_pages(audit)
    av = avancement(etats)
    pages = []
    for e in etats:
        if e["statut"] != "termine":
            continue
        r = scans.lire_rapport(e["id"])
        pages.append({"id": e["id"], "url": e["url"], "titre": e.get("titre", ""), "rapport": r,
                      "grille": scans.lire_grille(e["id"])})
    couverture = couverture_site(pages)
    numeros = [c["numero"] for c in couverture]
    lignes = []
    for e in etats:
        ligne = {**e}
        p = next((p for p in pages if p["id"] == e["id"]), None)
        if p:
            ligne["bilan"] = grille.bilan(p["grille"].get("criteres") or {}, len(numeros))
        lignes.append(ligne)
    return {
        "audit": audit, "avancement": av, "lignes": lignes,
        "constats_communs": constats_communs(pages),
        "couverture": couverture,
        "bilan": bilan_site([p["grille"] for p in pages], numeros) if pages else None,
        "statuts_site": statuts_site([p["grille"] for p in pages], numeros) if pages else {},
    }


def pour_export(audit: dict, v: dict) -> dict:
    """Rapport de l'audit, en JSON : l'échantillon, le bilan du site et, pour chaque page, sa synthèse et sa grille."""
    pages = []
    for ligne in v["lignes"]:
        p = {"scan": ligne["id"], "url": ligne["url"], "statut": ligne["statut"], "titre": ligne.get("titre", "")}
        if ligne["statut"] == "termine":
            r = scans.lire_rapport(ligne["id"])
            p["synthese"] = r["synthese"]
            p["evaluation"] = grille.pour_export(scans.lire_grille(ligne["id"]), r.get("couverture_rgaa") or [])
        elif ligne.get("erreur"):
            p["erreur"] = ligne["erreur"]
        pages.append(p)
    return {
        "type_audit": "echantillon",
        "genere_le": scans._maintenant(),
        "site": audit["site"], "nom": audit.get("nom", ""), "cree_le": audit["cree_le"],
        "avancement": v["avancement"], "bilan": v["bilan"], "pages": pages,
        "evaluation_site": [{"numero": n, "statut": st} for n, st in v["statuts_site"].items() if st != grille.NON_EVALUE],
        "constats_communs": [{**g, "pages": [x["url"] for x in g["pages"]]} for g in v["constats_communs"]],
        "couverture_rgaa": v["couverture"],
    }
