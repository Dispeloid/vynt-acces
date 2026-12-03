// VYNT Acces : matière pour les vérifications à la main.
// Exécuté dans la page par aide_manuelle.py (Playwright). Ne juge rien : rassemble ce qu'une personne
// doit regarder pour trancher un critère RGAA (images et alternatives, liens et contexte, champs et
// étiquettes, tableaux, médias, cadres, changements de langue, documents à télécharger), et compte
// ce qui est présent pour repérer les critères probablement sans objet.
// Les éléments masqués (display:none, visibility:hidden, aria-hidden) sont ignorés.
() => {
  const MAX = { images: 60, liens: 150, champs: 80, tableaux: 20, medias: 20, cadres: 20, langues: 40 };
  const EXT_DOCS = /\.(pdf|docx?|xlsx?|pptx?|odt|ods|odp|rtf|csv|zip|epub)(\?|#|$)/i;

  const texte = (s, max = 160) => {
    const t = (s || "").replace(/\s+/g, " ").trim();
    return t.length > max ? t.slice(0, max - 1) + "…" : t;
  };
  const masque = (el) => {
    if (el.closest('[aria-hidden="true"]')) return true;
    if (typeof el.checkVisibility === "function") return !el.checkVisibility({ visibilityProperty: true });
    const s = getComputedStyle(el);
    return s.display === "none" || s.visibility === "hidden";
  };
  const selecteur = (el) => {
    if (el.id && document.querySelectorAll(`#${CSS.escape(el.id)}`).length === 1) return `#${CSS.escape(el.id)}`;
    const parts = [];
    for (let e = el; e && e.nodeType === 1 && e !== document.documentElement; e = e.parentElement) {
      if (e.id && document.querySelectorAll(`#${CSS.escape(e.id)}`).length === 1) { parts.unshift(`#${CSS.escape(e.id)}`); break; }
      let i = 1;
      for (let s = e.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === e.tagName) i++;
      parts.unshift(`${e.tagName.toLowerCase()}:nth-of-type(${i})`);
    }
    return parts.join(" > ");
  };
  const parIds = (el, attr) => texte((el.getAttribute(attr) || "").split(/\s+/).filter(Boolean)
    .map((id) => (document.getElementById(id) || {}).textContent || "").join(" "));
  // Nom accessible approché : aria-labelledby, aria-label, puis contenu (avec l'alt des images) et title.
  const contenu = (el) => {
    let t = "";
    for (const n of el.childNodes) {
      if (n.nodeType === 3) t += n.textContent;
      else if (n.nodeType === 1 && !masque(n)) t += " " + (n.tagName === "IMG" ? (n.getAttribute("alt") || "") : contenu(n)) + " ";
    }
    return t;
  };
  const nom = (el) => parIds(el, "aria-labelledby") || texte(el.getAttribute("aria-label")) || texte(contenu(el)) || texte(el.getAttribute("title"));
  const visibles = (sel) => [...document.querySelectorAll(sel)].filter((el) => !masque(el));

  // Images (critères 1.x)
  const images = visibles('img, svg, input[type="image"], area, canvas, object[type^="image"], embed[type^="image"], [role="img"]')
    .filter((el) => !(el.tagName.toLowerCase() === "svg" && el.parentElement && el.parentElement.closest("svg")))
    .map((el) => {
      const tag = el.tagName.toLowerCase();
      const role = el.getAttribute("role") || "";
      const alt = el.hasAttribute("alt") ? el.getAttribute("alt") : null;
      const titreSvg = tag === "svg" ? texte((el.querySelector("title") || {}).textContent) : "";
      const nomAria = parIds(el, "aria-labelledby") || texte(el.getAttribute("aria-label")) || titreSvg;
      const decorative = alt === "" || ["presentation", "none"].includes(role) || (tag === "svg" && !role && !nomAria);
      const fig = el.closest("figure");
      const r = el.getBoundingClientRect();
      return {
        selecteur: selecteur(el), type: role === "img" && tag !== "img" ? `${tag} (role=img)` : tag,
        src: texte(el.currentSrc || el.getAttribute("src") || el.getAttribute("data") || el.getAttribute("href") || "", 300),
        alt, nom_aria: nomAria, title: texte(el.getAttribute("title")),
        decorative, legende: fig ? texte((fig.querySelector("figcaption") || {}).textContent) : "",
        largeur: Math.round(r.width), hauteur: Math.round(r.height),
      };
    });

  // Cadres (2.x) et médias (4.x)
  const cadres = visibles("iframe, frame").map((el) => ({
    selecteur: selecteur(el), title: texte(el.getAttribute("title")), src: texte(el.getAttribute("src") || "", 200),
  }));
  const RE_LECTEUR = /youtube|youtu\.be|vimeo|dailymotion|peertube|soundcloud|spotify|deezer/i;
  const medias = [
    ...visibles("video, audio").map((el) => ({
      selecteur: selecteur(el), type: el.tagName.toLowerCase(), src: texte(el.currentSrc || el.getAttribute("src") || "", 200),
      sous_titres: !!el.querySelector('track[kind="captions"], track[kind="subtitles"]'),
      autoplay: el.autoplay, controles: el.controls,
    })),
    ...cadres.filter((c) => RE_LECTEUR.test(c.src)).map((c) => ({ ...c, type: "lecteur intégré", sous_titres: null, autoplay: null, controles: null })),
  ];

  // Tableaux (5.x)
  const tableaux = visibles('table, [role="table"], [role="grid"], [role="treegrid"]').map((el) => {
    const role = el.getAttribute("role") || "";
    return {
      selecteur: selecteur(el), role, presentation: ["presentation", "none"].includes(role),
      legende: texte((el.querySelector("caption") || {}).textContent) || texte(el.getAttribute("aria-label")) || parIds(el, "aria-labelledby"),
      entetes: el.querySelectorAll('th, [role="columnheader"], [role="rowheader"]').length,
      lignes: el.querySelectorAll('tr, [role="row"]').length,
    };
  });

  // Liens (6.x) et documents à télécharger (13.3, 13.4)
  const liens = visibles('a[href], area[href], [role="link"]').map((el) => {
    const bloc = el.closest("p, li, td, th, dd, figcaption, h1, h2, h3, h4, h5, h6") || el.parentElement;
    const href = el.getAttribute("href") || "";
    return {
      selecteur: selecteur(el), intitule: nom(el), href: texte(href, 200),
      contexte: bloc && bloc !== el ? texte(bloc.textContent, 200) : "",
      nouvelle_fenetre: el.getAttribute("target") === "_blank",
      document: EXT_DOCS.test(href),
    };
  });

  // Champs de formulaire (11.x)
  const CHAMPS = 'input:not([type="hidden"]):not([type="submit"]):not([type="button"]):not([type="reset"]):not([type="image"]), '
    + 'select, textarea, [contenteditable="true"], [role="textbox"], [role="combobox"], [role="listbox"], [role="checkbox"], '
    + '[role="radio"], [role="switch"], [role="slider"], [role="spinbutton"], [role="searchbox"]';
  const champs = visibles(CHAMPS).map((el) => {
    let etiquette = parIds(el, "aria-labelledby"), source = etiquette ? "aria-labelledby" : null;
    if (!etiquette && el.labels && el.labels.length) { etiquette = texte([...el.labels].map((l) => l.textContent).join(" ")); source = "label"; }
    if (!etiquette && el.getAttribute("aria-label")) { etiquette = texte(el.getAttribute("aria-label")); source = "aria-label"; }
    if (!etiquette && el.getAttribute("title")) { etiquette = texte(el.getAttribute("title")); source = "title"; }
    if (!etiquette && el.getAttribute("placeholder")) { etiquette = texte(el.getAttribute("placeholder")); source = "placeholder"; }
    return {
      selecteur: selecteur(el), type: (el.getAttribute("type") || el.getAttribute("role") || el.tagName).toLowerCase(),
      etiquette, source_etiquette: source,
      obligatoire: el.required || el.getAttribute("aria-required") === "true",
      autocomplete: el.getAttribute("autocomplete") || "",
      indication: parIds(el, "aria-describedby"),
    };
  });
  const boutons = visibles('button, input[type="submit"], input[type="button"], input[type="reset"], [role="button"]').length;

  // Changements de langue (8.7, 8.8)
  const langues = visibles("body [lang]").map((el) => ({ selecteur: selecteur(el), lang: el.getAttribute("lang"), texte: texte(el.textContent, 120) }));

  const html = document.documentElement.outerHTML;
  const presence = {
    images: images.length, images_porteuses: images.filter((i) => !i.decorative).length,
    images_decoratives: images.filter((i) => i.decorative).length, figures: visibles("figure").length,
    cadres: cadres.length, medias: medias.length,
    tableaux: tableaux.length, tableaux_de_donnees: tableaux.filter((t) => !t.presentation).length,
    liens: liens.length, champs: champs.length, boutons,
    documents: liens.filter((l) => l.document).length, nouvelles_fenetres: liens.filter((l) => l.nouvelle_fenetre).length,
    changements_langue: langues.length, citations: visibles("blockquote, q").length,
    captcha: /captcha|recaptcha|hcaptcha|turnstile/i.test(html),
  };
  return {
    titre: document.title || "", langue: document.documentElement.getAttribute("lang") || "",
    presence,
    images: images.slice(0, MAX.images), cadres: cadres.slice(0, MAX.cadres), medias: medias.slice(0, MAX.medias),
    tableaux: tableaux.slice(0, MAX.tableaux), liens: liens.slice(0, MAX.liens), champs: champs.slice(0, MAX.champs),
    langues: langues.slice(0, MAX.langues),
    documents: liens.filter((l) => l.document).slice(0, 40),
  };
}
