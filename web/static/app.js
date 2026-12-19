// VYNT Acces : petites améliorations, la page fonctionne aussi sans JavaScript.
(() => {
  // Après une erreur de formulaire, le focus va au résumé des erreurs
  const resume = document.querySelector("[data-focus]");
  if (resume) resume.focus();

  // Grille d'évaluation : prévenir avant de quitter la page avec des réponses non enregistrées
  const grille = document.querySelector("[data-grille]");
  if (grille) {
    let modifie = grille.hasAttribute("data-modifie");
    grille.addEventListener("input", () => { modifie = true; });
    grille.addEventListener("change", () => { modifie = true; });
    grille.addEventListener("submit", () => { modifie = false; });
    window.addEventListener("beforeunload", (e) => {
      if (!modifie) return;
      e.preventDefault();
      e.returnValue = "";
    });
  }

  // Suivi d'une analyse : on interroge l'état toutes les 2 secondes, le message est lu par les lecteurs d'écran
  const suivi = document.querySelector("[data-suivi]");
  if (!suivi) return;
  const statut = document.getElementById("statut-scan");
  let dernier = "";
  const verifier = async () => {
    try {
      const rep = await fetch(suivi.dataset.suivi, { headers: { Accept: "application/json" } });
      const etat = await rep.json();
      // Audit de site : une page de plus est analysée, on recharge pour l'afficher dans le tableau et le bilan
      if (etat.faites !== undefined && String(etat.faites) !== suivi.dataset.faites) {
        window.location.reload();
        return;
      }
      if (etat.statut === "termine" || etat.statut === "echec") {
        statut.textContent = etat.statut === "termine" ? "Analyse terminée. Chargement du rapport…" : "L'analyse a échoué. Chargement du détail…";
        window.location.reload();
        return;
      }
      if (etat.statut !== dernier && etat.statut === "en_cours" && dernier === "en_attente") {
        statut.textContent = "Analyse en cours : la page est chargée dans un navigateur, puis testée.";
      }
      dernier = etat.statut;
    } catch (e) {
      // Réseau coupé : on réessaie au prochain tour
    }
    window.setTimeout(verifier, 2000);
  };
  window.setTimeout(verifier, 2000);
})();
