"""VYNT Acces : grille d'évaluation RGAA.

L'outil propose, la personne décide. Pour chacun des 106 critères, la personne choisit conforme, non conforme
ou non applicable, avec une note. L'outil ne propose jamais « conforme » : seulement « non conforme » quand
axe-core a trouvé une erreur, et « non applicable » quand la page ne contient pas l'élément concerné.

Taux de conformité, règle du RGAA (accessibilite.numerique.gouv.fr, « Évaluation de la conformité ») :
critères validés divisés par critères applicables, soit conformes ÷ (conformes + non conformes).
Sur une seule page, c'est le taux de cette page : une déclaration d'accessibilité demande un échantillon de pages.
"""
from __future__ import annotations

STATUTS = {"conforme": "Conforme", "non_conforme": "Non conforme", "non_applicable": "Non applicable"}
NON_EVALUE = "non_evalue"
NOTE_MAX = 2000
REGLE_TAUX = "critères conformes ÷ (conformes + non conformes), règle du RGAA"


class SaisieRefusee(ValueError):
    """Réponse de formulaire impossible à enregistrer, avec un message à montrer tel quel."""


def suggestion(c: dict) -> dict | None:
    """Réponse proposée pour un critère de couverture_rgaa, ou None. Jamais « conforme »."""
    r = c.get("resultat")
    if r == "erreur":
        constats = ", ".join(c.get("constats") or [])
        return {"statut": "non_conforme",
                "raison": "erreur détectée par axe-core" + (f" ({constats})" if constats else "")}
    if r == "sans_objet_probable":
        raison = (c.get("aide") or {}).get("raison_sans_objet") or "élément absent de la page"
        return {"statut": "non_applicable", "raison": raison}
    if r == "non_applicable":
        return {"statut": "non_applicable", "raison": "les tests automatiques n'ont trouvé aucun élément concerné"}
    return None


def suggestions(couverture: list[dict]) -> dict[str, dict]:
    return {c["numero"]: s for c in couverture if (s := suggestion(c))}


def lire_formulaire(formulaire, couverture: list[dict], actuels: dict) -> dict:
    """Réponses du formulaire fusionnées avec les réponses déjà enregistrées.
    Un critère absent du formulaire garde sa réponse ; « non évalué » efface la réponse."""
    criteres = dict(actuels)
    for c in couverture:
        n = c["numero"]
        statut = formulaire.get(f"statut-{n}")
        note = (formulaire.get(f"note-{n}") or "").strip()
        if statut is None and f"note-{n}" not in formulaire:
            continue
        if statut is None:
            statut = (actuels.get(n) or {}).get("statut", NON_EVALUE)
        if statut != NON_EVALUE and statut not in STATUTS:
            raise SaisieRefusee(f"Critère {n} : réponse inconnue.")
        if len(note) > NOTE_MAX:
            raise SaisieRefusee(f"Critère {n} : la note dépasse {NOTE_MAX} caractères.")
        if statut == NON_EVALUE and not note:
            criteres.pop(n, None)
        else:
            criteres[n] = {"statut": statut, "note": note}
    return criteres


def bilan(criteres: dict, total: int) -> dict:
    """Comptes et taux de conformité. Le taux est provisoire tant que des critères restent non évalués."""
    compte = {k: sum(1 for v in criteres.values() if v["statut"] == k) for k in STATUTS}
    evalues = sum(compte.values())
    compte[NON_EVALUE] = total - evalues
    applicables = compte["conforme"] + compte["non_conforme"]
    taux = round(100 * compte["conforme"] / applicables, 2) if applicables else None
    return {"criteres_total": total, "evalues": evalues, "compte": compte, "taux_conformite": taux,
            "provisoire": evalues < total, "regle_taux": REGLE_TAUX}


def taux_txt(taux: float | None) -> str:
    """72.5 → « 72,5 % », 100.0 → « 100 % », None → « — »."""
    if taux is None:
        return "—"
    return f"{round(taux, 1):g}".replace(".", ",") + " %"


def pour_export(grille: dict, couverture: list[dict]) -> dict | None:
    """Bloc « evaluation » ajouté au rapport exporté. None si personne n'a encore rien évalué."""
    criteres = grille.get("criteres") or {}
    if not criteres:
        return None
    sugg = suggestions(couverture)
    ordre = [c["numero"] for c in couverture]
    return {
        "modifie_le": grille.get("modifie_le"),
        **bilan(criteres, len(couverture)),
        "criteres": [{"numero": n, "statut": criteres[n]["statut"], "note": criteres[n].get("note", ""),
                      "suggestion": (sugg.get(n) or {}).get("statut")}
                     for n in ordre if n in criteres],
    }
