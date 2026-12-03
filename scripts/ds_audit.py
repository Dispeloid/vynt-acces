#!/usr/bin/env python3
"""VYNT Acces : audit du design system, avant toute page.

Lit les variables CSS générées (tokens.css) et une spécification des composants (états et paires
texte / fond). Vérifie le contraste WCAG de chaque état, et propose des tokens EXISTANTS qui
corrigent les échecs. Produit le même format de rapport que audit_pages.py.

Un état peut être déclaré décoratif ("decoratif": true) avec une justification écrite obligatoire.
Il n'est alors pas compté comme constat : il apparaît dans la liste "exclus" du rapport, avec son ratio
mesuré et sa justification, pour que l'exclusion reste visible et vérifiable.

Usage : python scripts/ds_audit.py --tokens tokens.css --composants examples/ds-composants.json --out dossier
"""
from __future__ import annotations
import argparse, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

SEUILS = {"texte": (4.5, "3.2", "Contraste du texte"), "grand_texte": (3.0, "3.2", "Contraste du grand texte"),
          "interface": (3.0, "3.3", "Contraste des composants d'interface")}

PRIMITIVE = re.compile(r"^(red|neutral|ambiance|error|warning|info|success|spacing|border-radius|font-size|stroke)-")

def parse_vars(css_text):
    return {m.group(1): m.group(2).strip() for m in re.finditer(r"--([\w-]+):\s*([^;]+);", css_text)}

def resolve(vars_, name, depth=0):
    if depth > 10 or name not in vars_:
        raise KeyError(name)
    v = vars_[name]
    ref = re.match(r"^var\(--([\w-]+)\)$", v)
    if ref:
        return resolve(vars_, ref.group(1), depth + 1)
    return v

def luminance(hex_):
    h = hex_.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    rgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

def ratio(a, b):
    la, lb = sorted([luminance(a), luminance(b)], reverse=True)
    return (la + 0.05) / (lb + 0.05)

def role_of(name):
    """Rôle d'un token, par intention. Une suggestion ne peut venir que du même rôle."""
    if name.startswith("status"):
        return "statut"
    if "focus" in name:
        return "focus"
    if "border" in name:
        return "bordure"
    if "bg" in name or "subtle" in name or "hover" in name or "pressed" in name:
        return "fond"
    return "couleur"

def suggestions(vars_, fg_hex, bg_hex, minimum, fg_name):
    """Corrections possibles : d'abord des sémantiques existantes du même rôle, sinon une primitive à créer."""
    base = luminance(fg_hex)
    role = role_of(fg_name)
    semantic, primitive = [], []
    for name in vars_:
        if name == fg_name:
            continue
        # Repli : seule la palette neutre peut servir de texte ou de bordure à créer (le rouge reste réservé au disque et aux boutons)
        if not PRIMITIVE.match(name) and role_of(name) != role:
            continue
        if PRIMITIVE.match(name) and not name.startswith("neutral-"):
            continue
        try:
            value = resolve(vars_, name)
        except KeyError:
            continue
        if not re.match(r"^#[0-9a-fA-F]{3,8}$", value):
            continue
        r = ratio(value, bg_hex)
        if r < minimum:
            continue
        item = (abs(luminance(value) - base), name, value, round(r, 2))
        (primitive if PRIMITIVE.match(name) else semantic).append(item)
    if semantic:
        semantic.sort()
        return [{"token": n, "valeur": v, "ratio": r, "a_creer": False} for _, n, v, r in semantic[:3]]
    primitive.sort()
    return [{"token": n, "valeur": v, "ratio": r, "a_creer": True} for _, n, v, r in primitive[:2]]

class SpecInvalide(ValueError):
    """Erreur dans la spécification des composants, à corriger avant l'audit."""

def verifier_exclusion(comp, etat):
    """Un état décoratif doit porter une justification écrite. Sans elle, l'exclusion est refusée."""
    if not etat.get("decoratif"):
        return False
    justification = str(etat.get("justification") or "").strip()
    if not justification:
        raise SpecInvalide(f"{comp['nom']}, état « {etat['etat']} » : déclaré décoratif sans justification. "
                           "Ajouter un champ \"justification\" qui explique pourquoi l'élément ne porte aucune information.")
    return True

def _exclu(comp, etat, critere, seuil, fg, bg):
    r = ratio(fg, bg) if fg and bg else None
    return {
        "composant": comp["nom"], "etat": etat["etat"], "texte": etat["texte"], "fond": etat["fond"],
        "critere_rgaa": critere, "seuil": seuil,
        "ratio": round(r, 2) if r is not None else None,
        "atteint_seuil": (r >= seuil) if r is not None else None,
        "justification": etat["justification"].strip(), "statut": "exclu",
    }

def audit(vars_, spec):
    findings, passes, totals, exclus = [], 0, 0, []
    for comp in spec["composants"]:
        for etat in comp["etats"]:
            seuil, critere, titre_seuil = SEUILS.get(etat.get("type", "texte"), SEUILS["texte"])
            if verifier_exclusion(comp, etat):
                try:
                    fg = resolve(vars_, etat["texte"]); bg = resolve(vars_, etat["fond"])
                except KeyError:
                    fg = bg = None
                exclus.append(_exclu(comp, etat, critere, seuil, fg, bg))
                continue
            totals += 1
            try:
                fg = resolve(vars_, etat["texte"]); bg = resolve(vars_, etat["fond"])
            except KeyError as e:
                findings.append(_finding(comp, etat, critere, titre_seuil, None, None, seuil,
                                         f"Token introuvable : --{e.args[0]}", []))
                continue
            r = ratio(fg, bg)
            if r >= seuil:
                passes += 1
                continue
            findings.append(_finding(comp, etat, critere, titre_seuil, fg, bg, seuil,
                                     None, suggestions(vars_, fg, bg, seuil, etat["texte"]), r))
    return findings, passes, totals, exclus

def _finding(comp, etat, critere, titre_seuil, fg, bg, seuil, erreur, sugg, r=None):
    if erreur:
        titre, resume = "Token manquant dans le design system", erreur
        recommandation = "Créer ou corriger le token référencé dans la spécification."
        priorite, sev = "P1", "élevée"
    else:
        titre = f"{titre_seuil} insuffisant : {comp['nom']}, état « {etat['etat']} »"
        resume = f"{etat['texte']} sur {etat['fond']} : {r:.2f}:1 (seuil {seuil}:1)"
        if sugg and not sugg[0]["a_creer"]:
            s = sugg[0]
            recommandation = (f"Remplacer --{etat['texte']} par --{s['token']} ({s['ratio']}:1) dans l'état « {etat['etat']} ». "
                              "Usage existant, aucune teinte ajoutée.")
            correctif = f"color: var(--{s['token']});"
        elif sugg:
            s = sugg[0]
            recommandation = (f"Aucune sémantique existante de même rôle n'atteint le seuil. Créer un token sémantique "
                              f"pointant vers la primitive --{s['token']} ({s['ratio']}:1), puis l'utiliser dans l'état « {etat['etat']} ».")
            correctif = f"/* à créer : --{etat['texte']} -> --{s['token']} */"
        else:
            recommandation = "Aucune couleur de la palette n'atteint le seuil sur ce fond : revoir le fond du composant."
            correctif = ""
        priorite = "P1" if r < 3 else "P2"
        sev = "élevée" if r < 3 else "moyenne"
    return {
        "id": "", "regle_axe": None, "critere_rgaa": critere, "theme": "Couleurs",
        "titre": titre, "severite": sev, "priorite": priorite, "effort": "S",
        "impact_utilisateur": "Le texte ou l'élément de ce composant est difficile à percevoir pour les personnes malvoyantes.",
        "recommandation": recommandation, "correctif": (correctif if not erreur else ""),
        "confiance": "élevée", "statut": "à corriger", "nombre_elements": 1,
        "elements": [{"cible": [comp["nom"], etat["etat"]], "resume": resume}],
        "suggestions": sugg, "reference": "", "composant": comp["nom"], "etat": etat["etat"],
    }

def build(vars_, spec, tokens_path):
    findings, passes, totals, exclus = audit(vars_, spec)
    for i, f in enumerate(findings, 1):
        f["id"] = f"DS-{i:03d}"
    by_p = {p: sum(1 for f in findings if f["priorite"] == p) for p in ("P1", "P2", "P3")}
    themes = {}
    for f in findings:
        themes[f["theme"]] = themes.get(f["theme"], 0) + 1
    return {
        "schema_version": "2.0.0", "type_audit": "design_system", "titre_rapport": "Audit du design system",
        "genere_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "outil": {"nom": "VYNT Acces ds_audit", "version": "1.0.0"},
        "page": {"url_demandee": f"design system : {tokens_path}", "url_finale": f"design system : {tokens_path}"},
        "perimetre": f"{len(spec['composants'])} composant(s), {totals} état(s) testé(s), {len(exclus)} exclu(s)",
        "synthese": {"constats": len(findings), "par_priorite": by_p, "par_theme": themes,
                     "points_a_verifier_axe": 0, "elements_concernes": len(findings),
                     "regles_passees": passes, "exclus": len(exclus)},
        "constats": findings, "exclus": exclus, "a_verifier_axe": [],
        "verifications_manuelles": [
            "Vérifier chaque état dans les interfaces réelles (état désactivé, erreur, focus clavier)",
            "Vérifier les contrastes avec les vraies polices et tailles d'écran (anti-crénelage, lumière ambiante)",
            "Tester le focus clavier de chaque composant interactif",
        ],
        "limites": [
            "L'audit porte sur les paires déclarées dans la spécification : une combinaison non déclarée n'est pas testée.",
            "Le contraste est calculé sur les couleurs unies : dégradés, images et ombres ne sont pas pris en compte.",
            "Les propositions de tokens sont des suggestions : leur sens et leur usage restent une décision de design.",
            "Un état déclaré décoratif n'est pas contrôlé : l'exclusion repose sur sa justification, qui reste à valider par une personne.",
        ],
    }

def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit du design system : contrastes des états de composants, avec corrections par tokens.")
    ap.add_argument("--tokens", required=True, help="Fichier tokens.css généré")
    ap.add_argument("--composants", required=True, help="Spécification JSON des composants")
    ap.add_argument("--out", default="vynt-acces-ds")
    a = ap.parse_args(argv)
    vars_ = parse_vars(Path(a.tokens).read_text(encoding="utf-8"))
    spec = json.loads(Path(a.composants).read_text(encoding="utf-8"))
    try:
        report = build(vars_, spec, a.tokens)
    except SpecInvalide as e:
        print(f"Spécification invalide : {e}", file=sys.stderr)
        return 2
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    (out / "rapport-accessibilite.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    s = report["synthese"]
    print(f"Constats : {s['constats']} | P1 {s['par_priorite']['P1']} | P2 {s['par_priorite']['P2']} | états réussis : {s['regles_passees']} | exclus : {s['exclus']}")
    print(f"JSON : {out / 'rapport-accessibilite.json'}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
