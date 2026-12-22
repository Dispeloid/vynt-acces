#!/usr/bin/env python3
"""Tests de l'application web (FastAPI). Pas de navigateur : le moteur de scan est remplacé par un faux
qui rejoue les fixtures de tests/ (vrai scan de tests/pages/manuel.html)."""
import html, json, os, re, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DONNEES = Path(tempfile.mkdtemp(prefix="vynt-web-"))
os.environ["VYNT_DONNEES"] = str(DONNEES)
sys.path.insert(0, str(ROOT / "web"))
sys.path.insert(0, str(ROOT / "scripts"))

from fastapi.testclient import TestClient  # noqa: E402
import audit_pages  # noqa: E402
import audits  # noqa: E402
import echantillon  # noqa: E402
import random  # noqa: E402
import grille  # noqa: E402
import reseau  # noqa: E402
import scans  # noqa: E402
from app import app  # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082")


def faux_moteur(url, dossier, progres=None):
    axe = json.loads((ROOT / "tests" / "axe-fixture-manuel.json").read_text(encoding="utf-8"))
    manuel = json.loads((ROOT / "tests" / "manuel-fixture.json").read_text(encoding="utf-8"))
    for a in manuel["clavier"]["arrets"]:
        for k in ("capture_focus", "capture_sans_focus"):
            if a.get(k):
                (dossier / a[k]).parent.mkdir(parents=True, exist_ok=True)
                (dossier / a[k]).write_bytes(PNG)
    (dossier / "etat-interne.json").write_text("{}", encoding="utf-8")  # fichier non image, ne doit pas être servi
    info = {"url_demandee": url, "url_finale": url, "titre": "Page de test", "statut_http": 200}
    rapport = audit_pages.build_report(axe, info, manuel=manuel)
    (dossier / scans.RAPPORT).write_text(json.dumps(rapport, ensure_ascii=False), encoding="utf-8")
    return rapport


def moteur_sans_navigateur(url, dossier, progres=None):
    raise RuntimeError("BrowserType.launch: Executable doesn't exist at C:\\Users\\x\\ms-playwright\\chrome-headless-shell.exe\n"
                       "Looks like Playwright was just installed or updated. Please run: playwright install")


def moteur_en_panne(url, dossier, progres=None):
    if progres:
        progres("navigateur")
        progres("chargement")
    raise RuntimeError("Page.goto: net::ERR_NAME_NOT_RESOLVED at " + url)


def tester_reseau():
    """Garde du réseau local (installation partagée sur un réseau). Sans navigateur ni DNS public."""
    for ip in ("127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.0.10", "169.254.169.254", "100.64.0.1", "0.0.0.0",
               "224.0.0.1", "::1", "fe80::1", "fd00::1", "::ffff:192.168.0.10"):
        assert reseau.ip_interdite(ip), ip
    for ip in ("1.1.1.1", "8.8.8.8", "2606:4700:4700::1111"):
        assert not reseau.ip_interdite(ip), ip
    # Écritures d'IP que le navigateur ramène à 127.0.0.1 : refusées elles aussi
    for url in ("http://localhost:8000/", "http://2130706433/", "http://0x7f.1/", "http://0177.0.0.1/", "http://127.1/"):
        assert reseau.url_interdite(url) in ("127.0.0.1", "::1"), url
    assert reseau.url_interdite("ws://[::1]:9000/") == "::1"
    assert reseau.url_interdite("https://1.1.1.1/") is None and reseau.url_interdite("data:image/png;base64,AA") is None
    assert not reseau.blocage_actif(), "autorisé par défaut (usage sur sa propre machine)"
    os.environ["VYNT_ADRESSES_PRIVEES"] = "refuser"
    assert reseau.blocage_actif()
    del os.environ["VYNT_ADRESSES_PRIVEES"]
    msg = scans._message_erreur(reseau.AdresseInterdite(reseau.message("10.0.0.1")))
    assert msg.startswith("Cette adresse mène au réseau local") and "10.0.0.1" in msg


LIENS_ACCUEIL = [{"href": "/contact", "texte": "Nous écrire"}, {"href": "/mon-compte", "texte": "Espace client"},
                 {"href": "https://www.exemple.fr/infos/mentions-legales.html", "texte": "Infos"},
                 {"href": "/a11y", "texte": "Accessibilité : partiellement conforme"}, {"href": "/guide.pdf", "texte": "Guide"},
                 {"href": "mailto:a@exemple.fr", "texte": "Écrire"}, {"href": "https://autre.fr/", "texte": "Partenaire"},
                 {"href": "javascript:void(0)", "texte": "Menu"}, {"href": "/blog", "texte": "Blog"},
                 {"href": "/blog#haut", "texte": "Blog"}, {"href": "/produits", "texte": "Produits"}, {"href": "/", "texte": "Accueil"}]


def tester_echantillon():
    """Audit multi-pages : choix de l'échantillon et règles du RGAA pour le taux du site, sans navigateur."""
    refus = lambda adresses: (lambda: audits.valider_echantillon(adresses))
    def message(f):
        try:
            f()
        except scans.UrlRefusee as e:
            return str(e)
        raise AssertionError("échantillon accepté à tort")
    assert "au moins 2 pages" in message(refus(["https://exemple.fr"]))
    assert "au moins 2 pages" in message(refus(["exemple.fr/a", "https://exemple.fr/a#haut"])), "ancre : même page"
    assert "Ligne 2" in message(refus(["exemple.fr", "javascript:alert(1)"]))
    assert "pas sur le site exemple.fr" in message(refus(["exemple.fr", "autre.fr/contact"]))
    assert "20 pages au plus" in message(refus([f"exemple.fr/{i}" for i in range(21)]))
    assert audits.valider_echantillon(["exemple.fr", "https://www.exemple.fr/contact#form", "exemple.fr/"]) == \
        ["https://exemple.fr/", "https://www.exemple.fr/contact"], "www. = même site, doublons retirés"
    assert audits.lire_liste("  a\n\n b \r\n") == ["a", "b"]

    # Proposition depuis l'accueil : pages exigées repérées, fichiers et autres sites écartés, 10 % au hasard
    pr = echantillon.proposer("https://exemple.fr/", LIENS_ACCUEIL, random.Random(1))
    trouve = {e["cle"]: (e["page"] or {}).get("url") for e in pr["exigees"]}
    assert trouve == {"contact": "https://exemple.fr/contact", "mentions": "https://www.exemple.fr/infos/mentions-legales.html",
                      "accessibilite": "https://exemple.fr/a11y", "plan": None, "aide": None,
                      "authentification": "https://exemple.fr/mon-compte"}, trouve
    assert len(pr["hasard"]) == 1, "5 pages (accueil + 4 exigées) : 10 % arrondi au-dessus = 1"
    assert {p["url"] for p in pr["hasard"] + pr["autres"]} == {"https://exemple.fr/blog", "https://exemple.fr/produits"}
    assert echantillon.proposer("https://exemple.fr/", [])["hasard"] == []
    pr = echantillon.proposer("https://exemple.fr/", [
        {"href": "/notions-accessibilite-numerique", "texte": "Notions d'accessibilité", "zone": "navigation"},
        {"href": "/infos/a11y", "texte": "Accessibilité : partiellement conforme", "zone": "pied de page"}])
    assert pr["exigees"][2]["page"]["url"] == "https://exemple.fr/infos/a11y", "la mention du pied de page l'emporte"
    assert echantillon.nettoyer("../a/b?x=1#y", "https://exemple.fr/c/d") == "https://exemple.fr/a/b?x=1"

    # Statut d'un critère sur le site
    st = audits.statut_site
    assert st(["conforme", "non_conforme", None]) == "non_conforme", "une page non conforme invalide le critère"
    assert st(["conforme", "non_applicable"]) == "conforme", "non applicable sur une page : ne bloque pas"
    assert st(["conforme", None]) == "non_evalue"
    assert st(["non_applicable", "non_applicable"]) == "non_applicable", "non applicable sur toutes les pages"

    # Taux du site et taux moyen : 1.1 conforme partout, 3.2 conforme puis non conforme, 4.1 NA partout
    g1 = {"criteres": {"1.1": {"statut": "conforme"}, "3.2": {"statut": "conforme"}, "4.1": {"statut": "non_applicable"}}}
    g2 = {"criteres": {"1.1": {"statut": "conforme"}, "3.2": {"statut": "non_conforme"}, "4.1": {"statut": "non_applicable"}}}
    b = audits.bilan_site([g1, g2], ["1.1", "3.2", "4.1"])
    assert b["compte"] == {"conforme": 1, "non_conforme": 1, "non_applicable": 1, "non_evalue": 0}
    assert b["taux_conformite"] == 50.0 and not b["provisoire"], "1 validé ÷ 2 applicables"
    assert b["taux_moyen"] == 75.0 and b["taux_moyen_sur"] == 2, "moyenne de 100 % et 50 %"
    assert b["pages_completes"] == 2
    b = audits.bilan_site([g1, {"criteres": {}}], ["1.1", "3.2", "4.1"])
    assert b["provisoire"] and b["taux_moyen_sur"] == 1 and b["pages_evaluees"] == 1

    # Avancement
    av = audits.avancement
    assert av([{"statut": "termine"}, {"statut": "en_attente"}])["statut"] == "en_cours"
    assert av([{"statut": "en_attente"}] * 2)["statut"] == "en_attente"
    assert av([{"statut": "termine"}, {"statut": "echec"}]) == {"statut": "termine", "faites": 2, "total": 2, "echecs": 1}
    assert av([{"statut": "echec"}] * 2)["statut"] == "echec"


def main():
    tester_reseau()
    tester_echantillon()
    # Un scan resté « en cours » après un arrêt du serveur est marqué en échec au démarrage
    scans._ecrire_etat({"id": "20260101-000000-abcdef", "url": "https://exemple.fr", "statut": "en_cours",
                        "cree_le": "2026-01-01T00:00:00+00:00"})
    scans.moteur = faux_moteur
    with TestClient(app) as client:
        assert scans.lire_etat("20260101-000000-abcdef")["statut"] == "echec", "scan interrompu non marqué en échec"

        r = client.get("/")
        assert r.status_code == 200 and '<label class="vynt-field__label champ__etiquette" for="url">' in r.text
        assert '<html lang="fr">' in r.text and 'href="#contenu"' in r.text, "langue et lien d'évitement"
        import app as appli
        assert f'src="/static/app.js?v={appli.VERSION_STATIQUE}"' in r.text and f'app.css?v={appli.VERSION_STATIQUE}"' in r.text, \
            "adresse versionnée : pas de vieux script en cache après une mise à jour"
        assert client.get(f"/static/app.js?v={appli.VERSION_STATIQUE}").status_code == 200

        # URL refusées : schéma autre que http(s), vide, identifiants dans l'adresse
        for mauvaise, attendu in (("file:///etc/passwd", "http:// ou https://"), ("javascript:alert(1)", "http:// ou https://"),
                                  ("", "Indiquez l'adresse"), ("https://moi:secret@exemple.fr", "identifiant")):
            r = client.post("/scans", data={"url": mauvaise})
            assert r.status_code == 422, mauvaise
            t = html.unescape(r.text)
            assert attendu in t and 'aria-invalid="true"' in t and "url-erreur" in t, mauvaise
            assert "<title>Erreur : " in t, "le titre de la page signale l'erreur"
        # Installation partagée : adresses du réseau local refusées dès le formulaire
        os.environ["VYNT_ADRESSES_PRIVEES"] = "refuser"
        for interne in ("http://192.168.0.10", "localhost:8080", "http://[::1]/", "http://2130706433/", "http://100.64.0.1"):
            r = client.post("/scans", data={"url": interne})
            assert r.status_code == 422 and "réseau local" in html.unescape(r.text), interne
        del os.environ["VYNT_ADRESSES_PRIVEES"]
        assert len(scans.lister()) == 1, "aucun scan ne doit être créé pour une URL refusée"

        # Scan réussi : redirection, puis rapport
        r = client.post("/scans", data={"url": "exemple.fr/contact"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/scans/")
        scan_id = r.headers["location"].rsplit("/", 1)[1]
        scans.attendre()
        assert client.get(f"/scans/{scan_id}/etat").json()["statut"] == "termine"
        assert scans.lire_etat(scan_id)["url"] == "https://exemple.fr/contact", "https:// ajouté si absent"
        page = html.unescape(client.get(f"/scans/{scan_id}").text)
        assert "<h1>Rapport d'accessibilité</h1>" in page
        assert 'id="couverture"' in page and 'id="matiere"' in page and "Comment vérifier" in page
        assert page.count('class="critere"') == 106, "les 106 critères sont affichés"
        assert "Aucun changement à l'écran" in page, "le bouton sans focus visible apparaît dans le parcours clavier"
        assert f'src="/scans/{scan_id}/fichiers/captures/focus-06.png"' in page

        # Export JSON : le fichier stocké, tel quel, en téléchargement
        r = client.get(f"/scans/{scan_id}/rapport.json")
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        assert "vynt-acces-exemple-fr-" in r.headers["content-disposition"]
        assert r.json() == scans.lire_rapport(scan_id), "sans grille remplie, l'export est le rapport tel quel"

        # Grille d'évaluation : l'outil propose, la personne décide
        rap = scans.lire_rapport(scan_id)
        sugg = grille.suggestions(rap["couverture_rgaa"])
        assert len(sugg) == 19 and {s["statut"] for s in sugg.values()} == {"non_applicable"}, "17 sans objet + 2 NA"
        assert grille.suggestion({"resultat": "erreur", "constats": ["A11Y-001"]})["statut"] == "non_conforme"
        assert all(grille.suggestion({"resultat": x}) is None for x in ("aucune_erreur", "a_verifier", "indice", "manuel")), \
            "jamais « conforme », et rien quand l'outil ne sait pas"
        page = html.unescape(client.get(f"/scans/{scan_id}/grille").text)
        assert page.count('<fieldset class="verdict"') == 106 and page.count("<legend") == 106
        assert page.count('value="non_evalue" checked') == 106, "rien n'est coché d'office"
        assert "Cocher les 19 suggestion(s)" in page and "Il ne propose jamais « conforme »" in page
        page = html.unescape(client.get(f"/scans/{scan_id}/grille?suggestions=1").text)
        assert page.count('value="non_evalue" checked') == 106 - 19 and page.count('value="non_applicable" checked') == 19
        assert "data-modifie" in page and "19 suggestion(s) cochée(s), pas encore enregistrée(s)" in page
        assert not scans.lire_grille(scan_id)["criteres"], "cocher les suggestions n'enregistre rien"

        # Enregistrement : retour à la thématique du bouton cliqué ; les non applicables ne comptent pas dans le taux
        r = client.post(f"/scans/{scan_id}/grille", follow_redirects=False, data={
            "statut-1.1": "conforme", "statut-3.2": "conforme", "statut-4.1": "non_applicable",
            "statut-11.1": "non_conforme", "note-11.1": "Champ <b>nom</b> sans étiquette", "statut-99.9": "conforme",
            "retour": "11"})
        assert r.status_code == 303 and r.headers["location"].endswith("?enregistre=1&ouvert=11#confirmation")
        brut = client.get(r.headers["location"]).text
        assert "&lt;b&gt;nom&lt;/b&gt;" in brut and "<b>nom</b>" not in brut, "note échappée"
        page = html.unescape(brut)
        assert "Grille enregistrée : 4 critère(s) évalué(s) sur 106." in page and 'id="theme-11" open' in page
        assert "66,7 %" in page and "taux de conformité provisoire" in page, "2 conformes ÷ 3 applicables"
        assert "Cocher les 18 suggestion(s)" in page, "4.1 évalué : sa suggestion n'est plus proposée"
        assert set(scans.lire_grille(scan_id)["criteres"]) == {"1.1", "3.2", "4.1", "11.1"}, "critère inconnu ignoré"

        # Un formulaire partiel garde les autres réponses ; « non évalué » efface
        client.post(f"/scans/{scan_id}/grille", data={"statut-1.1": "non_evalue", "note-1.1": ""})
        b = grille.bilan(scans.lire_grille(scan_id)["criteres"], 106)
        assert b["compte"] == {"conforme": 1, "non_conforme": 1, "non_applicable": 1, "non_evalue": 103}
        assert b["taux_conformite"] == 50.0 and b["provisoire"]
        assert grille.taux_txt(100.0) == "100 %" and grille.taux_txt(200 / 3) == "66,7 %" and grille.taux_txt(None) == "—"
        assert grille.bilan({}, 106)["taux_conformite"] is None

        # Réponses refusées : rien n'est enregistré
        avant = scans.lire_grille(scan_id)
        assert client.post(f"/scans/{scan_id}/grille", data={"statut-1.1": "parfait"}).status_code == 400
        assert client.post(f"/scans/{scan_id}/grille", data={"statut-1.1": "conforme", "note-1.1": "x" * 2001}).status_code == 400
        assert scans.lire_grille(scan_id) == avant

        # Le rapport, l'historique et l'export montrent l'évaluation
        page = html.unescape(client.get(f"/scans/{scan_id}").text)
        assert "50 %" in page and page.count("Votre évaluation :") == 3 and "Reprendre la grille d'évaluation" in page
        assert "Note : Champ <b>nom</b> sans étiquette" in page
        assert "50 %" in html.unescape(client.get("/historique").text)
        ev = client.get(f"/scans/{scan_id}/rapport.json").json()["evaluation"]
        schema = json.loads((ROOT / "schemas" / "rapport.schema.json").read_text(encoding="utf-8"))["properties"]["evaluation"]
        assert set(schema["required"]) <= set(ev) and all(set(schema["properties"]["criteres"]["items"]["required"]) <= set(c) for c in ev["criteres"])
        assert ev["taux_conformite"] == 50.0 and ev["provisoire"] and ev["evalues"] == 3
        assert [c["numero"] for c in ev["criteres"]] == ["3.2", "4.1", "11.1"], "ordre officiel des critères"
        assert ev["criteres"][1]["suggestion"] == "non_applicable" and ev["criteres"][2]["note"] == "Champ <b>nom</b> sans étiquette"

        # Fichiers du scan : images seulement, sans sortir du dossier
        assert client.get(f"/scans/{scan_id}/fichiers/captures/focus-01.png").content == PNG
        assert client.get(f"/scans/{scan_id}/fichiers/etat-interne.json").status_code == 404
        assert client.get(f"/scans/{scan_id}/fichiers/..%2F..%2F..%2Fetc%2Fpasswd.png").status_code == 404
        assert client.get("/scans/..%2Fetc/etat").status_code == 404
        assert client.get("/scans/inconnu-123").status_code == 404

        # Scan en échec : message compréhensible et bouton pour relancer
        scans.moteur = moteur_en_panne
        r = client.post("/scans", data={"url": "https://site-introuvable.invalid"}, follow_redirects=False)
        id_echec = r.headers["location"].rsplit("/", 1)[1]
        scans.attendre()
        page = html.unescape(client.get(f"/scans/{id_echec}").text)
        assert "L'analyse a échoué" in page and "Le site est introuvable" in page and "Relancer l'analyse" in page
        assert client.get(f"/scans/{id_echec}/rapport.json").status_code == 404
        (DONNEES / "scans" / id_echec / "capture.png").write_bytes(PNG)
        assert client.get(f"/scans/{id_echec}/fichiers/capture.png").status_code == 404, \
            "une analyse arrêtée ne montre pas ses captures (elles pourraient venir du réseau local)"
        assert client.get(f"/scans/{id_echec}/grille").status_code == 404
        assert client.post(f"/scans/{id_echec}/grille", data={"statut-1.1": "conforme"}).status_code == 404

        assert "L'analyse s'est arrêtée pendant l'étape « Chargement de la page »." in page

        # Analyse en cours : étape, explication, liste des 9 étapes, barre de progression, sans recharger la page
        id_cours = "20261221-100000-cafe01"
        scans._ecrire_etat({"id": id_cours, "url": "https://exemple.fr/long", "statut": "en_cours",
                            "cree_le": "2026-12-21T10:00:00+00:00", "debut": "2026-12-21T10:00:01+00:00"})
        progres = scans._suivi(scans.lire_etat(id_cours))
        progres("axe")
        page = html.unescape(client.get(f"/scans/{id_cours}").text)
        assert 'role="status" id="statut-scan">Étape 3 sur 9 : Tests automatiques</p>' in page
        assert "axe-core passe la page au crible" in page and page.count('class="etape"') == 9
        assert 'data-cle="axe" data-etat="en-cours" aria-current="step"' in page and 'data-cle="chargement" data-etat="fait"' in page
        assert 'value="2.5"' in page and 'data-depuis="2026-12-21T10:00:01+00:00"' in page and 'aria-hidden="true"></span>' in page
        progres("clavier", "Arrêt 5 sur 40 au plus.")
        e = client.get(f"/scans/{id_cours}/etat").json()
        assert e["etape"]["numero"] == 7 and e["etape"]["libelle"] == "Parcours au clavier" and e["etape"]["detail"] == "Arrêt 5 sur 40 au plus."
        assert e["debut"] == "2026-12-21T10:00:01+00:00"
        assert scans.lire_etat(id_cours)["etape_depuis"], "heure de début de l'étape enregistrée"
        assert scans.etape({"statut": "termine", "etape": "axe"}) is None and scans.etape({"statut": "en_cours"}) is None
        assert [c for c, _l, _e in audit_pages.ETAPES][-1] == "rapport"
        page = html.unescape(client.get("/").text)
        assert "data-suivi" not in page
        scans._ecrire_etat({**scans.lire_etat(id_cours), "statut": "echec", "erreur": "Arrêt pour le test."})

        # Chromium de Playwright absent (après un pip install) : le message donne la commande à lancer
        scans.moteur = moteur_sans_navigateur
        r = client.post("/scans", data={"url": "https://exemple.fr"}, follow_redirects=False)
        scans.attendre()
        page = html.unescape(client.get(r.headers["location"]).text)
        assert "python -m playwright install chromium" in page and "Executable" not in page

        # Historique et accueil
        page = client.get("/historique").text
        assert page.count("<tr>") == 1 + 5, "en-tête + 5 analyses"
        assert 'aria-current="page"' in page
        assert client.get("/sante").text == "ok"

        # Proposition de l'échantillon depuis l'accueil (lecture des liens remplacée : pas de navigateur)
        audits.lecteur = lambda url: {"url_finale": url, "titre": "Accueil d'exemple", "liens": LIENS_ACCUEIL}
        r = client.post("/audits/proposer", data={"accueil": "exemple.fr"})
        page = html.unescape(r.text)
        assert r.status_code == 200 and "<h1>Échantillon proposé pour exemple.fr</h1>" in page
        assert page.count('name="pages"') == 7 and page.count(" checked>") == 6, "accueil + 4 exigées + 1 au hasard cochées"
        assert "Plan du site : pas trouvée dans les liens de l'accueil" in page and "guide.pdf" not in page
        assert 'value="https://exemple.fr/contact" checked' in page
        assert "aucun lien vers d'autres pages" not in page
        audits.lecteur = lambda url: {"url_finale": url, "titre": "Vérification", "liens": []}
        page = html.unescape(client.post("/audits/proposer", data={"accueil": "exemple.fr"}).text)
        assert "aucun lien vers d'autres pages du site" in page and page.count('name="pages"') == 1
        audits.lecteur = lambda url: {"url_finale": "https://ailleurs.fr/", "liens": []}
        r = client.post("/audits/proposer", data={"accueil": "exemple.fr"})
        assert r.status_code == 422 and "redirige vers un autre site (ailleurs.fr)" in html.unescape(r.text)
        assert 'id="accueil-erreur"' in r.text and 'aria-invalid="true"' in r.text
        def lecteur_en_panne(url):
            raise RuntimeError("Page.goto: net::ERR_NAME_NOT_RESOLVED at " + url)
        audits.lecteur = lecteur_en_panne
        r = client.post("/audits/proposer", data={"accueil": "site-introuvable.invalid"})
        assert r.status_code == 422 and "Le site est introuvable" in html.unescape(r.text)
        assert client.post("/audits/proposer", data={"accueil": "file:///etc/passwd"}).status_code == 422
        assert not audits.lister(), "proposer ne lance rien"

        # Audit multi-pages : trois pages du même site, dont une en échec
        def moteur_mixte(url, dossier, progres=None):
            if url.endswith("/panne"):
                return moteur_en_panne(url, dossier, progres)
            axe = json.loads((ROOT / "tests" / "axe-fixture.json").read_text(encoding="utf-8"))  # 3 constats
            rapport = audit_pages.build_report(axe, {"url_demandee": url, "url_finale": url, "titre": "Page " + url,
                                                     "statut_http": 200})
            (dossier / scans.RAPPORT).write_text(json.dumps(rapport, ensure_ascii=False), encoding="utf-8")
            return rapport
        scans.moteur = moteur_mixte
        page = html.unescape(client.get("/audits/nouveau").text)
        assert '<label class="vynt-field__label champ__etiquette" for="adresses">' in page and "10 % de l'échantillon" in page
        assert 'action="/audits/proposer" novalidate data-attente>' in page and "data-attente-message hidden" in page
        r = client.post("/audits", data={"adresses": "exemple.fr\nautre.fr"})
        assert r.status_code == 422 and "pas sur le site exemple.fr" in html.unescape(r.text) and 'aria-invalid="true"' in r.text
        assert "exemple.fr\nautre.fr" in r.text, "la saisie est gardée"
        r = client.post("/audits", follow_redirects=False,
                        data={"pages": ["https://exemple.fr/", "https://exemple.fr/contact"], "adresses": "exemple.fr/panne",
                              "nom": "Site d'exemple"})
        assert r.status_code == 303 and r.headers["location"].startswith("/audits/")
        audit_id = r.headers["location"].rsplit("/", 1)[1]
        scans.attendre()
        a = audits.lire(audit_id)
        assert len(a["pages"]) == 3 and a["site"] == "exemple.fr"
        assert all(scans.lire_etat(i)["audit"] == audit_id for i in a["pages"])
        assert client.get(f"/audits/{audit_id}/etat").json() == {"statut": "termine", "faites": 3, "total": 3, "echecs": 1,
                                                                  "libelle": "Terminé", "en_cours": None}
        page = html.unescape(client.get(f"/audits/{audit_id}").text)
        assert "<h1>Audit de site : Site d'exemple</h1>" in page and "1 page(s) sur 3 n'ont pas pu être analysées" in page
        assert "Sur toutes les pages" in page, "même erreur sur les deux pages analysées : gabarit commun"
        assert page.count('<details class="depliant theme">') == 13, "13 thématiques"
        assert "data-suivi" not in page, "audit terminé : plus de chargeur"
        assert audits.page_en_cours([{"statut": "termine", "url": "a"}, {"statut": "en_cours", "url": "b", "etape": "axe"}]) == \
            {"numero": 2, "url": "b", "etape": scans.etape({"statut": "en_cours", "etape": "axe"})}
        assert audits.page_en_cours([{"statut": "termine", "url": "a"}]) is None
        assert f'Page de l\'<a href="/audits/{audit_id}">audit de site Site d\'exemple</a>' in html.unescape(client.get(f"/scans/{a['pages'][0]}").text)

        # Grilles : 1.1 conforme sur les deux pages, 3.2 non conforme sur la seconde
        p1, p2, p3 = a["pages"]
        client.post(f"/scans/{p1}/grille", data={"statut-1.1": "conforme", "statut-3.2": "conforme"})
        client.post(f"/scans/{p2}/grille", data={"statut-1.1": "conforme", "statut-3.2": "non_conforme"})
        v = audits.vue(a)
        assert v["bilan"]["taux_conformite"] == 50.0 and v["bilan"]["taux_moyen"] == 75.0 and v["bilan"]["provisoire"]
        assert v["statuts_site"]["1.1"] == "conforme" and v["statuts_site"]["3.2"] == "non_conforme"
        page = html.unescape(client.get(f"/audits/{audit_id}").text)
        assert "50 %" in page and "75 %" in page and "taux de conformité du site provisoire" in page

        # Export : échantillon, bilan, synthèse et grille de chaque page
        r = client.get(f"/audits/{audit_id}/rapport.json")
        assert r.status_code == 200 and "vynt-acces-audit-exemple-fr-" in r.headers["content-disposition"]
        ex = r.json()
        assert ex["type_audit"] == "echantillon" and len(ex["pages"]) == 3 and ex["bilan"]["taux_conformite"] == 50.0
        assert ex["pages"][2]["statut"] == "echec" and "introuvable" in ex["pages"][2]["erreur"]
        assert ex["pages"][1]["evaluation"]["taux_conformite"] == 50.0 and len(ex["couverture_rgaa"]) == 106
        assert {"numero": "3.2", "statut": "non_conforme"} in ex["evaluation_site"]

        # Page en échec : relancée sous le même identifiant, elle garde sa place dans l'audit
        page = html.unescape(client.get(f"/scans/{p3}").text)
        assert f'action="/scans/{p3}/relancer"' in page and "Retour à l'audit" in page
        scans.moteur = faux_moteur
        assert client.post(f"/scans/{p3}/relancer", follow_redirects=False).status_code == 303
        scans.attendre()
        assert scans.lire_etat(p3)["statut"] == "termine" and "erreur" not in scans.lire_etat(p3)
        assert client.post(f"/scans/{p3}/relancer").status_code == 409, "une analyse réussie ne se relance pas"
        assert audits.vue(audits.lire(audit_id))["avancement"]["echecs"] == 0

        # Historique et accueil : l'audit est listé, ses pages n'encombrent pas la liste des analyses simples
        page = html.unescape(client.get("/historique").text)
        assert "Audits de site" in page and "Site d'exemple" in page and "3 / 3" in page
        assert page.count("<tr>") == 2 + 6, "en-têtes + 1 audit + 5 analyses simples"
        assert client.get("/audits/inconnu-123").status_code == 404 and client.get("/audits/..%2Fx").status_code == 404

    # Interface : aucune couleur ni taille en dur (règles du lint de VYNT UI), et chaque variable utilisée existe
    tokens = (ROOT / "web" / "static" / "vynt-ui" / "tokens.css").read_text(encoding="utf-8")
    definis = set(re.findall(r"(--[\w-]+)\s*:", tokens))
    for f in [ROOT / "web" / "static" / "app.css", ROOT / "web" / "static" / "app.js", *sorted((ROOT / "web" / "templates").glob("*.html"))]:
        texte = f.read_text(encoding="utf-8")
        sans_ancres = re.sub(r'href="#[^"]*"', "", texte)  # les ancres (#contenu) ne sont pas des couleurs
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", sans_ancres), f"couleur en dur dans {f.name}"
        assert not re.search(r"\b\d+(\.\d+)?px\b", texte), f"taille en px dans {f.name}"
        assert not re.search(r"var\(--(red|neutral|ambiance|error|warning|info|success)-[\w-]+\)", texte), f"primitive dans {f.name}"
        # --_nom : variable privée d'un composant VYNT UI (définie dans components.css), pas un token
        manquants = {v for v in re.findall(r"var\((--[\w-]+)", texte) if not v.startswith("--_")} - definis
        assert not manquants, f"{f.name} : variables absentes de tokens.css : {manquants}"

    print("Tests web OK : formulaire, URL refusées, scan en arrière-plan, rapport, export JSON, grille d'évaluation "
          "et taux RGAA, audit multi-pages, fichiers protégés, échec, historique, garde du réseau local, tokens VYNT UI.")


if __name__ == "__main__":
    main()
