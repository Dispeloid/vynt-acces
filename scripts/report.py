#!/usr/bin/env python3
"""VYNT Acces : génère le rapport d'audit (Markdown + HTML) à partir du JSON produit par audit_pages.py ou ds_audit.py.

Usage : python scripts/report.py dossier/rapport-accessibilite.json --out dossier
"""
from __future__ import annotations
import argparse, html, json, os, sys
from pathlib import Path

PRIO_LABEL = {"P1": "À corriger en priorité", "P2": "À planifier", "P3": "Amélioration"}
PRIO_COLOR = {"P1": "#B01E28", "P2": "#B2731A", "P3": "#3E5C7A"}

STATUT_LABEL = {"ok": "✓ atteint", "echec": "✗ non atteint", "a_verifier": "à vérifier", "non_teste": "non testé"}

def _num(x):
    return "—" if x is None else f"{x:g}".replace(".", ",")

def contrastes_a_afficher(r):
    """Textes qui n'atteignent pas AA et AAA à la fois : échecs AA d'abord, puis AAA seul, puis à vérifier."""
    ordre = {"echec": 0, "ok": 1, "a_verifier": 2, "non_teste": 3}
    lignes = [c for c in r.get("contrastes", []) if not (c["statut_aa"] == "ok" and c["statut_aaa"] == "ok")]
    return sorted(lignes, key=lambda c: (ordre.get(c["statut_aa"], 9), c["ratio"] or 0))

def _cible_txt(c):
    return ", ".join(c["cible"]) if isinstance(c.get("cible"), list) else str(c.get("cible", ""))

def _taille_txt(c):
    if not c.get("taille"):
        return "—"
    return f"{c['taille']}, {c.get('graisse') or '?'}" + (" (grand texte)" if c.get("grand_texte") else "")

ROLE_LABEL = {"banner": "En-tête", "navigation": "Navigation", "main": "Contenu principal", "contentinfo": "Pied de page",
              "complementary": "Contenu complémentaire", "search": "Recherche", "form": "Formulaire", "region": "Région"}

def lignes_structure(r):
    """Arborescence à plat : (profondeur, libellé, détails) dans l'ordre du document."""
    st = r.get("structure")
    if not st:
        return []
    enfants = {}
    for n in st["noeuds"]:
        enfants.setdefault(n["parent"], []).append(n)
    titres = {c["id"]: c["titre"] for c in r.get("constats", [])}
    out = []

    def details(n):
        d = []
        if n.get("premier_titre_pas_h1"):
            d.append("⚠ premier titre de la page, mais pas un h1 (RGAA 9.1)")
        if n.get("saut_de_niveau"):
            d.append("⚠ saut de niveau de titre (RGAA 9.1)")
        if n["constats"]:
            d.append("constats : " + ", ".join(f"{i} {titres.get(i, '')}".strip() for i in n["constats"]))
        c = n["contrastes"]
        parts = [f"{c['echec_aa']} échec(s) AA"] * bool(c["echec_aa"]) + [f"{c['aaa_seulement']} AAA non atteint"] * bool(c["aaa_seulement"]) \
            + [f"{c['a_verifier']} à vérifier"] * bool(c["a_verifier"])
        if parts:
            d.append("contraste du texte : " + ", ".join(parts))
        return d

    def visite(n, prof):
        if n["type"] == "racine":
            lib = "Page (contenu hors repère)"
        elif n["type"] == "repere":
            lib = f"[{ROLE_LABEL.get(n['role'], n['role'])}" + (f" « {n['nom']} »" if n.get("nom") else "") + f"] {n['role']}"
        else:
            lib = f"h{n['niveau']} {n['texte'] or '(titre vide)'}"
        out.append((prof, lib, details(n)))
        for e in enfants.get(n["id"], []):
            visite(e, prof + 1)

    for racine in enfants.get(None, []):
        visite(racine, 0)
    return out

def _esc(s):
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ").strip()

def to_markdown(r, base=""):
    syn = r["synthese"]
    titre = r.get("titre_rapport", "Rapport d'accessibilité")
    page = r.get("page", {})
    L = [f"# {titre}", ""]
    L += [f"**Périmètre :** {_esc(page.get('url_finale') or page.get('url_demandee') or r.get('perimetre', 'non précisé'))}  ",
          f"**Généré le :** {r.get('genere_le', '')}  ",
          f"**Outil :** {_esc(r.get('outil', {}).get('nom', ''))} {_esc(r.get('outil', {}).get('version', ''))}", ""]

    L += ["## 1. Synthèse", ""]
    L.append(f"- **Constats :** {syn['constats']}")
    for p in ("P1", "P2", "P3"):
        L.append(f"- **{PRIO_LABEL[p]} ({p}) :** {syn['par_priorite'].get(p, 0)}")
    if syn.get("elements_concernes") is not None:
        L.append(f"- **Éléments concernés :** {syn['elements_concernes']}")
    L.append(f"- **Points à vérifier (non tranchés par l'outil) :** {syn.get('points_a_verifier_axe', 0)}")
    if syn.get("regles_passees") is not None:
        L.append(f"- **Contrôles réussis :** {syn['regles_passees']}")
    if r.get("exclus"):
        L.append(f"- **Éléments exclus (décoratifs, justifiés) :** {len(r['exclus'])}")
    if syn.get("par_theme"):
        L += ["", "Répartition par thématique RGAA :", ""]
        for t, n in sorted(syn["par_theme"].items(), key=lambda x: -x[1]):
            L.append(f"- {t} : {n}")
    L.append("")

    ct = syn.get("contraste_textes")
    if ct:
        L += [f"**Contraste du texte :** {ct['testes']} texte(s) testé(s). {ct['aa_et_aaa']} atteignent AA et AAA, "
              f"{ct['aa_seulement']} atteignent AA seulement, {ct['echec_aa']} n'atteignent pas AA, {ct['a_verifier']} à vérifier.", ""]
    if syn.get("couverture_rgaa"):
        L += [phrase_couverture(syn), ""]

    L += ["## 2. Ce qu'il faut corriger en premier", ""]
    p1 = [c for c in r["constats"] if c["priorite"] == "P1"]
    if p1:
        for c in p1:
            L.append(f"- **{c['id']}** {c['titre']} (critère RGAA {c['critere_rgaa']}) : {c['recommandation']}")
    else:
        L.append("Aucun constat de priorité P1 dans les contrôles automatisés.")
    L.append("")

    L += ["## 3. Tableau des constats", "",
          "| ID | Critère RGAA | Thème | Sévérité | Priorité | Effort | Éléments |",
          "|---|---|---|---|---|---|---|"]
    for c in r["constats"]:
        L.append(f"| {c['id']} | {c['critere_rgaa']} | {_esc(c['theme'])} | {_esc(c['severite'])} | {c['priorite']} | {c['effort']} | {c['nombre_elements']} |")
    if not r["constats"]:
        L.append("| — | — | — | — | — | — | — |")
    L.append("")

    L += ["## 4. Détail des constats", ""]
    for c in r["constats"]:
        L += [f"### {c['id']} : {c['titre']}", "",
              f"- **Critère RGAA :** {c['critere_rgaa']} ({_esc(c['theme'])})"
              + (f" : « {_esc(c['critere_intitule'])} »" if c.get("critere_intitule") else "")
              + (f" [fiche du critère]({c['lien_rgaa']})" if c.get("lien_rgaa") else ""),
              f"- **Sévérité :** {c['severite']} · **Priorité :** {c['priorite']} · **Effort :** {c['effort']}",
              f"- **Confiance :** {c['confiance']}" + (f" ({_esc(c['raison_confiance'])})" if c.get("raison_confiance") else "")
              + f" · **Statut :** {c['statut']}", ""]
        if c.get("note_correspondance"):
            L += [f"*Note sur la correspondance :* {_esc(c['note_correspondance'])}", ""]
        L += [
              f"**Impact pour l'utilisateur :** {c['impact_utilisateur']}", "",
              f"**Que faire :** {c['recommandation']}", ""]
        if c.get("correctif"):
            L += ["**Exemple de correction :**", "", "```html", c["correctif"], "```", ""]
        if c.get("elements"):
            L.append("**Éléments concernés :**")
            L.append("")
            for e in c["elements"]:
                cible = ", ".join(e["cible"]) if isinstance(e.get("cible"), list) else _esc(e.get("cible"))
                L.append(f"- `{cible}`" + (f" : {e['resume']}" if e.get("resume") else ""))
                v = e.get("vocalisation")
                if v and v.get("annonce"):
                    src = f" (nom tiré de : {v['source_du_nom_fr']})" if v.get("nom") and v.get("source_du_nom_fr") else ""
                    L.append(f"  - Lecteur d'écran (approximation) : « {v['annonce']} »{src}")
            L.append("")
        if c.get("reference"):
            L += [f"Documentation de la règle axe : {c['reference']}", ""]

    if r.get("structure"):
        rs = r["structure"]["resume"]
        L += ["## Structure de la page", "",
              f"{rs['titres']} titre(s) dont {rs['h1']} h1, {rs['reperes']} repère(s), {rs['sauts_de_niveau']} saut(s) de niveau. "
              "Chaque constat est rattaché au dernier titre qui le précède dans son repère.", ""]
        for prof, lib, det in lignes_structure(r):
            L.append("  " * prof + f"- **{_esc(lib)}**" + (" : " + " ; ".join(_esc(x) for x in det) if det else ""))
        if rs["elements_non_rattaches"]:
            L += ["", f"{rs['elements_non_rattaches']} élément(s) non rattaché(s) (iframe, shadow DOM ou élément disparu)."]
        L.append("")

    if r.get("contrastes"):
        L += ["## Contraste du texte : AA (RGAA) et AAA (WCAG)", "",
              "Le niveau AA correspond au critère RGAA 3.2 : un échec est une non-conformité. "
              "Le niveau AAA vient de WCAG (critère 1.4.6) : il est indiqué en plus, ce n'est pas une exigence du RGAA.", ""]
        lignes = contrastes_a_afficher(r)
        if lignes:
            L += ["| Élément | Ratio | Taille et graisse | Seuil AA | AA (RGAA 3.2) | Seuil AAA | AAA (WCAG 1.4.6) |",
                  "|---|---|---|---|---|---|---|"]
            for c in lignes:
                ratio = f"{_num(c['ratio'])}:1" if c.get("ratio") else "non mesuré"
                L.append(f"| `{_esc(_cible_txt(c))}` | {ratio} | {_esc(_taille_txt(c))} | {_num(c['seuil_aa'])}:1 | "
                         f"{STATUT_LABEL.get(c['statut_aa'], c['statut_aa'])} | {_num(c['seuil_aaa'])}:1 | {STATUT_LABEL.get(c['statut_aaa'], c['statut_aaa'])} |")
        else:
            L.append("Tous les textes testés atteignent AA et AAA.")
        L.append("")

    if r.get("exclus"):
        L += ["## Éléments exclus du contrôle", "",
              "Ces états sont déclarés décoratifs dans la spécification. Ils ne comptent pas comme constats, "
              "mais restent listés avec leur ratio mesuré pour que l'exclusion puisse être vérifiée.", ""]
        for x in r["exclus"]:
            mesure = f"{x['ratio']}:1 (seuil {x['seuil']}:1)" if x.get("ratio") is not None else "ratio non calculé (token introuvable)"
            L.append(f"- **{_esc(x['composant'])}, état « {_esc(x['etat'])} »** : exclu. "
                     f"{_esc(x['texte'])} sur {_esc(x['fond'])}, {mesure}, critère RGAA {x['critere_rgaa']}. "
                     f"Justification : {_esc(x['justification'])}")
        L.append("")

    if r.get("a_verifier_axe"):
        L += ["## 5. Points que l'outil n'a pas pu trancher", ""]
        for x in r["a_verifier_axe"]:
            L.append(f"- {x['titre']} ({x['nombre_elements']} élément(s)) : {x['message']}")
        L.append("")

    L += couverture_markdown(r)
    L += matiere_markdown(r, base)

    L += ["## 6. Vérifications à faire à la main", ""]
    for v in r.get("verifications_manuelles", []):
        L.append(f"- [ ] {v}")
    L.append("")

    L += ["## 7. Plan d'action", ""]
    for p in ("P1", "P2", "P3"):
        items = [c for c in r["constats"] if c["priorite"] == p]
        L.append(f"**{PRIO_LABEL[p]} ({p})**")
        L.append("")
        if items:
            for c in items:
                L.append(f"1. {c['titre']} : effort {c['effort']}")
        else:
            L.append("Rien à signaler.")
        L.append("")

    if r.get("ressources"):
        L += ["## Ressources officielles", ""]
        for x in r["ressources"]:
            L.append(f"- [{x['titre']}]({x['url']})")
        L.append("")

    L += ["## 8. Limites de la méthode", ""]
    for lim in r.get("limites", []):
        L.append(f"- {lim}")
    L += ["", "---", "*Ce rapport est une aide à la décision. Il ne certifie ni la conformité RGAA, ni WCAG, ni EN 301 549.*", ""]
    return "\n".join(L)

def _ratio_txt(x):
    return f"{x['ratio']}:1" if x.get("ratio") is not None else "non calculé"

def structure_html(r):
    lignes = lignes_structure(r)
    if not lignes:
        return ""
    h, prof_prec = [], -1
    for prof, lib, det in lignes:
        if prof > prof_prec:
            h.append("<ul>" * (prof - prof_prec))
        else:
            h.append("</li>" + "</ul></li>" * (prof_prec - prof))
        alerte = any(x.startswith("⚠") for x in det) or any(x.startswith("constats") for x in det)
        h.append(f"<li><strong>{html.escape(lib)}</strong>"
                 + (f"<br><span{' class=alerte' if alerte else ''}>{html.escape(' ; '.join(det))}</span>" if det else ""))
        prof_prec = prof
    h.append("</li>" + "</ul></li>" * prof_prec + "</ul>")
    rs = r["structure"]["resume"]
    return (f"<section><h2>Structure de la page</h2><p>{rs['titres']} titre(s) dont {rs['h1']} h1, {rs['reperes']} repère(s), "
            f"{rs['sauts_de_niveau']} saut(s) de niveau.</p>{''.join(h)}</section>")

def contrastes_html(r):
    if not r.get("contrastes"):
        return ""
    lignes = contrastes_a_afficher(r)
    if not lignes:
        corps = "<p>Tous les textes testés atteignent AA et AAA.</p>"
    else:
        rows = "".join(
            f"<tr><td><code>{html.escape(_cible_txt(c))}</code></td>"
            f"<td>{html.escape(_num(c['ratio']) + ':1' if c.get('ratio') else 'non mesuré')}</td>"
            f"<td>{html.escape(_taille_txt(c))}</td>"
            f"<td>{html.escape(STATUT_LABEL.get(c['statut_aa'], c['statut_aa']))} (seuil {_num(c['seuil_aa'])}:1)</td>"
            f"<td>{html.escape(STATUT_LABEL.get(c['statut_aaa'], c['statut_aaa']))} (seuil {_num(c['seuil_aaa'])}:1)</td></tr>"
            for c in lignes)
        corps = ("<table><thead><tr><th>Élément</th><th>Ratio</th><th>Taille et graisse</th>"
                 "<th>AA (RGAA 3.2)</th><th>AAA (WCAG 1.4.6)</th></tr></thead>"
                 f"<tbody>{rows}</tbody></table>")
    return ("<section><h2>Contraste du texte : AA (RGAA) et AAA (WCAG)</h2>"
            "<p>AA = critère RGAA 3.2, un échec est une non-conformité. AAA = WCAG 1.4.6, indiqué en plus.</p>"
            f"{corps}</section>")

def exclus_html(r):
    if not r.get("exclus"):
        return ""
    rows = "".join(
        f"<tr><td>{html.escape(x['composant'])}</td><td>{html.escape(x['etat'])}</td>"
        f"<td>{_ratio_txt(x)} (seuil {x['seuil']}:1)</td>"
        f"<td><span class='tag' style='background:#475569'>exclu</span></td>"
        f"<td>{html.escape(x['justification'])}</td></tr>"
        for x in r["exclus"])
    return ("<section><h2>Éléments exclus du contrôle</h2>"
            "<p>Déclarés décoratifs dans la spécification. Ils ne comptent pas comme constats.</p>"
            "<table><thead><tr><th>Composant</th><th>État</th><th>Ratio mesuré</th><th>Statut</th><th>Justification</th></tr></thead>"
            f"<tbody>{rows}</tbody></table></section>")

RESULTAT_COULEUR = {"erreur": "#B01E28", "a_verifier": "#9A5B00", "indice": "#9A5B00", "aucune_erreur": "#1D6B3A",
                    "non_applicable": "#475569", "sans_objet_probable": "#475569", "manuel": "#334155"}
MATIERE_LABEL = {"images": "images", "images_porteuses": "images", "images_decoratives": "images", "cadres": "cadres",
                 "medias": "médias", "tableaux": "tableaux", "liens": "liens", "champs": "champs", "langues": "langues",
                 "documents": "documents", "titre": "titre de la page", "structure": "structure de la page",
                 "clavier": "parcours au clavier", "zoom_200": "capture zoom 200 %", "largeur_320": "capture 320 px",
                 "espacements": "capture espacements", "sans_css": "capture sans CSS", "capture": "capture de la page"}

def couverture_par_thematique(r):
    """Regroupe les 106 critères par thématique, dans l'ordre officiel."""
    groupes = {}
    for c in r.get("couverture_rgaa") or []:
        groupes.setdefault(c["thematique"], []).append(c)
    return groupes

def phrase_couverture(syn):
    cv = syn.get("couverture_rgaa")
    if not cv:
        return ""
    m, res = cv["par_methode"], cv["par_resultat"]
    extra = ""
    if res.get("indice") or res.get("sans_objet_probable"):
        extra = (f"{res.get('indice', 0)} avec un indice de problème, "
                 f"{res.get('sans_objet_probable', 0)} probablement sans objet, ")
    return (f"**Couverture RGAA :** sur {cv['criteres']} critères, {m['automatique']} sont testés automatiquement, "
            f"{m['en_partie']} en partie et {m['manuelle']} se vérifient uniquement à la main. "
            f"Sur cette page : {res['erreur']} critère(s) avec erreur détectée, {res['a_verifier']} à vérifier, "
            f"{res['aucune_erreur']} sans erreur détectée, {res['non_applicable']} sans élément concerné, "
            f"{extra}{res['manuel']} à vérifier à la main.")

def _resultat_txt(c):
    t = c["resultat_fr"] + (f" ({', '.join(c['constats'])})" if c["constats"] else "")
    raison = (c.get("aide") or {}).get("raison_sans_objet")
    return t + (f" : {raison}" if raison else "")

def _comment_verifier(c):
    aide = c.get("aide") or {}
    morceaux = [f"⚠ {i}" for i in aide.get("indices", [])]
    if aide.get("consigne"):
        morceaux.append(aide["consigne"])
    mat = sorted({MATIERE_LABEL.get(m, m) for m in aide.get("matiere", [])})
    if mat:
        morceaux.append("Voir : " + ", ".join(mat) + ".")
    if aide.get("portee") == "site":
        morceaux.append("Se juge sur plusieurs pages du site.")
    return " ".join(morceaux)

def couverture_markdown(r):
    groupes = couverture_par_thematique(r)
    if not groupes:
        return []
    L = ["## Couverture des 106 critères RGAA", "",
         "Pour chaque critère : ce que l'outil sait tester (méthode), ce qu'il a trouvé sur cette page (résultat) "
         "et comment finir la vérification à la main. « Aucune erreur détectée » ne veut pas dire « conforme », "
         "et « probablement sans objet » reste à confirmer.", ""]
    for theme, crits in groupes.items():
        L += [f"### {theme}", "", "| Critère | Intitulé | Méthode | Résultat | Comment vérifier |", "|---|---|---|---|---|"]
        for c in crits:
            L.append(f"| [{c['numero']}]({c['lien']}) | {_esc(c['intitule'])} | {c['methode_fr']} | {_esc(_resultat_txt(c))} | {_esc(_comment_verifier(c))} |")
        L.append("")
    return L

def _oui_non(v):
    return "oui" if v else "non"

def matiere_markdown(r, base=""):
    m = r.get("aide_manuelle")
    if not m:
        return []
    p = m.get("presence", {})
    L = ["## Matière pour les vérifications à la main", "",
         "L'outil ne juge pas ces éléments : il les rassemble pour que la vérification aille vite.", "",
         f"**Sur la page :** {p.get('images', 0)} image(s) dont {p.get('images_decoratives', 0)} décorative(s), "
         f"{p.get('liens', 0)} lien(s), {p.get('champs', 0)} champ(s), {p.get('tableaux', 0)} tableau(x), "
         f"{p.get('medias', 0)} média(s), {p.get('cadres', 0)} cadre(s), {p.get('documents', 0)} document(s) à télécharger.", "",
         f"**Titre de la page :** « {_esc(m.get('titre'))} ». **Langue :** {_esc(m.get('langue')) or 'absente'}.", ""]
    cl = m.get("clavier")
    if cl:
        L += ["### Parcours au clavier", "",
              f"{len(cl['arrets'])} arrêt(s) avec la touche Tab"
              + (" (limite atteinte, la suite n'est pas parcourue)" if cl.get("limite_atteinte") else "") + ". "
              "Chaque arrêt a deux captures : avec le focus et sans. Si elles sont identiques, le focus ne se voit probablement pas.", "",
              "| Ordre | Élément | Nom | Focus visible ? | Captures |", "|---|---|---|---|---|"]
        for a in cl["arrets"]:
            vis = {True: "probablement", False: "⚠ aucun changement à l'écran", None: "non mesuré"}[a.get("focus_visible_probable")]
            cap = (f"[avec]({base}{a['capture_focus']}) · [sans]({base}{a['capture_sans_focus']})" if a.get("capture_focus") else "")
            L.append(f"| {a['ordre']} | `{_esc(a['selecteur'])}` | {_esc(a['nom'])} | {vis} | {cap} |")
        if cl.get("piege_probable"):
            L.append(f"\n⚠ Le focus reste bloqué sur `{_esc(cl['piege_probable'])}` : piège au clavier possible (12.9).")
        L.append("")
    caps = m.get("captures") or {}
    if caps:
        L += ["### Captures", "",
              f"- [Page entière]({base}{caps['page']})" if caps.get("page") else "",
              f"- [Zoom 200 %]({base}{caps['zoom_200']}) (10.4)"
              + (" : ⚠ défilement horizontal" if m.get("defilement_horizontal_zoom_200") else ""),
              f"- [320 px de large]({base}{caps['largeur_320']}) (10.11)"
              + (" : ⚠ défilement horizontal" if m.get("defilement_horizontal_320") else ""),
              f"- [Espacements du texte augmentés]({base}{caps['espacements']}) (10.12)",
              f"- [Page sans CSS]({base}{caps['sans_css']}) (10.1 à 10.3)", ""]
    if m.get("images"):
        L += ["### Images et alternatives (1.2, 1.3, 1.6, 1.8)", "", "| Image | Alternative | Décorative | Taille |", "|---|---|---|---|"]
        for i in m["images"]:
            if i["alt"] is None and not i["nom_aria"]:
                alt = "absente"
            elif i["alt"] == "":
                alt = 'vide (alt="")'
            else:
                alt = f"« {_esc(i['alt'] if i['alt'] is not None else i['nom_aria'])} »"
            L.append(f"| `{_esc(i['selecteur'])}` ({i['type']}) | {alt} | {_oui_non(i['decorative'])} | {i['largeur']}×{i['hauteur']} |")
        L.append("")
    if m.get("liens"):
        L += ["### Liens et contexte (6.1)", "", "| Intitulé | Contexte | Destination | Nouvelle fenêtre |", "|---|---|---|---|"]
        for l in m["liens"]:
            L.append(f"| {_esc(l['intitule']) or '(vide)'} | {_esc(l['contexte'])} | {_esc(l['href'])} | {_oui_non(l['nouvelle_fenetre'])} |")
        L.append("")
    if m.get("champs"):
        L += ["### Champs et étiquettes (11.x)", "", "| Champ | Type | Étiquette | Vient de | Obligatoire | autocomplete |", "|---|---|---|---|---|---|"]
        for c in m["champs"]:
            L.append(f"| `{_esc(c['selecteur'])}` | {c['type']} | {_esc(c['etiquette']) or '(aucune)'} | {c['source_etiquette'] or '-'} "
                     f"| {_oui_non(c['obligatoire'])} | {_esc(c['autocomplete']) or '-'} |")
        L.append("")
    if m.get("tableaux"):
        L += ["### Tableaux (5.x)", "", "| Tableau | Titre | En-têtes | Lignes | Mise en forme |", "|---|---|---|---|---|"]
        for t in m["tableaux"]:
            L.append(f"| `{_esc(t['selecteur'])}` | {_esc(t['legende']) or '(aucun)'} | {t['entetes']} | {t['lignes']} | {_oui_non(t['presentation'])} |")
        L.append("")
    for cle, titre, cols in (("cadres", "Cadres (2.x)", ("title", "src")), ("medias", "Médias (4.x)", ("type", "src", "sous_titres")),
                             ("langues", "Changements de langue (8.7, 8.8)", ("lang", "texte")),
                             ("documents", "Documents à télécharger (13.3)", ("intitule", "href"))):
        if m.get(cle):
            L += [f"### {titre}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
            for x in m[cle]:
                L.append("| " + " | ".join(_esc(x.get(k)) if x.get(k) is not None else "-" for k in cols) + " |")
            L.append("")
    return L

def couverture_html(r):
    groupes = couverture_par_thematique(r)
    if not groupes:
        return ""
    blocs = []
    for theme, crits in groupes.items():
        nb_err = sum(1 for c in crits if c["resultat"] == "erreur")
        nb_ind = sum(1 for c in crits if c["resultat"] == "indice")
        rows = "".join(
            f"<tr><td><a href='{html.escape(c['lien'])}'>{html.escape(c['numero'])}</a></td>"
            f"<td>{html.escape(c['intitule'])}</td><td>{html.escape(c['methode_fr'])}</td>"
            f"<td class=res><span class='tag' style='background:{RESULTAT_COULEUR.get(c['resultat'], '#334155')}'>{html.escape(c['resultat_fr'])}</span>"
            + (f"<br><small>{html.escape(', '.join(c['constats']))}</small>" if c["constats"] else "")
            + (f"<br><small>{html.escape(c['aide']['raison_sans_objet'])}</small>" if (c.get('aide') or {}).get('raison_sans_objet') else "")
            + "</td>"
            + "<td>" + "".join(f"<p class=alerte>⚠ {html.escape(i)}</p>" for i in (c.get("aide") or {}).get("indices", []))
            + html.escape(_comment_verifier({**c, "aide": {**(c.get("aide") or {}), "indices": []}})) + "</td></tr>"
            for c in crits)
        resume = (f"{theme} : {len(crits)} critère(s)" + (f", {nb_err} avec erreur" if nb_err else "")
                  + (f", {nb_ind} avec indice" if nb_ind else ""))
        blocs.append(f"<details{' open' if nb_err or nb_ind else ''}><summary>{html.escape(resume)}</summary>"
                     "<table><thead><tr><th>Critère</th><th>Intitulé</th><th>Méthode</th><th>Résultat</th><th>Comment vérifier</th></tr></thead>"
                     f"<tbody>{rows}</tbody></table></details>")
    return ("<section><h2>Couverture des 106 critères RGAA</h2>"
            f"<p>{html.escape(phrase_couverture(r['synthese']).replace('**', ''))}</p>"
            "<p>« Aucune erreur détectée » ne veut pas dire « conforme », et « probablement sans objet » reste à confirmer.</p>"
            f"{''.join(blocs)}</section>")

def _img(src, alt, cls="vignette"):
    return f"<img class={cls} src='{html.escape(src)}' alt='{html.escape(alt)}' loading=lazy>"

def matiere_html(r, base=""):
    m = r.get("aide_manuelle")
    if not m:
        return ""
    parts = ["<section><h2>Matière pour les vérifications à la main</h2>",
             "<p>L'outil ne juge pas ces éléments : il les rassemble pour que la vérification aille vite.</p>"]
    cl = m.get("clavier")
    if cl:
        rows = []
        for a in cl["arrets"]:
            vis = {True: "probablement", False: "<span class=alerte>⚠ aucun changement à l'écran</span>", None: "non mesuré"}[a.get("focus_visible_probable")]
            caps = (_img(base + a["capture_focus"], f"Arrêt {a['ordre']} avec le focus") + " "
                    + _img(base + a["capture_sans_focus"], f"Arrêt {a['ordre']} sans le focus")) if a.get("capture_focus") else ""
            rows.append(f"<tr><td>{a['ordre']}</td><td><code>{html.escape(a['selecteur'])}</code><br>{html.escape(a['nom'])}</td>"
                        f"<td>{vis}</td><td class=focus>{caps}</td></tr>")
        parts.append("<h3>Parcours au clavier (10.7, 12.8, 12.9)</h3>"
                     "<p>À chaque appui sur Tab : la capture avec le focus, puis sans. Si les deux sont identiques, le focus ne se voit probablement pas.</p>"
                     + (f"<p class=alerte>⚠ Le focus reste bloqué sur <code>{html.escape(cl['piege_probable'])}</code>.</p>" if cl.get("piege_probable") else "")
                     + "<table><thead><tr><th>Ordre</th><th>Élément</th><th>Focus visible ?</th><th>Avec / sans focus</th></tr></thead>"
                     f"<tbody>{''.join(rows)}</tbody></table>")
    caps = m.get("captures") or {}
    if caps:
        fig = lambda k, t, alerte=False: (f"<figure><a href='{html.escape(base + caps[k])}'>{_img(base + caps[k], t, 'capture')}</a>"
                                           f"<figcaption>{html.escape(t)}{' : <span class=alerte>⚠ défilement horizontal</span>' if alerte else ''}</figcaption></figure>")
        parts.append("<h3>Captures</h3><div class=captures>"
                     + fig("zoom_200", "Zoom 200 % (10.4)", m.get("defilement_horizontal_zoom_200"))
                     + fig("largeur_320", "320 px de large (10.11)", m.get("defilement_horizontal_320"))
                     + fig("espacements", "Espacements augmentés (10.12)")
                     + fig("sans_css", "Sans CSS (10.1 à 10.3)") + "</div>")
    if m.get("images"):
        rows = "".join(
            f"<tr><td>{_img(i['src'], '') if i['src'].startswith(('http', 'data:image')) else ''}<br><code>{html.escape(i['selecteur'])}</code></td>"
            f"<td>{'<span class=alerte>absente</span>' if i['alt'] is None and not i['nom_aria'] else ('vide (alt=&quot;&quot;)' if i['alt'] == '' else '« ' + html.escape(i['alt'] if i['alt'] is not None else i['nom_aria']) + ' »')}</td>"
            f"<td>{_oui_non(i['decorative'])}</td></tr>" for i in m["images"])
        parts.append("<h3>Images et alternatives (1.2, 1.3, 1.6, 1.8)</h3><table><thead><tr><th>Image</th><th>Alternative</th><th>Décorative</th></tr></thead>"
                     f"<tbody>{rows}</tbody></table>")
    if m.get("liens"):
        rows = "".join(f"<tr><td>{html.escape(l['intitule']) or '<span class=alerte>(vide)</span>'}</td><td>{html.escape(l['contexte'])}</td>"
                       f"<td><code>{html.escape(l['href'])}</code></td><td>{_oui_non(l['nouvelle_fenetre'])}</td></tr>" for l in m["liens"])
        parts.append("<h3>Liens et contexte (6.1)</h3><table><thead><tr><th>Intitulé</th><th>Contexte</th><th>Destination</th><th>Nouvelle fenêtre</th></tr></thead>"
                     f"<tbody>{rows}</tbody></table>")
    if m.get("champs"):
        rows = "".join(f"<tr><td><code>{html.escape(c['selecteur'])}</code></td><td>{html.escape(c['type'])}</td>"
                       f"<td>{html.escape(c['etiquette']) or '<span class=alerte>(aucune)</span>'}</td><td>{html.escape(c['source_etiquette'] or '-')}</td>"
                       f"<td>{_oui_non(c['obligatoire'])}</td><td>{html.escape(c['autocomplete'] or '-')}</td></tr>" for c in m["champs"])
        parts.append("<h3>Champs et étiquettes (11.x)</h3><table><thead><tr><th>Champ</th><th>Type</th><th>Étiquette</th><th>Vient de</th>"
                     f"<th>Obligatoire</th><th>autocomplete</th></tr></thead><tbody>{rows}</tbody></table>")
    parts.append("</section>")
    return "".join(parts)

def to_html(r, md, base=""):
    syn = r["synthese"]
    rows = "".join(
        f"<tr><td>{html.escape(c['id'])}</td><td>{html.escape(c['titre'])}</td>"
        f"<td>{html.escape(c['critere_rgaa'])}</td>"
        f"<td><span class='tag' style='background:{PRIO_COLOR.get(c['priorite'], '#475569')}'>{c['priorite']}</span></td>"
        f"<td>{html.escape(c['recommandation'])}</td></tr>"
        for c in r["constats"]) or "<tr><td colspan=5>Aucun constat automatisé.</td></tr>"
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(r.get('titre_rapport', 'Rapport d accessibilité'))}</title>
<style>
:root{{color-scheme:light}}body{{font:16px/1.55 system-ui,sans-serif;max-width:1100px;margin:40px auto;padding:0 22px;color:#172033;background:#f8fafc}}
section{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:22px;margin-bottom:18px}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:10px;border-bottom:1px solid #e2e8f0;vertical-align:top}}th{{background:#f1f5f9}}
.tag{{color:#fff;border-radius:999px;padding:2px 9px;font-size:13px}}
.alerte{{color:#B01E28}}img.vignette{{max-width:220px;max-height:120px;border:1px solid #cbd5e1;vertical-align:top;margin:2px}}img.capture{{width:100%;max-height:420px;object-fit:cover;object-position:top;border:1px solid #cbd5e1}}.captures{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}figure{{margin:0}}td.focus{{min-width:16rem}}summary{{cursor:pointer;font-weight:600;padding:8px 0}}td.res{{min-width:13rem}}.res .tag{{display:inline-block}}details table{{margin-bottom:12px}}ul ul{{border-left:1px solid #e2e8f0;margin-left:6px}}
pre{{white-space:pre-wrap;background:#0f172a;color:#e2e8f0;padding:16px;border-radius:10px;font-size:13px;overflow-wrap:anywhere}}
</style></head><body>
<section><h1>{html.escape(r.get('titre_rapport', 'Rapport d accessibilité'))}</h1>
<p>{syn['constats']} constat(s) · P1 : {syn['par_priorite'].get('P1', 0)} · P2 : {syn['par_priorite'].get('P2', 0)} · P3 : {syn['par_priorite'].get('P3', 0)}</p></section>
<section><h2>Constats</h2><table><thead><tr><th>ID</th><th>Constat</th><th>Critère RGAA</th><th>Priorité</th><th>Que faire</th></tr></thead><tbody>{rows}</tbody></table></section>
{structure_html(r)}
{contrastes_html(r)}
{exclus_html(r)}
{couverture_html(r)}
{matiere_html(r, base)}
<section><h2>Rapport détaillé</h2><pre>{html.escape(md)}</pre></section>
<footer style="color:#64748b">Aide à l'analyse. Ne certifie ni RGAA, ni WCAG, ni EN 301 549.</footer>
</body></html>"""

def main(argv=None):
    ap = argparse.ArgumentParser(description="Génère le rapport d'accessibilité (Markdown et HTML).")
    ap.add_argument("json_in")
    ap.add_argument("--out", default="rapport")
    ap.add_argument("--titre", default=None)
    a = ap.parse_args(argv)
    r = json.loads(Path(a.json_in).read_text(encoding="utf-8"))
    if a.titre:
        r["titre_rapport"] = a.titre
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    # Les captures sont rangées à côté du JSON : chemin relatif depuis le dossier du rapport
    base = os.path.relpath(Path(a.json_in).resolve().parent, out.resolve()).replace(os.sep, "/")
    base = "" if base == "." else base + "/"
    md = to_markdown(r, base)
    (out / "rapport.md").write_text(md, encoding="utf-8")
    (out / "rapport.html").write_text(to_html(r, md, base), encoding="utf-8")
    print(f"Rapport : {out / 'rapport.md'} et {out / 'rapport.html'}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
