#!/usr/bin/env python3
"""Tests de non-régression de VYNT Acces : chaque sortie doit respecter le schéma commun."""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

def run(args):
    r = subprocess.run([PY, *args], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ECHEC {' '.join(args)}\n{r.stderr}")
    return r.stdout

def check(rapport_path, attendu_constats=None):
    r = json.loads(Path(rapport_path).read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "schemas" / "rapport.schema.json").read_text(encoding="utf-8"))
    for k in schema["required"]:
        assert k in r, f"clé manquante : {k}"
    for c in r["constats"]:
        for k in schema["properties"]["constats"]["items"]["required"]:
            assert k in c, f"{c.get('id')} : champ manquant {k}"
        assert c["recommandation"] != c["titre"], f"{c['id']} : la recommandation répète le titre"
        assert c["confiance"] in ("élevée", "moyenne", "faible")
    assert r["synthese"]["constats"] == len(r["constats"]), "compte incohérent"
    if attendu_constats is not None:
        assert len(r["constats"]) == attendu_constats, f"{len(r['constats'])} constats, attendu {attendu_constats}"
    return r

def main():
    run(["scripts/audit_pages.py", "--axe-json", "tests/axe-fixture.json", "--out", "tests/out-page"])
    rp = check("tests/out-page/rapport-accessibilite.json", attendu_constats=3)
    run(["scripts/report.py", "tests/out-page/rapport-accessibilite.json", "--out", "tests/out-page"])
    assert "Plan d'action" in Path("tests/out-page/rapport.md").read_text(encoding="utf-8")

    # Contraste du texte : statuts AA (RGAA 3.2) et AAA (WCAG 1.4.6), sur un vrai résultat axe 4.10.3
    # produit à partir de tests/pages/contraste.html (voir README)
    run(["scripts/audit_pages.py", "--axe-json", "tests/axe-fixture-contraste.json", "--out", "tests/out-contraste"])
    rc = check("tests/out-contraste/rapport-accessibilite.json", attendu_constats=1)
    assert rc["constats"][0]["regle_axe"] == "color-contrast", "seul l'échec AA doit devenir un constat RGAA"
    assert not any(c["regle_axe"] == "color-contrast-enhanced" for c in rc["constats"]), "un échec AAA n'est pas un constat RGAA"
    st = {c["cible"][0]: c for c in rc["contrastes"]}
    attendu = {  # cible : (ratio, grand texte, seuil AA, statut AA, statut AAA)
        "#noir": (21, False, 4.5, "ok", "ok"),
        "#aa-seul": (4.54, False, 4.5, "ok", "echec"),
        "#echec": (2.84, False, 4.5, "echec", "echec"),
        "h1": (3.03, True, 3.0, "ok", "echec"),
        "#gras": (3.03, True, 3.0, "ok", "echec"),
    }
    for cible, (ratio, grand, seuil, aa, aaa) in attendu.items():
        c = st[cible]
        got = (c["ratio"], c["grand_texte"], c["seuil_aa"], c["statut_aa"], c["statut_aaa"])
        assert got == (ratio, grand, seuil, aa, aaa), f"{cible} : {got}, attendu {(ratio, grand, seuil, aa, aaa)}"
    assert st["#image"]["statut_aa"] == "a_verifier" and st["#image"]["statut_aaa"] == "a_verifier", "fond non mesurable : à vérifier"
    assert rc["synthese"]["contraste_textes"] == {"testes": 7, "aa_et_aaa": 2, "aa_seulement": 3, "echec_aa": 1, "a_verifier": 1}
    assert "2,84:1" in rc["constats"][0]["elements"][0]["resume"], "le constat doit donner le ratio mesuré en français"
    run(["scripts/report.py", "tests/out-contraste/rapport-accessibilite.json", "--out", "tests/out-contraste"])
    md = Path("tests/out-contraste/rapport.md").read_text(encoding="utf-8")
    assert "Contraste du texte : AA (RGAA) et AAA (WCAG)" in md and "| `#aa-seul` | 4,54:1" in md
    assert "`#noir`" not in md.split("Contraste du texte : AA (RGAA)")[1].split("##")[0], "un texte AA et AAA n'est pas listé"
    assert "AAA (WCAG 1.4.6)" in Path("tests/out-contraste/rapport.html").read_text(encoding="utf-8")

    # Arborescence : titres et repères, constats rattachés à leur nœud (vrai scan de tests/pages/structure.html)
    assert "structure" not in rp, "sans --structure, le rapport ne doit pas inventer d'arborescence"
    run(["scripts/audit_pages.py", "--axe-json", "tests/axe-fixture-structure.json", "--structure", "tests/structure-fixture.json",
         "--out", "tests/out-structure"])
    rs = check("tests/out-structure/rapport-accessibilite.json", attendu_constats=7)
    st = rs["structure"]
    assert st["resume"] == {"titres": 5, "h1": 1, "reperes": 6, "sauts_de_niveau": 1, "elements_non_rattaches": 0}, st["resume"]
    noeuds = {n["id"]: n for n in st["noeuds"]}
    lib = lambda n: n.get("texte") if n["type"] == "titre" else n.get("role")
    assert not any(n.get("texte") == "Titre caché, ignoré" for n in noeuds.values()), "un titre masqué doit être ignoré"
    assert any(n.get("texte") == "Titre réservé aux lecteurs d'écran" for n in noeuds.values()), "un titre lu par les lecteurs d'écran doit rester"
    h4 = next(n for n in noeuds.values() if n.get("niveau") == 4)
    assert h4["saut_de_niveau"] and lib(noeuds[h4["parent"]]) == "Section A", "le h4 doit être sous Section A et signalé"
    nav = next(n for n in noeuds.values() if n.get("role") == "navigation")
    assert noeuds[nav["parent"]]["role"] == "banner", "la navigation est dans l'en-tête"
    par_regle = {c["regle_axe"]: c for c in rs["constats"]}
    ou = lambda regle: [lib(noeuds[e["noeud"]]) if noeuds[e["noeud"]]["type"] != "racine" else "racine" for e in par_regle[regle]["elements"]]
    assert ou("color-contrast") == ["Section A", "Témoignages"], ou("color-contrast")
    assert ou("image-alt") == ["navigation"] and ou("link-name") == ["navigation"]
    assert ou("label") == ["form"] and ou("heading-order") == ["Sous-section qui saute un niveau"] and ou("region") == ["racine"]
    assert ou("aria-hidden-focus") == ["contentinfo"]

    # Vocalisation : rôle et nom accessible calculés par Chromium, traduits en annonce lisible
    dit = lambda regle: [e["vocalisation"]["annonce"] for e in par_regle[regle]["elements"]]
    assert dit("image-alt") == ["image, sans nom"], dit("image-alt")
    assert dit("link-name") == ["lien, sans nom"] and dit("label") == ["zone de texte, sans nom"]
    assert dit("heading-order") == ["titre de niveau 4, « Sous-section qui saute un niveau »"]
    assert dit("aria-hidden-focus") == ["non annoncé : élément masqué aux technologies d'assistance"]
    assert dit("region") == ["conteneur sans rôle, contenu lu : « Texte hors de tout repère. »"]
    assert dit("color-contrast")[0] == "paragraphe, contenu lu : « Texte pâle de la section A. »"
    assert any("arbre d'accessibilité de Chromium" in l for l in rs["limites"])
    assert not any("vocalisation" in e for c in rp["constats"] for e in c["elements"]), "pas de vocalisation inventée sans structure"
    assert next(c for c in rs["contrastes"] if c["cible"] == ["#pale-a"])["noeud"] == next(n["id"] for n in noeuds.values() if n.get("texte") == "Section A")
    # Consignes : critères vérifiés sur le RGAA 4.1.2, liens officiels, confiance calculée, résumés en français
    assert par_regle["link-name"]["critere_rgaa"] == "6.2", "un lien sans intitulé relève du 6.2"
    assert par_regle["link-name"]["lien_rgaa"] == "https://accessibilite.numerique.gouv.fr/methode/criteres-et-tests/#6.2"
    assert par_regle["label"]["confiance"] == "élevée" and par_regle["image-alt"]["confiance"] == "élevée"
    assert par_regle["region"]["confiance"] == "moyenne" and par_regle["heading-order"]["confiance"] == "moyenne"
    assert par_regle["aria-hidden-focus"]["critere_rgaa"] == "10.8" and par_regle["aria-hidden-focus"]["confiance"] == "moyenne"
    assert all(c["raison_confiance"] for c in rs["constats"])
    for c in rs["constats"]:
        for e in c["elements"]:
            assert "Fix any" not in e["resume"] and "Fix all" not in e["resume"], f"{c['regle_axe']} : résumé encore en anglais"
            assert e["resume_axe"], "le résumé d'origine d'axe est conservé pour la traçabilité"
    regles = json.loads((ROOT / "rules" / "rgaa-axe.json").read_text(encoding="utf-8"))
    regles.pop("_note")
    for rid, info in regles.items():
        for k in ("critere", "theme", "critere_intitule", "correspondance", "lien_rgaa", "recommandation", "correctif"):
            assert info.get(k), f"{rid} : champ {k} manquant"
        assert info["lien_rgaa"].endswith("#" + info["critere"]) and info["correspondance"] in ("directe", "partielle")
        assert info.get("resume_element") or rid == "color-contrast", f"{rid} : pas de résumé en français"
    inconnue = subprocess.run([PY, "-c", "import sys; sys.path.insert(0, 'scripts'); import audit_pages as a; "
                               "print(a.confiance('regle-inconnue', {}, [])[0])"], cwd=ROOT, capture_output=True, text=True)
    assert inconnue.stdout.strip() == "faible", "une règle sans correspondance RGAA doit être en confiance faible"
    assert any(x["url"].startswith("https://www.info.gouv.fr/accessibilite/") for x in rs["ressources"])

    run(["scripts/report.py", "tests/out-structure/rapport-accessibilite.json", "--out", "tests/out-structure"])
    md = Path("tests/out-structure/rapport.md").read_text(encoding="utf-8")
    assert "  - Lecteur d'écran (approximation) : « lien, sans nom »" in md
    assert "6.2 (Liens) : « Dans chaque page web, chaque lien a-t-il un intitulé ? »" in md and "[fiche du critère](" in md
    assert "## Ressources officielles" in md
    assert "## Structure de la page" in md and "        - **h4 Sous-section qui saute un niveau** : ⚠ saut de niveau" in md
    assert "<h2>Structure de la page</h2>" in Path("tests/out-structure/rapport.html").read_text(encoding="utf-8")
    assert "## Couverture des 106 critères RGAA" in md and "| Automatique | Erreur détectée (" in md
    assert "**Couverture RGAA :** sur 106 critères, 10 sont testés automatiquement" in md
    assert "<h2>Couverture des 106 critères RGAA</h2>" in Path("tests/out-structure/rapport.html").read_text(encoding="utf-8")

    # Couverture des 106 critères RGAA : correspondances vérifiées et statut de chaque critère sur la page
    criteres = json.loads((ROOT / "rules" / "rgaa-criteres.json").read_text(encoding="utf-8"))["criteres"]
    assert len(criteres) == 106 and len({c["numero"] for c in criteres}) == 106, "le RGAA 4.1.2 compte 106 critères"
    par_num = {c["numero"]: c for c in criteres}
    regles = json.loads((ROOT / "rules" / "rgaa-axe.json").read_text(encoding="utf-8"))
    regles.pop("_note")
    for rid, info in regles.items():
        c = par_num.get(info["critere"])
        assert c, f"{rid} : critère {info['critere']} inconnu"
        assert info["critere_intitule"] == c["intitule"] and info["theme"] == c["thematique"], f"{rid} : intitulé ou thématique non officiels"
        assert info["correspondance"] in ("directe", "partielle"), f"{rid} : correspondance inconnue"
        assert info.get("resume_element") or rid == "color-contrast", f"{rid} : résumé manquant (le contraste a le sien, calculé)"
    assert len({i["critere"] for i in regles.values()}) == 30, "30 critères touchés par au moins une règle axe"
    cv = rs["couverture_rgaa"]
    assert [c["numero"] for c in cv] == [c["numero"] for c in criteres], "les 106 critères, dans l'ordre officiel"
    syn_cv = rs["synthese"]["couverture_rgaa"]
    assert sum(syn_cv["par_methode"].values()) == 106 and sum(syn_cv["par_resultat"].values()) == 106
    assert syn_cv["par_methode"] == {"automatique": 10, "en_partie": 20, "manuelle": 76}, syn_cv["par_methode"]
    cvn = {c["numero"]: c for c in cv}
    assert cvn["6.2"]["resultat"] == "erreur" and cvn["6.2"]["constats"], "lien sans intitulé : 6.2 en erreur"
    assert cvn["2.1"]["resultat"] == "non_applicable", "pas de cadre sur la page : 2.1 sans élément concerné"
    assert cvn["8.5"]["resultat"] == "aucune_erreur" and not cvn["8.5"]["verification_manuelle"]
    assert cvn["1.3"]["methode"] == "manuelle" and cvn["1.3"]["resultat"] == "manuel", "la pertinence d'un alt se juge à la main"
    assert cvn["7.1"]["methode"] == "en_partie" and cvn["7.1"]["verification_manuelle"], "une règle partielle n'épuise pas le critère"
    assert all(len(cvn[c]["constats"]) == sum(1 for f in rs["constats"] if f["critere_rgaa"] == c) for c in cvn)
    assert not any("conforme" in c["resultat_fr"].lower() for c in cv), "l'outil n'affirme jamais la conformité"
    assert rp["synthese"]["couverture_rgaa"]["par_resultat"]["non_applicable"] == 0, \
        "sans liste des règles inapplicables, aucun critère ne doit être déclaré sans élément concerné"

    # Aide aux vérifications à la main : consigne pour chaque critère non automatique, critères probablement
    # sans objet, indices tirés du parcours au clavier et des captures (vrai scan de tests/pages/manuel.html)
    aide = {c["numero"]: c.get("aide") for c in cv}
    assert all(aide[c["numero"]] and aide[c["numero"]]["consigne"] for c in cv if c["methode"] != "automatique"), \
        "chaque critère qui demande un contrôle humain a sa consigne"
    assert not any(c["resultat"] in ("indice", "sans_objet_probable") for c in cv), "sans matière collectée, ni indice ni « sans objet »"
    run(["scripts/audit_pages.py", "--axe-json", "tests/axe-fixture-manuel.json", "--manuel", "tests/manuel-fixture.json",
         "--out", "tests/out-manuel"])
    rm = check("tests/out-manuel/rapport-accessibilite.json", attendu_constats=0)
    cm = {c["numero"]: c for c in rm["couverture_rgaa"]}
    for n in ("10.7", "10.11", "1.3", "6.1", "11.2", "11.13"):
        assert cm[n]["resultat"] == "indice" and cm[n]["aide"]["indices"], f"{n} : indice attendu"
    assert "arrêts 6" in cm["10.7"]["aide"]["indices"][0], "le bouton sans focus visible est le 6e arrêt"
    assert all(cm[f"4.{i}"]["resultat"] == "sans_objet_probable" for i in range(1, 14)), "pas de média : thématique 4 sans objet"
    assert cm["2.2"]["resultat"] == "sans_objet_probable" and cm["2.2"]["aide"]["raison_sans_objet"] == "aucun cadre (iframe)"
    assert not any(cm[f"5.{i}"]["resultat"] == "sans_objet_probable" for i in range(1, 9)), "un tableau est présent"
    assert cm["12.1"]["aide"]["portee"] == "site"
    assert all(c["verification_manuelle"] for c in rm["couverture_rgaa"] if c["resultat"] in ("indice", "sans_objet_probable"))
    am = rm["aide_manuelle"]
    assert am["presence"]["medias"] == 0 and am["presence"]["champs"] == 2 and am["presence"]["documents"] == 1
    assert [a["focus_visible_probable"] for a in am["clavier"]["arrets"]] == [True] * 5 + [False]
    assert am["clavier"]["arrets"][0]["capture_focus"] == "../captures/focus-01.png", "chemin des captures relatif au rapport"
    assert am["defilement_horizontal_320"] is True
    # « sans objet » ne recouvre jamais une erreur trouvée par axe
    sys.path.insert(0, str(ROOT / "scripts"))
    import audit_pages
    axe_s = json.loads((ROOT / "tests" / "axe-fixture-structure.json").read_text(encoding="utf-8"))
    r_vide = audit_pages.build_report(axe_s, {}, manuel={"presence": {k: 0 for k in am["presence"]}})
    cv_vide = {c["numero"]: c for c in r_vide["couverture_rgaa"]}
    assert cv_vide["6.2"]["resultat"] == "erreur" and cv_vide["1.1"]["resultat"] == "erreur"
    assert cv_vide["6.1"]["resultat"] == "sans_objet_probable"
    run(["scripts/report.py", "tests/out-manuel/rapport-accessibilite.json", "--out", "tests/out-manuel"])
    md = Path("tests/out-manuel/rapport.md").read_text(encoding="utf-8")
    assert "## Matière pour les vérifications à la main" in md and "⚠ aucun changement à l'écran" in md
    assert "[avec](../captures/focus-06.png)" in md and "(10.11) : ⚠ défilement horizontal" in md
    assert "Probablement sans objet : à confirmer : aucune vidéo" in md
    hm = Path("tests/out-manuel/rapport.html").read_text(encoding="utf-8")
    assert "<h2>Matière pour les vérifications à la main</h2>" in hm and "src='../captures/zoom-200.png'" in hm

    run(["scripts/ds_audit.py", "--tokens", "examples/tokens.css", "--composants", "examples/ds-composants.json", "--out", "tests/out-ds"])
    rd = check("tests/out-ds/rapport-accessibilite.json", attendu_constats=2)
    assert "couverture_rgaa" not in rd, "l'audit du design system ne prétend pas couvrir les 106 critères"
    ids = {c["titre"] for c in rd["constats"]}
    assert any("bordure au repos" in t for t in ids), "la bordure de champ aurait dû être signalée"
    assert any("accent" in t for t in ids), "la variante lien en accent aurait dû être signalée"
    run(["scripts/report.py", "tests/out-ds/rapport-accessibilite.json", "--out", "tests/out-ds", "--titre", "Audit du design system"])
    assert rd["synthese"]["exclus"] == 0 and rd["exclus"] == [], "aucun état ne devrait être exclu dans l'exemple"

    # Éléments décoratifs : exclus du décompte, mais toujours visibles avec leur ratio et leur justification
    run(["scripts/ds_audit.py", "--tokens", "examples/tokens.css", "--composants", "tests/ds-composants-decoratif.json", "--out", "tests/out-ds-deco"])
    rx = check("tests/out-ds-deco/rapport-accessibilite.json", attendu_constats=1)
    assert not any("bordure au repos" in c["titre"] for c in rx["constats"]), "un état décoratif ne doit pas être un constat"
    assert rx["synthese"]["exclus"] == 1 and len(rx["exclus"]) == 1
    ex = rx["exclus"][0]
    assert ex["statut"] == "exclu" and ex["etat"] == "bordure au repos"
    assert ex["ratio"] == 1.89 and ex["atteint_seuil"] is False, "le ratio mesuré doit rester visible"
    assert ex["justification"].startswith("Justification de test")
    assert rx["synthese"]["regles_passees"] == rd["synthese"]["regles_passees"], "un état exclu ne compte pas comme réussi"
    run(["scripts/report.py", "tests/out-ds-deco/rapport-accessibilite.json", "--out", "tests/out-ds-deco"])
    md = Path("tests/out-ds-deco/rapport.md").read_text(encoding="utf-8")
    assert "Éléments exclus du contrôle" in md and "Justification de test" in md and "1.89:1" in md
    assert "Éléments exclus du contrôle" in Path("tests/out-ds-deco/rapport.html").read_text(encoding="utf-8")

    # Un état décoratif sans justification est refusé
    r = subprocess.run([PY, "scripts/ds_audit.py", "--tokens", "examples/tokens.css", "--composants",
                        "tests/ds-composants-sans-justification.json", "--out", "tests/out-ds-refus"],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 2 and "sans justification" in r.stderr, "l'exclusion sans justification aurait dû être refusée"
    print("Tests OK : pages, contrastes AA / AAA, arborescence, vocalisation, consignes RGAA, couverture des 106 critères, aide aux vérifications manuelles, design system, éléments décoratifs, rapports et schéma commun.")

if __name__ == "__main__":
    main()
