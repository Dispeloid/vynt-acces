#!/usr/bin/env python3
"""VYNT Acces : audit automatisé d'une page web (axe-core), traduit en constats RGAA.

Deux usages :
  - python scripts/audit_pages.py --axe-json resultat.json      transforme un résultat axe existant
  - python scripts/audit_pages.py https://exemple.fr --out dossier   scan en direct (Playwright requis)

Le scan automatisé ne couvre qu'une partie des critères RGAA. Les points non vérifiables
sont listés dans « à vérifier manuellement », jamais présentés comme conformes.
"""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = json.loads((ROOT / "rules" / "rgaa-axe.json").read_text(encoding="utf-8"))
RULES.pop("_note", None)
CRITERES = json.loads((ROOT / "rules" / "rgaa-criteres.json").read_text(encoding="utf-8"))["criteres"]

# Règles AA lancées par axe, plus color-contrast-enhanced (WCAG 1.4.6, niveau AAA), désactivée par défaut.
# Le RGAA s'arrête au niveau AA : le résultat AAA est affiché à part, jamais compté comme non-conformité.
AXE_OPTIONS_JS = ("{runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}, "
                  "rules: {'color-contrast-enhanced': {enabled: true}}}")
REGLES_HORS_RGAA = {"color-contrast-enhanced"}
STRUCTURE_JS = ROOT / "scripts" / "structure.js"
sys.path.insert(0, str(ROOT / "scripts"))
import aide_manuelle  # noqa: E402
import reseau  # noqa: E402

IMPACT_TO_SEVERITY = {"critical": "critique", "serious": "élevée", "moderate": "moyenne", "minor": "faible"}
SEVERITY_TO_PRIORITY = {"critique": "P1", "élevée": "P1", "moyenne": "P2", "faible": "P3"}

MANUAL_CHECKS = [
    "Parcours complet au clavier, ordre de tabulation et visibilité du focus (RGAA 10.7, 12.8)",
    "Pertinence des alternatives textuelles (RGAA 1.1) : axe ne juge que la présence de l'attribut",
    "Compréhension des libellés et des messages d'erreur de formulaire (RGAA 11.10, 11.11)",
    "Zoom 200 % et reflow sur petit écran (RGAA 10.4, 10.12)",
    "Médias : sous-titres, transcription et audiodescription (RGAA 4.x)",
    "Annonces dynamiques aux technologies d'assistance (RGAA 7.x)",
]

def _impact_label(impact):
    return IMPACT_TO_SEVERITY.get(impact, "à vérifier")

RESSOURCES_DINUM = [
    {"titre": "Développement et RGAA (DINUM)", "url": "https://www.info.gouv.fr/accessibilite/developpement"},
    {"titre": "Conception et design accessible (DINUM)", "url": "https://www.info.gouv.fr/accessibilite/conception-et-design"},
    {"titre": "RGAA 4.1.2 : critères et tests", "url": "https://accessibilite.numerique.gouv.fr/methode/criteres-et-tests/"},
]

def confiance(regle_id, info, tags):
    """Confiance dans le constat : la règle teste-t-elle exactement le critère RGAA annoncé ?"""
    if regle_id not in RULES:
        return "faible", "Règle axe sans correspondance RGAA établie : le critère est à qualifier par un expert."
    if "best-practice" in (tags or []):
        return "moyenne", "Bonne pratique d'axe, pas une exigence WCAG : la non-conformité RGAA est à confirmer à la main."
    if info.get("correspondance") == "partielle":
        return "moyenne", "La règle axe ne couvre qu'une partie du critère RGAA : à confirmer à la main."
    return "élevée", "La règle axe teste directement ce que demande le critère RGAA."

def _rule_info(rule_id, fallback_title):
    if rule_id in RULES:
        return RULES[rule_id]
    return {"critere": "à qualifier", "theme": "Non classé", "titre": fallback_title,
            "impact_utilisateur": "À qualifier par un expert.",
            "recommandation": "Consulter la documentation de la règle et corriger l'élément signalé.",
            "correctif": "", "effort": "M"}

def _fmt(x):
    return f"{x:.2f}".replace(".", ",").rstrip("0").rstrip(",")

def _contrast_data(node):
    for check in (node.get("any") or []) + (node.get("all") or []) + (node.get("none") or []):
        d = check.get("data")
        if isinstance(d, dict) and "contrastRatio" in d:
            return d
    return None

def _ratio_attendu(d):
    try:
        return float(str(d.get("expectedContrastRatio") or "").split(":")[0])
    except ValueError:
        return None

def _grand_texte(d):
    """Grand texte au sens WCAG : 18 pt et plus, ou 14 pt et plus en gras."""
    try:
        pt = float(str(d.get("fontSize") or "").split("pt")[0])
    except ValueError:
        return None
    gras = str(d.get("fontWeight") or "").lower() in ("bold", "bolder") or str(d.get("fontWeight") or "").isdigit() and int(d["fontWeight"]) >= 700
    return pt >= 18 or (pt >= 14 and gras)

def contrast_statuses(axe):
    """Pour chaque texte testé par axe : ratio, taille, graisse, statut AA (RGAA 3.2) et AAA (WCAG 1.4.6)."""
    issue = {"violations": "echec", "passes": "ok", "incomplete": "a_verifier"}
    par_cible = {}
    for cle, resultat in issue.items():
        for regle in axe.get(cle, []):
            if regle.get("id") not in ("color-contrast", "color-contrast-enhanced"):
                continue
            niveau = "aa" if regle["id"] == "color-contrast" else "aaa"
            for n in regle.get("nodes", []):
                cible = n.get("target", [])
                e = par_cible.setdefault(json.dumps(cible, ensure_ascii=False), {"cible": cible, "html": (n.get("html") or "")[:300]})
                e[niveau] = resultat
                d = _contrast_data(n)
                # Les données de la règle AA priment ; celles de la règle AAA complètent.
                if d and d.get("fontSize") and (niveau == "aa" or "donnees" not in e):
                    e["donnees"] = d
    contrastes = []
    for e in par_cible.values():
        d = e.get("donnees") or {}
        grand = _grand_texte(d) if d else None
        seuil_aa = (3.0 if grand else 4.5) if grand is not None else _ratio_attendu(d)
        seuil_aaa = (4.5 if grand else 7.0) if grand is not None else None
        aa = e.get("aa", "non_teste")
        aaa = e.get("aaa", "non_teste")
        ratio = d.get("contrastRatio") or None
        if aa == "echec":
            aaa = "echec"                       # sous le seuil AA, le seuil AAA ne peut pas être atteint
        elif aa == "a_verifier":
            aaa = "a_verifier"
        elif aaa == "non_teste" and ratio and seuil_aaa:
            aaa = "ok" if ratio >= seuil_aaa else "echec"   # ancien résultat axe sans la règle AAA
        contrastes.append({
            "cible": e["cible"], "html": e["html"],
            "ratio": ratio, "couleur_texte": d.get("fgColor"), "couleur_fond": d.get("bgColor"),
            "taille": d.get("fontSize"), "graisse": d.get("fontWeight"), "grand_texte": grand,
            "seuil_aa": seuil_aa, "seuil_aaa": seuil_aaa, "statut_aa": aa, "statut_aaa": aaa,
        })
    return contrastes

def _resume_contraste(c):
    if not c or not c.get("ratio"):
        return None
    taille = "grand texte" if c["grand_texte"] else "texte courant"
    return (f"Ratio {_fmt(c['ratio'])}:1 ({c['couleur_texte']} sur {c['couleur_fond']}), {taille} "
            f"({c['taille']}, {c['graisse']}) : seuil AA {_fmt(c['seuil_aa'])}:1, seuil AAA {_fmt(c['seuil_aaa'])}:1.")

def _cle(cible):
    """Clé de rattachement : le sélecteur CSS simple d'axe (les cibles dans une iframe ou un shadow DOM n'en ont pas)."""
    if isinstance(cible, list) and len(cible) == 1 and isinstance(cible[0], str):
        return cible[0]
    return None

def _selecteurs_constats(axe):
    """Sélecteurs des éléments en échec (violations hors AAA), les seuls dont la vocalisation est affichée."""
    return {k for v in axe.get("violations", []) if v.get("id") not in REGLES_HORS_RGAA
            for n in v.get("nodes", []) if (k := _cle(n.get("target")))}

def selecteurs_a_rattacher(axe):
    """Sélecteurs des éléments signalés par axe, à rattacher à la structure de la page."""
    sels = []
    for cle in ("violations", "incomplete", "passes"):
        for regle in axe.get(cle, []):
            if cle == "passes" and regle.get("id") not in ("color-contrast", "color-contrast-enhanced"):
                continue
            for n in regle.get("nodes", []):
                k = _cle(n.get("target"))
                if k and k not in sels:
                    sels.append(k)
    return sels

# Vocalisation : rôle et nom accessible calculés par Chromium (arbre d'accessibilité, via CDP).
# C'est une approximation de ce qu'annonce un lecteur d'écran : NVDA, JAWS et VoiceOver peuvent formuler autrement.
ROLE_FR = {
    "link": "lien", "button": "bouton", "image": "image", "img": "image", "heading": "titre",
    "textbox": "zone de texte", "searchbox": "champ de recherche", "checkbox": "case à cocher",
    "radio": "bouton radio", "combobox": "liste déroulante", "listbox": "liste de choix", "option": "option",
    "switch": "interrupteur", "slider": "curseur", "spinbutton": "champ numérique", "tab": "onglet",
    "tablist": "liste d'onglets", "tabpanel": "panneau d'onglet", "menu": "menu", "menuitem": "élément de menu",
    "dialog": "boîte de dialogue", "alert": "alerte", "list": "liste", "listitem": "élément de liste",
    "table": "tableau", "row": "ligne", "cell": "cellule", "columnheader": "en-tête de colonne",
    "rowheader": "en-tête de ligne", "paragraph": "paragraphe", "navigation": "navigation", "main": "principal",
    "banner": "bannière", "contentinfo": "informations de contenu", "complementary": "complémentaire",
    "region": "région", "form": "formulaire", "search": "recherche", "figure": "figure", "article": "article",
    "group": "groupe", "separator": "séparateur", "iframe": "cadre", "video": "vidéo", "audio": "audio",
    "RootWebArea": "document", "generic": "", "none": "", "StaticText": "texte",
}
PROPRIETES_FR = {"required": "obligatoire", "invalid": "invalide", "disabled": "indisponible",
                 "checked": "coché", "expanded": "développé", "pressed": "enfoncé", "selected": "sélectionné"}
SOURCE_FR = {"contents": "contenu", "aria-label": "aria-label", "aria-labelledby": "aria-labelledby", "alt": "attribut alt",
             "title": "attribut title", "placeholder": "placeholder", "label": "étiquette <label>", "value": "valeur"}

def vocaliser(page, selecteurs):
    """Rôle, nom, description et états de chaque élément, tels que Chromium les expose aux lecteurs d'écran."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("DOM.enable"); cdp.send("Accessibility.enable")
    racine = cdp.send("DOM.getDocument", {"depth": 0})["root"]["nodeId"]
    out = {}
    for sel in selecteurs:
        try:
            nid = cdp.send("DOM.querySelector", {"nodeId": racine, "selector": sel})["nodeId"]
            if not nid:
                continue
            n = cdp.send("Accessibility.getPartialAXTree", {"nodeId": nid, "fetchRelatives": False})["nodes"][0]
        except Exception:
            continue
        nom = n.get("name") or {}
        source = next((x.get("attribute") or x.get("nativeSource") or x.get("type") for x in nom.get("sources", [])
                       if "value" in x and not x.get("superseded")), None)
        props = {}
        for pr in n.get("properties") or []:
            v = (pr.get("value") or {}).get("value")
            if pr.get("name") in ("level",) or (pr.get("name") in PROPRIETES_FR and v not in (None, False, "false")):
                props[pr["name"]] = v
        contenu = ""
        if not nom.get("value"):
            try:
                contenu = page.eval_on_selector(sel, "e => (e.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 120)")
            except Exception:
                contenu = ""
        raisons = [r.get("name") for r in n.get("ignoredReasons") or []]
        out[sel] = {"ignore": bool(n.get("ignored")), "raisons_ignore": raisons, "role": (n.get("role") or {}).get("value"),
                    "nom": nom.get("value") or "", "source_du_nom": source,
                    "description": (n.get("description") or {}).get("value") or "", "proprietes": props, "contenu": contenu}
    cdp.detach()
    return out

MASQUE = {"ariaHiddenElement", "ariaHiddenSubtree", "notRendered", "notVisible", "inertElement", "inertSubtree"}

def annonce(v):
    """Phrase lisible : « lien, sans nom », « titre de niveau 4 « Sous-section » », « zone de texte, sans nom, obligatoire »."""
    if not v:
        return None
    if v["ignore"]:
        if set(v.get("raisons_ignore") or []) & MASQUE:
            return "non annoncé : élément masqué aux technologies d'assistance"
        return "conteneur sans rôle" + (f", contenu lu : « {v['contenu']} »" if v.get("contenu") else ", rien d'annoncé en propre")
    role = ROLE_FR.get(v["role"], v["role"] or "")
    if v["role"] == "heading" and v["proprietes"].get("level"):
        role = f"titre de niveau {v['proprietes']['level']}"
    morceaux = [role] if role else []
    if v["nom"]:
        morceaux.append(f"« {v['nom']} »")
    elif v["role"] in ("link", "button", "image", "img", "textbox", "searchbox", "checkbox", "radio", "combobox",
                       "listbox", "switch", "slider", "spinbutton", "menuitem", "tab", "iframe"):
        morceaux.append("sans nom")
    elif v.get("contenu"):
        morceaux.append(f"contenu lu : « {v['contenu']} »")
    morceaux += [PROPRIETES_FR[k] for k in v["proprietes"] if k in PROPRIETES_FR]
    if v["description"]:
        morceaux.append(f"description « {v['description']} »")
    return ", ".join(morceaux) if morceaux else "élément générique, rien d'annoncé en propre"

def build_structure(structure, findings, contrastes):
    """Arborescence titres et repères, avec les constats et les contrastes rattachés à chaque nœud."""
    if not structure:
        return None
    ratt = structure.get("rattachements", {})
    noeuds = [dict(n, constats=[], contrastes={"echec_aa": 0, "aaa_seulement": 0, "a_verifier": 0}) for n in structure.get("noeuds", [])]
    par_id = {n["id"]: n for n in noeuds}
    non_rattaches = 0
    for f in findings:
        for e in f["elements"]:
            nid = ratt.get(_cle(e["cible"]))
            e["noeud"] = nid
            if nid in par_id:
                if f["id"] not in par_id[nid]["constats"]:
                    par_id[nid]["constats"].append(f["id"])
            else:
                non_rattaches += 1
    for c in contrastes:
        nid = ratt.get(_cle(c["cible"]))
        c["noeud"] = nid
        if nid not in par_id:
            continue
        compte = par_id[nid]["contrastes"]
        if c["statut_aa"] == "echec":
            compte["echec_aa"] += 1
        elif c["statut_aa"] == "a_verifier":
            compte["a_verifier"] += 1
        elif c["statut_aaa"] == "echec":
            compte["aaa_seulement"] += 1
    titres = [n for n in noeuds if n["type"] == "titre"]
    return {
        "noeuds": noeuds,
        "resume": {
            "titres": len(titres),
            "h1": sum(1 for n in titres if n["niveau"] == 1),
            "reperes": sum(1 for n in noeuds if n["type"] == "repere"),
            "sauts_de_niveau": sum(1 for n in titres if n.get("saut_de_niveau")),
            "elements_non_rattaches": non_rattaches,
        },
        "methode": "Titres h1 à h6 et repères ARIA (implicites ou explicites) visibles ou lus par les lecteurs d'écran. "
                   "Chaque élément est rattaché au dernier titre qui le précède dans son repère.",
    }

def build_findings(violations, contrastes=None):
    """Transforme les violations axe en constats structurés (français, RGAA, priorité)."""
    par_cible = {json.dumps(c["cible"], ensure_ascii=False): c for c in (contrastes or [])}
    findings = []
    violations = [v for v in violations if v.get("id") not in REGLES_HORS_RGAA]
    for i, v in enumerate(violations, 1):
        info = _rule_info(v.get("id"), v.get("help") or v.get("id"))
        sev = _impact_label(v.get("impact"))
        nodes = []
        for n in v.get("nodes", []):
            resume_axe = n.get("failureSummary", "")
            resume = info.get("resume_element") or resume_axe
            if v.get("id") == "color-contrast":
                resume = _resume_contraste(par_cible.get(json.dumps(n.get("target", []), ensure_ascii=False))) or resume
            nodes.append({"cible": n.get("target", []), "html": (n.get("html") or "")[:300],
                          "resume": resume, "resume_axe": resume_axe})
        niveau_confiance, raison_confiance = confiance(v.get("id"), info, v.get("tags"))
        findings.append({
            "id": f"A11Y-{i:03d}",
            "regle_axe": v.get("id"),
            "critere_rgaa": info["critere"],
            "theme": info["theme"],
            "titre": info["titre"],
            "severite": sev,
            "priorite": SEVERITY_TO_PRIORITY.get(sev, "P3"),
            "effort": info["effort"],
            "impact_utilisateur": info["impact_utilisateur"],
            "recommandation": info["recommandation"],
            "correctif": info["correctif"],
            "critere_intitule": info.get("critere_intitule", ""),
            "lien_rgaa": info.get("lien_rgaa", ""),
            "correspondance": info.get("correspondance", "à qualifier"),
            "note_correspondance": info.get("note", ""),
            "confiance": niveau_confiance,
            "raison_confiance": raison_confiance,
            "statut": "à corriger",
            "nombre_elements": len(nodes),
            "elements": nodes[:5],
            "reference": v.get("helpUrl", ""),
        })
    return findings

# Couverture des 106 critères RGAA. « methode » dit ce que l'outil sait tester :
#   automatique : au moins une règle axe teste directement le critère ;
#   en partie   : seules des règles partielles le touchent, le reste se vérifie à la main ;
#   manuelle    : aucune règle axe, vérification humaine obligatoire.
# « resultat » ne dit jamais « conforme » : un outil automatique ne peut pas l'affirmer.
RESULTATS_FR = {
    "erreur": "Erreur détectée",
    "a_verifier": "À vérifier : axe n'a pas pu trancher",
    "aucune_erreur": "Aucune erreur détectée",
    "non_applicable": "Aucun élément concerné sur la page",
    "indice": "Indice de problème : à vérifier",
    "sans_objet_probable": "Probablement sans objet : à confirmer",
    "manuel": "À vérifier à la main",
}
METHODES_FR = {"automatique": "Automatique", "en_partie": "En partie", "manuelle": "Manuelle"}

def build_couverture(axe, findings):
    ids = lambda cle: {r.get("id") for r in axe.get(cle, []) or []}
    en_echec, incertaines, passees, inapplicables = ids("violations"), ids("incomplete"), ids("passes"), ids("inapplicable")
    regles_par_critere = {}
    for regle, info in RULES.items():
        if regle not in REGLES_HORS_RGAA:
            regles_par_critere.setdefault(info["critere"], []).append(regle)
    sortie = []
    for c in CRITERES:
        regles = sorted(regles_par_critere.get(c["numero"], []))
        directes = [r for r in regles if RULES[r].get("correspondance") == "directe"]
        methode = "automatique" if directes else ("en_partie" if regles else "manuelle")
        if any(r in en_echec for r in regles):
            resultat = "erreur"
        elif any(r in incertaines for r in regles):
            resultat = "a_verifier"
        elif any(r in passees for r in regles):
            resultat = "aucune_erreur"
        elif methode == "automatique" and regles and all(r in inapplicables for r in regles):
            resultat = "non_applicable"
        else:
            resultat = "manuel"
        sortie.append({
            **c, "methode": methode, "methode_fr": METHODES_FR[methode],
            "resultat": resultat, "resultat_fr": RESULTATS_FR[resultat],
            "verification_manuelle": methode != "automatique" or resultat == "manuel",
            "regles_axe": regles,
            "constats": [f["id"] for f in findings if f["critere_rgaa"] == c["numero"]],
        })
    return sortie

def _synthese_couverture(couverture):
    return {
        "criteres": len(couverture),
        "par_methode": {m: sum(1 for c in couverture if c["methode"] == m) for m in METHODES_FR},
        "par_resultat": {k: sum(1 for c in couverture if c["resultat"] == k) for k in RESULTATS_FR},
    }

def build_report(axe, page_info, source_label="axe-core", structure=None, manuel=None):
    violations = axe.get("violations", [])
    incomplete = axe.get("incomplete", [])
    contrastes = contrast_statuses(axe)
    findings = build_findings(violations, contrastes)
    a_verifier = [{"regle_axe": x.get("id"), "titre": x.get("help") or x.get("id"),
                   "nombre_elements": len(x.get("nodes", [])),
                   "message": "axe ne peut pas trancher : vérification humaine requise."}
                  for x in incomplete if x.get("id") not in REGLES_HORS_RGAA]
    stat = lambda k, v: sum(1 for c in contrastes if c[k] == v)
    arbre = build_structure(structure, findings, contrastes)
    vocal = (structure or {}).get("vocalisation") or {}
    if vocal:
        for f in findings:
            for e in f["elements"]:
                v = vocal.get(_cle(e["cible"]))
                if v:
                    e["vocalisation"] = {**v, "annonce": annonce(v), "source_du_nom_fr": SOURCE_FR.get(v["source_du_nom"], v["source_du_nom"])}
    couverture = aide_manuelle.enrichir_couverture(build_couverture(axe, findings), manuel)
    for c in couverture:
        c["resultat_fr"] = RESULTATS_FR[c["resultat"]]
        c["verification_manuelle"] = c["methode"] != "automatique" or c["resultat"] not in ("erreur", "aucune_erreur", "non_applicable")
    by_priority = {p: sum(1 for f in findings if f["priorite"] == p) for p in ("P1", "P2", "P3")}
    return {
        "schema_version": "2.0.0",
        "type_audit": "automatise_page",
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "outil": {"nom": source_label, "version": axe.get("testEngine", {}).get("version", "inconnue")},
        "page": page_info,
        "synthese": {
            "constats": len(findings),
            "par_priorite": by_priority,
            "par_theme": _count(findings, "theme"),
            "points_a_verifier_axe": len(a_verifier),
            "elements_concernes": sum(f["nombre_elements"] for f in findings),
            "regles_passees": len(axe.get("passes", [])),
            "couverture_rgaa": _synthese_couverture(couverture),
            "contraste_textes": {
                "testes": len(contrastes),
                "aa_et_aaa": sum(1 for c in contrastes if c["statut_aa"] == "ok" and c["statut_aaa"] == "ok"),
                "aa_seulement": sum(1 for c in contrastes if c["statut_aa"] == "ok" and c["statut_aaa"] == "echec"),
                "echec_aa": stat("statut_aa", "echec"),
                "a_verifier": stat("statut_aa", "a_verifier"),
            },
        },
        "constats": findings,
        "ressources": RESSOURCES_DINUM,
        "contrastes": contrastes,
        "couverture_rgaa": couverture,
        **({"aide_manuelle": manuel} if manuel else {}),
        **({"structure": arbre} if arbre else {}),
        "a_verifier_axe": a_verifier,
        "verifications_manuelles": MANUAL_CHECKS,
        "limites": [
            "Un résultat automatisé ne constitue pas une certification RGAA, WCAG ou EN 301 549.",
            "« Aucune erreur détectée » ne veut pas dire « conforme » : axe ne teste qu'une partie de chaque critère, "
            "et la majorité des 106 critères RGAA demandent un contrôle humain.",
            "Une page ne représente qu'un état à un instant donné (une seule page, un seul viewport).",
            "Les iframes cross-origin et les contenus générés après interaction ne sont pas analysés.",
            "Le statut AAA vient de WCAG (critère 1.4.6) : le RGAA s'arrête au niveau AA, un échec AAA n'est donc pas une non-conformité RGAA.",
            "Le contraste testé est celui du texte : bordures, icônes et focus (RGAA 3.3) restent à vérifier à la main.",
            *(["La vocalisation vient de l'arbre d'accessibilité de Chromium : c'est une approximation, "
               "NVDA, JAWS ou VoiceOver peuvent annoncer autrement. Elle ne remplace pas un test avec un vrai lecteur d'écran."] if vocal else []),
        ],
    }

def _count(items, key):
    out = {}
    for it in items:
        out[it[key]] = out.get(it[key], 0) + 1
    return out

# Étapes d'un scan, dans l'ordre : affichées pendant l'analyse (appli web) et en ligne de commande.
# (clé, libellé, ce que fait l'outil pendant ce temps)
ETAPES = [
    ("navigateur", "Démarrage du navigateur", "Lancement de Chromium, sans affichage, avec une fenêtre de 1440 × 1000 pixels."),
    ("chargement", "Chargement de la page", "Ouverture de l'adresse, puis attente de la fin du chargement et des scripts de la page."),
    ("axe", "Tests automatiques", "axe-core passe la page au crible : contrastes, images, liens, formulaires, ARIA, langue, titres…"),
    ("structure", "Structure et vocalisation", "Relevé des titres et des zones de la page, puis du rôle et du nom accessible de chaque élément en échec."),
    ("capture", "Capture de la page", "Capture de la page entière, pour le rapport."),
    ("matiere", "Matière pour les vérifications à la main", "Relevé des images et de leurs alternatives, des liens et des champs de formulaire."),
    ("clavier", "Parcours au clavier", "Touche Tab, arrêt par arrêt : une capture avec le focus, une sans, pour repérer un focus invisible."),
    ("affichages", "Zoom, petit écran et sans CSS", "Captures à 200 %, à 320 pixels de large, avec des espacements de texte augmentés, puis sans feuille de style."),
    ("rapport", "Rédaction du rapport", "Traduction des résultats en constats RGAA, couverture des 106 critères et consignes de correction."),
]
CLES_ETAPES = [e[0] for e in ETAPES]


def scan_live(url, out_dir, timeout_ms=30000, progres=None):
    """Scan en direct. Nécessite playwright (pip install playwright ; playwright install chromium).
    progres(cle, detail=None) est appelé au début de chaque étape de ETAPES (detail : précision en cours d'étape)."""
    progres = progres or (lambda cle, detail=None: None)
    from playwright.sync_api import sync_playwright
    axe_src = (ROOT / "vendor" / "axe.min.js")
    if not axe_src.exists():
        raise SystemExit("vendor/axe.min.js absent : installer axe-core en local (voir README), "
                         "le CDN n'est plus utilisé pour des raisons de fiabilité.")
    # Installation partagée : adresses du réseau local refusées, voir reseau.py
    proteger = reseau.blocage_actif()
    if proteger and (ip := reseau.url_interdite(url)):
        raise reseau.AdresseInterdite(reseau.message(ip))
    progres("navigateur")
    with sync_playwright() as p:
        # VYNT_CHROMIUM : chemin d'un Chromium déjà installé (image Docker, environnement sans « playwright install »)
        browser = p.chromium.launch(headless=True, executable_path=os.environ.get("VYNT_CHROMIUM") or None)
        # bypass_csp : beaucoup de sites interdisent les scripts ajoutés à la page (Content Security Policy).
        # axe-core et les scripts de l'audit doivent pourtant s'y exécuter : la CSP est levée pour ce navigateur de
        # test seulement, le site n'est pas modifié.
        # Les service workers sont bloqués quand l'outil est partagé : leurs requêtes échapperaient à la garde.
        contexte = browser.new_context(viewport={"width": 1440, "height": 1000}, bypass_csp=True,
                                       service_workers="block" if proteger else "allow")
        garde = reseau.Garde(contexte) if proteger else None
        verifier = garde.verifier if garde else (lambda: None)
        page = contexte.new_page()
        progres("chargement")
        try:
            resp = page.goto(url, wait_until="load", timeout=timeout_ms)
        except Exception:
            verifier()  # navigation bloquée par la garde : message clair plutôt que ERR_BLOCKED_BY_CLIENT
            raise
        page.wait_for_timeout(1500)
        verifier()
        progres("axe")
        page.add_script_tag(path=str(axe_src))
        axe = page.evaluate(f"async () => await axe.run(document, {AXE_OPTIONS_JS})")
        progres("structure")
        selecteurs = selecteurs_a_rattacher(axe)
        structure = page.evaluate(STRUCTURE_JS.read_text(encoding="utf-8"), selecteurs)
        structure["vocalisation"] = vocaliser(page, [s for s in selecteurs if s in _selecteurs_constats(axe)])
        info = {"url_demandee": url, "url_finale": page.url, "titre": page.title(),
                "statut_http": resp.status if resp else None}
        out_dir.mkdir(parents=True, exist_ok=True)
        progres("capture")
        page.screenshot(path=str(out_dir / "capture.png"), full_page=True)
        # Matière pour les vérifications à la main, puis captures (qui modifient la page : en dernier)
        progres("matiere")
        manuel = aide_manuelle.collecter(page)
        manuel.update(aide_manuelle.capturer(page, out_dir, progres))
        verifier()  # une redirection tardive vers le réseau local annule tout, avant l'écriture des résultats
        (out_dir / "manuel.json").write_text(json.dumps(manuel, ensure_ascii=False, indent=1), encoding="utf-8")
        # Résultat brut d'axe, conservé pour rejouer l'audit sans navigateur (--axe-json)
        (out_dir / "axe-brut.json").write_text(json.dumps(axe, ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "structure.json").write_text(json.dumps(structure, ensure_ascii=False, indent=1), encoding="utf-8")
        browser.close()
    return axe, info, structure, manuel

def _rebaser_captures(manuel, depuis, vers):
    """Les chemins des captures sont relatifs au dossier de manuel.json : les rendre relatifs au dossier du rapport."""
    def rel(x):
        return Path(os.path.relpath(Path(depuis) / x, Path(vers))).as_posix() if x else x
    for k, v in (manuel.get("captures") or {}).items():
        manuel["captures"][k] = rel(v)
    for a in (manuel.get("clavier") or {}).get("arrets", []):
        for k in ("capture_focus", "capture_sans_focus"):
            if a.get(k):
                a[k] = rel(a[k])

def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit automatisé d'accessibilité, sortie RGAA.")
    ap.add_argument("url", nargs="?", help="URL à scanner (scan en direct)")
    ap.add_argument("--axe-json", help="Résultat axe-core existant (format axe.run)")
    ap.add_argument("--structure", help="Structure de la page (structure.json d'un scan précédent), avec --axe-json")
    ap.add_argument("--manuel", help="Matière pour les vérifications à la main (manuel.json d'un scan précédent), avec --axe-json")
    ap.add_argument("--out", default="vynt-acces-sortie", help="Dossier de sortie")
    a = ap.parse_args(argv)
    out = Path(a.out)
    if a.axe_json:
        axe = json.loads(Path(a.axe_json).read_text(encoding="utf-8"))
        info = {"url_demandee": axe.get("url", "inconnue"), "url_finale": axe.get("url", "inconnue"),
                "titre": axe.get("titre", ""), "statut_http": None}
        structure = json.loads(Path(a.structure).read_text(encoding="utf-8")) if a.structure else None
        manuel = json.loads(Path(a.manuel).read_text(encoding="utf-8")) if a.manuel else None
        if manuel:
            _rebaser_captures(manuel, Path(a.manuel).parent, out)
    elif a.url:
        def afficher(cle, detail=None):
            if detail is None:  # une ligne par étape, pas par arrêt du parcours clavier
                n = CLES_ETAPES.index(cle) + 1
                print(f"[{n}/{len(ETAPES)}] {ETAPES[n - 1][1]}", file=sys.stderr)
        axe, info, structure, manuel = scan_live(a.url, out, progres=afficher)
    else:
        ap.error("Indiquer une URL ou --axe-json")
    report = build_report(axe, info, structure=structure, manuel=manuel)
    out.mkdir(parents=True, exist_ok=True)
    (out / "rapport-accessibilite.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Constats : {report['synthese']['constats']} | P1 {report['synthese']['par_priorite']['P1']} "
          f"| P2 {report['synthese']['par_priorite']['P2']} | P3 {report['synthese']['par_priorite']['P3']}")
    print(f"JSON : {out / 'rapport-accessibilite.json'}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
