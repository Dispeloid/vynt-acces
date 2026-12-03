// VYNT Acces : structure de la page, à la manière de HeadingsMap.
// Exécuté dans la page par audit_pages.py (Playwright). Reçoit la liste des sélecteurs CSS
// signalés par axe et renvoie :
//   - noeuds : repères (header, nav, main, footer, aside, form et section nommés, rôles ARIA)
//     et titres h1 à h6 (ou role="heading"), dans l'ordre du document, avec leur parent ;
//   - rattachements : pour chaque sélecteur, l'identifiant du nœud qui le contient.
// Un élément est rattaché au dernier titre qui le précède dans le même repère, sinon au repère,
// sinon à la racine (« hors repère »). Les éléments masqués (display:none, visibility:hidden,
// aria-hidden) sont ignorés ; un titre visuellement masqué mais lu par les lecteurs d'écran est gardé.
(selecteurs) => {
  const SECTIONNEMENT = "article, aside, main, nav, section";
  const ROLES_REPERES = ["banner", "navigation", "main", "contentinfo", "complementary", "search", "form", "region"];

  const texte = (s, max = 120) => {
    const t = (s || "").replace(/\s+/g, " ").trim();
    return t.length > max ? t.slice(0, max - 1) + "…" : t;
  };
  const nomAccessible = (el) => {
    const ids = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    const viaIds = texte(ids.map((id) => (document.getElementById(id) || {}).textContent || "").join(" "));
    return viaIds || texte(el.getAttribute("aria-label"));
  };
  const masque = (el) => {
    if (el.closest('[aria-hidden="true"]')) return true;
    if (typeof el.checkVisibility === "function") return !el.checkVisibility({ visibilityProperty: true });
    const s = getComputedStyle(el);
    return s.display === "none" || s.visibility === "hidden";
  };
  const roleRepere = (el) => {
    const explicite = (el.getAttribute("role") || "").trim().split(/\s+/)[0];
    if (ROLES_REPERES.includes(explicite)) {
      return (explicite === "form" || explicite === "region") && !nomAccessible(el) ? null : explicite;
    }
    if (explicite) return null;
    switch (el.tagName) {
      case "HEADER": return el.parentElement && el.parentElement.closest(SECTIONNEMENT) ? null : "banner";
      case "FOOTER": return el.parentElement && el.parentElement.closest(SECTIONNEMENT) ? null : "contentinfo";
      case "NAV": return "navigation";
      case "MAIN": return "main";
      case "ASIDE": return "complementary";
      case "SEARCH": return "search";
      case "SECTION": return nomAccessible(el) ? "region" : null;
      case "FORM": return nomAccessible(el) ? "form" : null;
      default: return null;
    }
  };
  const niveauTitre = (el) => {
    if (/^H[1-6]$/.test(el.tagName)) {
      const a = parseInt(el.getAttribute("aria-level"), 10);
      return Number.isInteger(a) && a > 0 ? a : parseInt(el.tagName[1], 10);
    }
    if (el.getAttribute("role") === "heading") {
      const a = parseInt(el.getAttribute("aria-level"), 10);
      return Number.isInteger(a) && a > 0 ? a : 2;
    }
    return null;
  };

  const noeuds = [{ id: "racine", type: "racine", parent: null, texte: document.title || "" }];
  const parElement = new Map();         // élément -> nœud
  const titres = [];                    // { el, noeud, conteneur }
  const piles = new Map();              // id du conteneur -> pile de titres ouverts
  let compteur = 0, niveauPrecedent = 0;

  const conteneurDe = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const n = parElement.get(p);
      if (n && n.type === "repere") return n;
    }
    return noeuds[0];
  };

  for (const el of document.body.querySelectorAll("*")) {
    const role = roleRepere(el);
    const niveau = role ? null : niveauTitre(el);
    if ((!role && !niveau) || masque(el)) continue;
    const conteneur = conteneurDe(el);
    const id = `n${++compteur}`;
    if (role) {
      const n = { id, type: "repere", role, balise: el.tagName.toLowerCase(), nom: nomAccessible(el), parent: conteneur.id };
      noeuds.push(n); parElement.set(el, n);
      continue;
    }
    const pile = piles.get(conteneur.id) || [];
    while (pile.length && pile[pile.length - 1].niveau >= niveau) pile.pop();
    const parent = pile.length ? pile[pile.length - 1] : conteneur;
    const n = {
      id, type: "titre", niveau, texte: texte(el.textContent), parent: parent.id,
      saut_de_niveau: niveauPrecedent > 0 && niveau > niveauPrecedent + 1,
      premier_titre_pas_h1: niveauPrecedent === 0 && niveau !== 1,
    };
    niveauPrecedent = niveau;
    pile.push(n); piles.set(conteneur.id, pile);
    noeuds.push(n); parElement.set(el, n); titres.push({ el, noeud: n, conteneur });
  }

  const rattachements = {};
  for (const sel of selecteurs || []) {
    let el = null;
    try { el = document.querySelector(sel); } catch (e) { el = null; }
    if (!el) { rattachements[sel] = null; continue; }
    if (parElement.has(el)) { rattachements[sel] = parElement.get(el).id; continue; }
    const conteneur = conteneurDe(el);
    let cible = conteneur;
    for (const t of titres) {
      if (t.conteneur !== conteneur) continue;
      if (t.el.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) cible = t.noeud;
      else break;
    }
    rattachements[sel] = cible.id;
  }
  return { noeuds, rattachements };
}
