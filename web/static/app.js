// VYNT Acces : petites améliorations, la page fonctionne aussi sans JavaScript.
(() => {
  // Bascule du thème (VYNT UI) : data-theme sur <html>, mémorisé. L'icône et le nom suivent le thème en CSS.
  for (const bouton of document.querySelectorAll("[data-bascule-theme]")) {
    bouton.addEventListener("click", () => {
      const racine = document.documentElement;
      racine.dataset.theme = racine.dataset.theme === "light" ? "dark" : "light";
      try { localStorage.setItem("vynt-theme", racine.dataset.theme); } catch (e) { /* stockage refusé */ }
    });
  }

  // En-tête VYNT UI : barre décollée sans requête scroll-state, menu refermé quand il n'a plus lieu d'être
  const entete = document.querySelector(".vynt-header");
  if (entete) {
    const menu = entete.querySelector("[popover]");
    const fermer = () => menu && menu.matches(":popover-open") && menu.hidePopover();
    if (!CSS.supports("container-type: scroll-state")) {
      const maj = () => entete.classList.toggle("vynt-header--stuck", window.scrollY > 0);
      window.addEventListener("scroll", maj, { passive: true });
      maj();
    }
    window.matchMedia("(min-width: 48em)").addEventListener("change", fermer);
    if (menu) menu.addEventListener("click", (e) => e.target.closest("a") && fermer());
  }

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

  // Choix de l'échantillon : nombre de pages cochées, annoncé aux lecteurs d'écran (sans bloquer l'envoi :
  // le serveur refuse au-delà de la limite, avec un message)
  const echantillon = document.querySelector("[data-echantillon]");
  if (echantillon) {
    const compte = document.getElementById("compte-pages");
    const max = Number(echantillon.dataset.max);
    const majCompte = () => {
      const n = echantillon.querySelectorAll('input[name="pages"]:checked').length;
      compte.textContent = `${n} page(s) cochée(s)` + (n > max ? `, c'est plus que la limite de ${max} : décochez-en ${n - max}.` : ".");
    };
    echantillon.addEventListener("change", majCompte);
    majCompte();
  }

  // Attente d'une réponse longue (lecture de l'accueil) : message et chargeur, bouton désactivé le temps de la requête
  for (const form of document.querySelectorAll("form[data-attente]")) {
    form.addEventListener("submit", () => {
      const bloc = form.querySelector("[data-attente-message]");
      const bouton = form.querySelector('button[type="submit"]');
      if (bloc) {
        bloc.hidden = false;
        bloc.querySelector("[data-attente-annonce]").textContent = "Lecture de la page d'accueil en cours…";
      }
      if (bouton) bouton.disabled = true;
    });
  }
  // Retour arrière : la page revient du cache, sans réponse en cours
  window.addEventListener("pageshow", (e) => {
    if (!e.persisted) return;
    for (const form of document.querySelectorAll("form[data-attente]")) {
      const bloc = form.querySelector("[data-attente-message]");
      if (bloc) bloc.hidden = true;
      const bouton = form.querySelector('button[type="submit"]');
      if (bouton) bouton.disabled = false;
    }
  });

  // Suivi d'une analyse : on interroge l'état toutes les 1,5 seconde. Seul le changement d'étape est annoncé
  // aux lecteurs d'écran (zone role="status") ; les précisions (arrêt du parcours clavier, temps) ne le sont pas.
  const suivi = document.querySelector("[data-suivi]");
  if (!suivi) return;
  const statut = document.getElementById("statut-scan");
  const texte = (id, valeur) => { const el = document.getElementById(id); if (el && el.textContent !== valeur) el.textContent = valeur; };
  const ETATS = { fait: "fait", "en-cours": "en cours", "a-venir": "à venir" };

  // Liste des étapes et barre de progression d'une analyse
  const majEtapes = (etape) => {
    const liste = document.getElementById("etapes");
    if (!liste || !etape) return;
    liste.querySelectorAll(".etape").forEach((li, i) => {
      const e = i + 1 < etape.numero ? "fait" : i + 1 === etape.numero ? "en-cours" : "a-venir";
      li.dataset.etat = e;
      if (e === "en-cours") li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      li.querySelector(".etape__etat").textContent = " : " + ETATS[e];
    });
    const barre = document.getElementById("progression");
    if (barre) barre.value = etape.numero - 0.5;
  };

  // Temps écoulé depuis le début de l'analyse
  const ecoule = document.getElementById("ecoule");
  const majEcoule = () => {
    if (!ecoule || !ecoule.dataset.depuis) return;
    const s = Math.max(0, Math.round((Date.now() - Date.parse(ecoule.dataset.depuis)) / 1000));
    ecoule.textContent = s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
  };
  if (ecoule) { majEcoule(); window.setInterval(majEcoule, 1000); }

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
      if (etat.faites !== undefined) {
        // Audit de site : page en cours et son étape
        const p = etat.en_cours;
        if (p) {
          texte("page-en-cours", `Page ${p.numero} en cours : ${p.url}`);
          texte("etape-page", p.etape ? `Étape ${p.etape.numero} sur ${p.etape.total} : ${p.etape.libelle}. ${p.etape.explication}` : "Démarrage de l'analyse de la page.");
          const barre = document.getElementById("progression");
          if (barre && p.etape) barre.value = etat.faites + (p.etape.numero - 0.5) / p.etape.total;
        }
      } else if (etat.statut === "en_cours") {
        // Analyse d'une page : étape, explication et précision
        const e = etat.etape;
        const cle = e ? e.cle : "";
        if (cle !== suivi.dataset.etape) {
          suivi.dataset.etape = cle;
          statut.textContent = e ? `Étape ${e.numero} sur ${e.total} : ${e.libelle}` : "Démarrage de l'analyse";
          texte("etape-explication", e ? e.explication : "La page va être chargée dans un navigateur, puis testée.");
          majEtapes(e);
        }
        texte("etape-detail", e ? e.detail : "");
        if (ecoule && etat.debut && !ecoule.dataset.depuis) {
          ecoule.dataset.depuis = etat.debut;
          document.getElementById("ecoule-bloc").hidden = false;
          majEcoule();
          window.setInterval(majEcoule, 1000);
        }
      }
    } catch (e) {
      // Réseau coupé : on réessaie au prochain tour
    }
    window.setTimeout(verifier, 1500);
  };
  window.setTimeout(verifier, 1500);
})();
