"""VYNT Acces : application web.

Lancement local : python web/serveur.py, puis http://127.0.0.1:8000
Le rapport JSON reste la source : la page web en est une vue. L'export JSON le rend tel quel, avec en plus
le bloc « evaluation » quand la grille d'évaluation (grille.json) a été remplie.
"""
from __future__ import annotations

import hashlib
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI.parent / "scripts"))
import audits  # noqa: E402
import grille  # noqa: E402
import report  # noqa: E402  (aides de présentation partagées avec le rapport statique)
import scans  # noqa: E402

CRITERES_RGAA = len(scans.audit_pages.CRITERES)  # 106 en RGAA 4.1.2
FUSEAU = ZoneInfo(os.environ.get("VYNT_FUSEAU", "Europe/Paris"))
PRIORITES = {"P1": "À corriger en priorité", "P2": "À planifier", "P3": "Amélioration"}
STATUT_SCAN = {"en_attente": "En attente", "en_cours": "En cours", "termine": "Terminé", "echec": "Échec"}
STATUT_GRILLE_SITE = {**grille.STATUTS, grille.NON_EVALUE: "Non évalué"}
TON_GRILLE = {"conforme": "succes", "non_conforme": "erreur", "non_applicable": "neutre"}
TON_RESULTAT = {"erreur": "erreur", "a_verifier": "alerte", "indice": "alerte", "aucune_erreur": "succes",
                "non_applicable": "neutre", "sans_objet_probable": "neutre", "manuel": "neutre"}


@asynccontextmanager
async def cycle_de_vie(_app):
    scans.demarrer()
    yield


app = FastAPI(title="VYNT Acces", lifespan=cycle_de_vie, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ICI / "static"), name="static")
modeles = Jinja2Templates(directory=ICI / "templates")

# Version des fichiers statiques, ajoutée à leur adresse (?v=…) : après une mise à jour, le navigateur charge
# le nouveau app.js au lieu de garder l'ancien en cache (un vieux script ne suivrait pas les nouvelles pages).
VERSION_STATIQUE = hashlib.sha256(b"".join(
    (ICI / "static" / f).read_bytes() for f in ("app.js", "app.css", "vynt-ui/tokens.css"))).hexdigest()[:10]


def date_locale(iso: str | None, avec_heure: bool = True) -> str:
    if not iso:
        return ""
    d = datetime.fromisoformat(iso).astimezone(FUSEAU)
    return d.strftime("%d/%m/%Y à %H:%M" if avec_heure else "%d/%m/%Y")


def nombre(x) -> str:
    return report._num(x)


modeles.env.filters["date_locale"] = date_locale
modeles.env.filters["nombre"] = nombre
modeles.env.filters["taux"] = grille.taux_txt
modeles.env.globals.update(PRIORITES=PRIORITES, STATUT_SCAN=STATUT_SCAN, TON_RESULTAT=TON_RESULTAT,
                           ROLE_LABEL=report.ROLE_LABEL, STATUT_LABEL=report.STATUT_LABEL,
                           STATUTS_GRILLE=grille.STATUTS, TON_GRILLE=TON_GRILLE, NOTE_MAX=grille.NOTE_MAX,
                           PAGES_MAX=audits.PAGES_MAX, PAGES_MIN=audits.PAGES_MIN, VERSION_STATIQUE=VERSION_STATIQUE)


def arbre(lignes):
    """Lignes à plat (profondeur, libellé, détails) vers listes imbriquées, pour une arborescence en <ul>."""
    racines, pile = [], []
    for prof, lib, det in lignes:
        n = {"libelle": lib, "details": det, "enfants": []}
        del pile[prof:]
        (pile[-1]["enfants"] if pile else racines).append(n)
        pile.append(n)
    return racines


def _page(request: Request, modele: str, statut: int = 200, **ctx) -> HTMLResponse:
    return modeles.TemplateResponse(request, modele, ctx, status_code=statut)


def _etat_ou_404(scan_id: str) -> dict:
    try:
        return scans.lire_etat(scan_id)
    except KeyError:
        raise HTTPException(404, "Scan introuvable")


def _termine_ou_404(scan_id: str) -> dict:
    e = _etat_ou_404(scan_id)
    if e["statut"] != "termine":
        raise HTTPException(404, "Rapport pas encore disponible")
    return e


def _bilan(scan_id: str, r: dict) -> dict:
    return grille.bilan(scans.lire_grille(scan_id)["criteres"], len(r.get("couverture_rgaa") or []))


@app.exception_handler(HTTPException)
async def erreur_http(request: Request, exc: HTTPException):
    if request.url.path.endswith(".json") or request.url.path.endswith("/etat"):
        return JSONResponse({"erreur": exc.detail}, status_code=exc.status_code)
    return _page(request, "erreur.html", statut=exc.status_code, titre_page="Page introuvable" if exc.status_code == 404 else "Erreur",
                 message=exc.detail)


def _scans_simples() -> list[dict]:
    """Scans lancés seuls : les pages d'un audit multi-pages se consultent depuis leur audit."""
    return [e for e in scans.lister() if not e.get("audit")]


def _audit_ou_404(audit_id: str) -> dict:
    try:
        return audits.lire(audit_id)
    except KeyError:
        raise HTTPException(404, "Audit introuvable")


def _audit_de(etat: dict) -> dict | None:
    """Audit dont le scan fait partie, ou None."""
    try:
        return audits.lire(etat["audit"]) if etat.get("audit") else None
    except KeyError:
        return None


@app.get("/", response_class=HTMLResponse)
def accueil(request: Request):
    return _page(request, "accueil.html", titre_page="Analyser une page", recents=_scans_simples()[:5])


@app.post("/scans")
def lancer(request: Request, url: str = Form("")):
    try:
        etat = scans.creer(url)
    except scans.UrlRefusee as e:
        return _page(request, "accueil.html", statut=422, titre_page="Erreur : analyser une page",
                     recents=_scans_simples()[:5], erreur=str(e), saisie=url)
    return RedirectResponse(f"/scans/{etat['id']}", status_code=303)


@app.get("/scans/{scan_id}", response_class=HTMLResponse)
def voir(request: Request, scan_id: str):
    etat = _etat_ou_404(scan_id)
    if etat["statut"] != "termine":
        titre = {"en_attente": "Analyse en attente", "en_cours": "Analyse en cours", "echec": "Analyse échouée"}[etat["statut"]]
        return _page(request, "en_cours.html", titre_page=titre, etat=etat, audit=_audit_de(etat),
                     etape=scans.etape(etat), ETAPES=scans.audit_pages.ETAPES,
                     etape_echec=next((e[1] for e in scans.audit_pages.ETAPES if e[0] == etat.get("etape_echec")), None))
    r = scans.lire_rapport(scan_id)
    return _page(request, "rapport.html", titre_page=f"Rapport : {etat.get('titre') or etat['url']}", etat=etat, r=r,
                 audit=_audit_de(etat),
                 evaluation=scans.lire_grille(scan_id)["criteres"], bilan=_bilan(scan_id, r),
                 structure=arbre(report.lignes_structure(r)),
                 contrastes=report.contrastes_a_afficher(r),
                 couverture=report.couverture_par_thematique(r),
                 phrase_couverture=report.phrase_couverture(r["synthese"]).replace("**", ""),
                 comment_verifier=report._comment_verifier,
                 cible_txt=report._cible_txt, taille_txt=report._taille_txt,
                 base_fichiers=f"/scans/{scan_id}/fichiers/")


@app.post("/scans/{scan_id}/relancer")
def relancer(scan_id: str):
    _etat_ou_404(scan_id)
    try:
        scans.relancer(scan_id)
    except scans.UrlRefusee as e:
        raise HTTPException(409, str(e))
    return RedirectResponse(f"/scans/{scan_id}", status_code=303)


@app.get("/scans/{scan_id}/etat")
def etat(scan_id: str):
    e = _etat_ou_404(scan_id)
    return {"statut": e["statut"], "libelle": STATUT_SCAN[e["statut"]], "erreur": e.get("erreur"),
            "etape": scans.etape(e), "debut": e.get("debut") if e["statut"] == "en_cours" else None}


@app.get("/scans/{scan_id}/grille", response_class=HTMLResponse)
def voir_grille(request: Request, scan_id: str, suggestions: int = 0, enregistre: int = 0, ouvert: int = 0):
    etat = _termine_ou_404(scan_id)
    r = scans.lire_rapport(scan_id)
    couverture = r.get("couverture_rgaa") or []
    if not couverture:
        raise HTTPException(404, "Ce rapport n'a pas la couverture des critères RGAA")
    g = scans.lire_grille(scan_id)
    reponses = g["criteres"]
    sugg = grille.suggestions(couverture)
    evalues = {n for n, v in reponses.items() if v["statut"] in grille.STATUTS}
    a_cocher = {n: s["statut"] for n, s in sugg.items() if n not in evalues} if suggestions else {}
    return _page(request, "grille.html", titre_page=f"Grille d'évaluation : {etat.get('titre') or etat['url']}",
                 etat=etat, audit=_audit_de(etat), r=r, couverture=report.couverture_par_thematique(r), reponses=reponses,
                 sugg=sugg, a_cocher=a_cocher, bilan=_bilan(scan_id, r), reponses_modifiees_le=g["modifie_le"],
                 sugg_restantes=sum(1 for n in sugg if n not in evalues),
                 enregistre=bool(enregistre), ouvert=ouvert)


@app.post("/scans/{scan_id}/grille")
async def enregistrer_grille(request: Request, scan_id: str):
    _termine_ou_404(scan_id)
    couverture = scans.lire_rapport(scan_id).get("couverture_rgaa") or []
    formulaire = await request.form()
    try:
        criteres = grille.lire_formulaire(formulaire, couverture, scans.lire_grille(scan_id)["criteres"])
    except grille.SaisieRefusee as e:
        raise HTTPException(400, str(e))
    scans.ecrire_grille(scan_id, criteres)
    # Retour au même endroit : la thématique dont on a cliqué le bouton « Enregistrer » reste ouverte, et le message
    # de confirmation y est placé. L'ancre #confirmation y amène aussi sans JavaScript (le message peut prendre le focus).
    try:
        ouvert = max(0, int(formulaire.get("retour") or 0))
    except ValueError:
        ouvert = 0
    theme = f"&ouvert={ouvert}" if ouvert else ""
    return RedirectResponse(f"/scans/{scan_id}/grille?enregistre=1{theme}#confirmation", status_code=303)


@app.get("/scans/{scan_id}/rapport.json")
def export_json(scan_id: str):
    e = _termine_ou_404(scan_id)
    hote = (urlsplit(e["url"]).hostname or "page").replace(".", "-")
    nom = f"vynt-acces-{hote}-{e['id'][:8]}.json"
    r = scans.lire_rapport(scan_id)
    evaluation = grille.pour_export(scans.lire_grille(scan_id), r.get("couverture_rgaa") or [])
    if evaluation:
        r["evaluation"] = evaluation
    return JSONResponse(r, headers={"Content-Disposition": f'attachment; filename="{nom}"'})


@app.get("/scans/{scan_id}/fichiers/{chemin:path}")
def fichier_scan(scan_id: str, chemin: str):
    _termine_ou_404(scan_id)  # une analyse arrêtée (échec) ne montre jamais ses captures
    if not chemin.endswith(".png"):
        raise HTTPException(404, "Fichier introuvable")
    try:
        return FileResponse(scans.fichier(scan_id, chemin), media_type="image/png")
    except KeyError:
        raise HTTPException(404, "Fichier introuvable")


# --- Audit multi-pages ---------------------------------------------------------------------------

@app.get("/audits/nouveau", response_class=HTMLResponse)
def nouvel_audit(request: Request):
    return _page(request, "audit_nouveau.html", titre_page="Auditer plusieurs pages d'un site")


@app.post("/audits/proposer", response_class=HTMLResponse)
def proposer_echantillon(request: Request, accueil: str = Form("")):
    try:
        if not accueil.strip():
            raise scans.UrlRefusee("Indiquez l'adresse de la page d'accueil du site.")
        proposition = audits.proposer(accueil)
    except scans.UrlRefusee as e:
        return _page(request, "audit_nouveau.html", statut=422, titre_page="Erreur : auditer plusieurs pages d'un site",
                     erreur_accueil=str(e), accueil=accueil)
    except Exception as e:  # page injoignable, délai dépassé, navigateur absent : même message que pour un scan
        return _page(request, "audit_nouveau.html", statut=422, titre_page="Erreur : auditer plusieurs pages d'un site",
                     erreur_accueil=scans._message_erreur(e).replace("Le scan a échoué", "La lecture de l'accueil a échoué"),
                     accueil=accueil)
    return _page(request, "audit_proposition.html", titre_page=f"Échantillon proposé : {proposition['site']}",
                 p=proposition)


@app.post("/audits")
def lancer_audit(request: Request, pages: list[str] = Form([]), adresses: str = Form(""), nom: str = Form("")):
    liste = [u for u in pages if u.strip()] + audits.lire_liste(adresses)
    try:
        audit = audits.creer(liste, nom)
    except scans.UrlRefusee as e:
        return _page(request, "audit_nouveau.html", statut=422, titre_page="Erreur : auditer plusieurs pages d'un site",
                     erreur=str(e), saisie="\n".join(liste), nom=nom)
    return RedirectResponse(f"/audits/{audit['id']}", status_code=303)


@app.get("/audits/{audit_id}", response_class=HTMLResponse)
def voir_audit(request: Request, audit_id: str):
    audit = _audit_ou_404(audit_id)
    v = audits.vue(audit)
    couverture = {}
    for c in v["couverture"]:
        couverture.setdefault(c["thematique"], []).append(c)
    numeros_ligne = {ligne["id"]: i for i, ligne in enumerate(v["lignes"], start=1)}
    return _page(request, "audit.html", titre_page=f"Audit de site : {audit.get('nom') or audit['site']}",
                 audit=audit, v=v, av=v["avancement"], bilan=v["bilan"], couverture=couverture,
                 en_cours=audits.page_en_cours(audits.etats_pages(audit)),
                 numeros_ligne=numeros_ligne, statuts_site=v["statuts_site"], STATUT_GRILLE_SITE=STATUT_GRILLE_SITE)


@app.get("/audits/{audit_id}/etat")
def etat_audit(audit_id: str):
    etats = audits.etats_pages(_audit_ou_404(audit_id))
    av = audits.avancement(etats)
    return {**av, "libelle": STATUT_SCAN[av["statut"]], "en_cours": audits.page_en_cours(etats)}


@app.get("/audits/{audit_id}/rapport.json")
def export_audit(audit_id: str):
    audit = _audit_ou_404(audit_id)
    nom = f"vynt-acces-audit-{audit['site'].replace('.', '-')}-{audit['id'][:8]}.json"
    return JSONResponse(audits.pour_export(audit, audits.vue(audit)),
                        headers={"Content-Disposition": f'attachment; filename="{nom}"'})


@app.get("/historique", response_class=HTMLResponse)
def historique(request: Request):
    liste = _scans_simples()
    for e in liste:
        if e["statut"] == "termine":
            criteres = scans.lire_grille(e["id"])["criteres"]
            e["bilan"] = grille.bilan(criteres, CRITERES_RGAA) if criteres else None
    liste_audits = []
    for a in audits.lister():
        etats = audits.etats_pages(a)
        liste_audits.append({**a, "avancement": audits.avancement(etats)})
    return _page(request, "historique.html", titre_page="Historique des scans", liste=liste, audits=liste_audits)


@app.get("/sante")
def sante():
    return Response("ok", media_type="text/plain")
