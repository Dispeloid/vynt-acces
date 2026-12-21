"""VYNT Acces : aide aux vérifications à la main.

L'outil ne juge pas les critères qu'axe ne sait pas tester. Il prépare le travail :
  - il repère les critères probablement sans objet (pas de vidéo, pas de tableau, pas de formulaire...) ;
  - il rassemble la matière à examiner (images et alternatives, liens et contexte, champs et étiquettes) ;
  - il prend les captures utiles : parcours au clavier avec et sans focus, zoom 200 %, 320 px de large,
    espacements du texte augmentés, page sans CSS.
Rien ici ne conclut à la conformité : un critère « probablement sans objet » reste à confirmer.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANUEL_JS = ROOT / "scripts" / "manuel.js"
AIDE = json.loads((ROOT / "rules" / "aide-manuelle.json").read_text(encoding="utf-8"))
AIDE.pop("_note", None)

MAX_ARRETS = 40
# Bookmarklet d'espacement du texte de WCAG 1.4.12, repris par le critère RGAA 10.12
CSS_ESPACEMENTS = ("* { line-height: 1.5 !important; letter-spacing: 0.12em !important; word-spacing: 0.16em !important; } "
                   "p { margin-bottom: 2em !important; }")
HAUTEUR_MAX_CAPTURE = 8000

POURQUOI_SANS_OBJET = {
    "images": "aucune image visible sur la page",
    "images_porteuses": "aucune image porteuse d'information (toutes sont marquées décoratives)",
    "captcha": "aucun CAPTCHA repéré dans le code",
    "figures": "aucune figure avec légende",
    "cadres": "aucun cadre (iframe)",
    "medias": "aucune vidéo, aucun son, aucun lecteur intégré",
    "tableaux": "aucun tableau",
    "liens": "aucun lien",
    "champs": "aucun champ de formulaire",
    "boutons": "aucun bouton",
    "changements_langue": "aucun attribut lang dans le contenu",
    "documents": "aucun lien vers un document à télécharger",
}

JS_ARRET = """() => {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) return null;
  const sel = (e) => {
    if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) return '#' + CSS.escape(e.id);
    const parts = [];
    for (; e && e.nodeType === 1 && e !== document.documentElement; e = e.parentElement) {
      if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) { parts.unshift('#' + CSS.escape(e.id)); break; }
      let i = 1; for (let s = e.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === e.tagName) i++;
      parts.unshift(e.tagName.toLowerCase() + ':nth-of-type(' + i + ')');
    }
    return parts.join(' > ');
  };
  const r = el.getBoundingClientRect();
  const etiq = el.labels && el.labels.length ? [...el.labels].map((l) => l.textContent).join(' ') : '';
  const nom = (el.getAttribute('aria-label') || etiq || el.innerText || el.value || el.getAttribute('title') || el.getAttribute('placeholder') || '')
    .replace(/\\s+/g, ' ').trim().slice(0, 80);
  return { selecteur: sel(el), balise: el.tagName.toLowerCase(), nom, dans_cadre: el.tagName === 'IFRAME',
           x: Math.round(r.left), y: Math.round(r.top), largeur: Math.round(r.width), hauteur: Math.round(r.height),
           y_page: Math.round(r.top + window.scrollY), vw: window.innerWidth, vh: window.innerHeight };
}"""

def collecter(page):
    """Matière à examiner, lue dans la page (voir scripts/manuel.js)."""
    return page.evaluate(MANUEL_JS.read_text(encoding="utf-8"))

# Comparaison de deux captures de l'écran, dans une page vierge (pas de CSP) : zone des pixels qui changent,
# et découpe des deux images sur cette zone élargie à l'élément.
JS_DIFF = """async ([avec, sans, el, marge]) => {
  const charger = (b64) => new Promise((ok, ko) => { const i = new Image(); i.onload = () => ok(i); i.onerror = ko; i.src = 'data:image/png;base64,' + b64; });
  const [ia, is] = await Promise.all([charger(avec), charger(sans)]);
  const W = ia.width, H = ia.height;
  const pixels = (img) => { const c = document.createElement('canvas'); c.width = W; c.height = H;
    const x = c.getContext('2d'); x.drawImage(img, 0, 0); return x.getImageData(0, 0, W, H).data; };
  const da = pixels(ia), ds = pixels(is);
  let x0 = W, y0 = H, x1 = -1, y1 = -1;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const k = (y * W + x) * 4;
    if (da[k] !== ds[k] || da[k + 1] !== ds[k + 1] || da[k + 2] !== ds[k + 2]) {
      if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
    }
  }
  const change = x1 >= 0;
  // Zone affichée : l'élément, plus la zone qui change si elle reste raisonnable (moins d'un quart de l'écran)
  let zx0 = el.x, zy0 = el.y, zx1 = el.x + el.largeur, zy1 = el.y + el.hauteur;
  if (change && (x1 - x0) * (y1 - y0) < W * H / 4) {
    zx0 = Math.min(zx0, x0); zy0 = Math.min(zy0, y0); zx1 = Math.max(zx1, x1 + 1); zy1 = Math.max(zy1, y1 + 1);
  }
  zx0 = Math.max(0, Math.floor(zx0 - marge)); zy0 = Math.max(0, Math.floor(zy0 - marge));
  zx1 = Math.min(W, Math.ceil(zx1 + marge)); zy1 = Math.min(H, Math.ceil(zy1 + marge));
  const decouper = (img) => { const c = document.createElement('canvas'); c.width = Math.max(1, zx1 - zx0); c.height = Math.max(1, zy1 - zy0);
    c.getContext('2d').drawImage(img, zx0, zy0, c.width, c.height, 0, 0, c.width, c.height);
    return c.toDataURL('image/png').split(',')[1]; };
  const visibleDansEcran = zx1 > zx0 + 2 && zy1 > zy0 + 2;
  return { change, zone_change: change ? [x0, y0, x1 - x0 + 1, y1 - y0 + 1] : null,
           avec: visibleDansEcran ? decouper(ia) : null, sans: visibleDansEcran ? decouper(is) : null };
}"""

def parcours_clavier(page, dossier, progres=None):
    """Appuie sur Tab, arrêt par arrêt. À chaque arrêt : capture de l'écran avec le focus, puis sans (élément
    quitté). Si rien ne change à l'écran, la prise de focus n'est probablement pas visible (critère 10.7).
    L'écran entier est comparé, pour ne pas manquer un focus dessiné autour d'une carte ou d'un parent."""
    import base64
    page.evaluate("() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0); }")
    page.mouse.move(0, 0)
    atelier = page.context.browser.new_page()  # page vierge, hors du site, pour comparer les images
    arrets, piege, premier = [], None, None
    for i in range(1, MAX_ARRETS + 1):
        if progres and (i == 1 or i % 5 == 0):
            progres("clavier", f"Arrêt {i} sur {MAX_ARRETS} au plus.")
        page.keyboard.press("Tab")
        page.wait_for_timeout(120)
        a = page.evaluate(JS_ARRET)
        if a is None:
            break
        if premier is None:
            premier = a["selecteur"]
        elif a["selecteur"] == premier:
            break  # retour au début : le parcours a fait le tour
        if len(arrets) >= 2 and arrets[-1]["selecteur"] == arrets[-2]["selecteur"] == a["selecteur"]:
            piege = a["selecteur"]
            break
        arret = {k: a[k] for k in ("selecteur", "balise", "nom", "y_page", "largeur", "hauteur")}
        arret["ordre"] = i
        arret["focus_visible_probable"] = None
        if not a["dans_cadre"]:
            avec = page.screenshot(animations="disabled", caret="hide")
            poignee = page.evaluate_handle("document.activeElement")
            page.evaluate("e => e.blur()", poignee)
            page.wait_for_timeout(80)
            sans = page.screenshot(animations="disabled", caret="hide")
            page.evaluate("e => e.focus({ preventScroll: true })", poignee)
            d = atelier.evaluate(JS_DIFF, [base64.b64encode(avec).decode(), base64.b64encode(sans).decode(),
                                           {k: a[k] for k in ("x", "y", "largeur", "hauteur")}, 12])
            arret["focus_visible_probable"] = d["change"]
            if d["avec"]:
                nom = f"focus-{i:02d}"
                (dossier / f"{nom}.png").write_bytes(base64.b64decode(d["avec"]))
                (dossier / f"{nom}-sans.png").write_bytes(base64.b64decode(d["sans"]))
                arret["capture_focus"] = f"captures/{nom}.png"
                arret["capture_sans_focus"] = f"captures/{nom}-sans.png"
        arrets.append(arret)
    atelier.close()
    retours = [b["ordre"] for a, b in zip(arrets, arrets[1:]) if b["y_page"] < a["y_page"] - 100]
    return {
        "arrets": arrets,
        "limite_atteinte": len(arrets) >= MAX_ARRETS,
        "piege_probable": piege,
        "sans_changement_visible": [a["ordre"] for a in arrets if a["focus_visible_probable"] is False],
        "retours_en_arriere": retours,
    }

def _capture_pleine(page, chemin):
    h = page.evaluate("() => document.documentElement.scrollHeight")
    if h > HAUTEUR_MAX_CAPTURE:
        page.screenshot(path=str(chemin), clip={"x": 0, "y": 0, "width": page.viewport_size["width"], "height": HAUTEUR_MAX_CAPTURE},
                        full_page=True, animations="disabled", caret="hide")
    else:
        page.screenshot(path=str(chemin), full_page=True, animations="disabled", caret="hide")

def _defilement_horizontal(page):
    return page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth + 1")

def capturer(page, out_dir, progres=None):
    """Captures pour les vérifications à la main. Modifie la page (taille, styles) : à lancer en dernier.
    progres(cle, detail=None) : voir audit_pages.ETAPES."""
    progres = progres or (lambda cle, detail=None: None)
    dossier = out_dir / "captures"
    dossier.mkdir(parents=True, exist_ok=True)
    taille = dict(page.viewport_size)
    progres("clavier")
    clavier = parcours_clavier(page, dossier, progres)

    progres("affichages", "Zoom 200 %.")
    # Zoom 200 % : même rendu qu'une fenêtre deux fois plus étroite (10.4)
    page.set_viewport_size({"width": taille["width"] // 2, "height": taille["height"]})
    page.wait_for_timeout(300)
    _capture_pleine(page, dossier / "zoom-200.png")
    zoom_defile = _defilement_horizontal(page)

    progres("affichages", "320 pixels de large.")
    # 320 px de large : reflow sans défilement horizontal (10.11, et 13.9 en portrait)
    page.set_viewport_size({"width": 320, "height": 640})
    page.wait_for_timeout(300)
    _capture_pleine(page, dossier / "largeur-320.png")
    defile_320 = _defilement_horizontal(page)
    page.set_viewport_size(taille)
    page.wait_for_timeout(300)

    progres("affichages", "Espacements du texte augmentés.")
    # Espacements du texte augmentés (10.12)
    page.evaluate("css => { const s = document.createElement('style'); s.id = 'vynt-espacements'; s.textContent = css; "
                  "document.head.appendChild(s); }", CSS_ESPACEMENTS)
    page.wait_for_timeout(200)
    _capture_pleine(page, dossier / "espacements.png")
    page.evaluate("() => document.getElementById('vynt-espacements').remove()")

    progres("affichages", "Page sans feuille de style.")
    # Page sans CSS (10.1, 10.2, 10.3) : en dernier, la page n'est pas restaurée
    page.evaluate("() => { for (const s of document.styleSheets) { try { s.disabled = true; } catch (e) {} } "
                  "for (const e of document.querySelectorAll('[style]')) e.removeAttribute('style'); "
                  "if (document.adoptedStyleSheets) document.adoptedStyleSheets = []; }")
    page.wait_for_timeout(200)
    _capture_pleine(page, dossier / "sans-css.png")

    return {
        "clavier": clavier,
        "captures": {
            "zoom_200": "captures/zoom-200.png", "largeur_320": "captures/largeur-320.png",
            "espacements": "captures/espacements.png", "sans_css": "captures/sans-css.png",
            "page": "capture.png",
        },
        "defilement_horizontal_zoom_200": zoom_defile,
        "defilement_horizontal_320": defile_320,
    }

def indices(numero, manuel):
    """Signaux concrets qui orientent la vérification. Ce ne sont pas des non-conformités."""
    cl = manuel.get("clavier") or {}
    out = []
    if numero == "10.7" and cl.get("sans_changement_visible"):
        n = len(cl["sans_changement_visible"])
        out.append(f"{n} arrêt(s) du parcours au clavier sans aucun changement à l'écran au focus "
                   f"(arrêts {', '.join(map(str, cl['sans_changement_visible'][:10]))}).")
    if numero == "12.8" and cl.get("retours_en_arriere"):
        out.append(f"Le focus remonte dans la page à {len(cl['retours_en_arriere'])} reprise(s) "
                   f"(arrêts {', '.join(map(str, cl['retours_en_arriere'][:10]))}) : ordre à contrôler.")
    if numero == "12.9" and cl.get("piege_probable"):
        out.append(f"Le focus reste bloqué sur {cl['piege_probable']} après plusieurs appuis sur Tab.")
    if numero == "10.11" and manuel.get("defilement_horizontal_320"):
        out.append("La page défile horizontalement à 320 px de large.")
    if numero == "10.4" and manuel.get("defilement_horizontal_zoom_200"):
        out.append("La page défile horizontalement au zoom 200 %.")
    if numero == "11.2":
        seuls = [c for c in manuel.get("champs", []) if c.get("source_etiquette") in ("placeholder", "title")]
        if seuls:
            out.append(f"{len(seuls)} champ(s) n'ont qu'un placeholder ou un title comme étiquette.")
    if numero == "11.13":
        sans = [c for c in manuel.get("champs", []) if c["type"] in ("email", "tel") and not c.get("autocomplete")]
        if sans:
            out.append(f"{len(sans)} champ(s) e-mail ou téléphone sans attribut autocomplete.")
    if numero == "1.3":
        douteux = [i for i in manuel.get("images", []) if i.get("alt") and
                   (i["alt"].lower().startswith(("image", "photo", "img", "logo de")) or i["alt"].lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "gif", "svg", "webp"))]
        if douteux:
            out.append(f"{len(douteux)} alternative(s) qui commencent par « image », « photo » ou ressemblent à un nom de fichier.")
    if numero == "6.1":
        vagues = {"en savoir plus", "lire la suite", "cliquez ici", "ici", "plus", "voir plus", "suite", "lien", "en savoir +"}
        n = sum(1 for l in manuel.get("liens", []) if l["intitule"].strip().lower().rstrip(" .…>»") in vagues)
        if n:
            out.append(f"{n} lien(s) à l'intitulé vague (« en savoir plus », « cliquez ici »...) : vérifier le contexte.")
    if numero == "4.3":
        sans = [m for m in manuel.get("medias", []) if m["type"] == "video" and m.get("sous_titres") is False]
        if sans:
            out.append(f"{len(sans)} vidéo(s) sans piste de sous-titres.")
    return out

def enrichir_couverture(couverture, manuel):
    """Ajoute à chaque critère la consigne, la matière, les indices et, si la page le montre,
    le statut « probablement sans objet ». Ne touche jamais à un critère où axe a trouvé une erreur."""
    pr = (manuel or {}).get("presence") or {}
    for c in couverture:
        aide = AIDE.get(c["numero"])
        if not aide:
            continue
        bloc = {"consigne": aide["consigne"], "matiere": aide.get("matiere", [])}
        if aide.get("portee"):
            bloc["portee"] = aide["portee"]
        if manuel:
            ind = indices(c["numero"], manuel)
            if ind:
                bloc["indices"] = ind
            cle = aide.get("sans_objet_si")
            if cle and cle in pr and not pr[cle] and c["resultat"] == "manuel":
                c["resultat"] = "sans_objet_probable"
                bloc["raison_sans_objet"] = POURQUOI_SANS_OBJET.get(cle, cle)
            elif ind and c["resultat"] in ("manuel", "aucune_erreur"):
                c["resultat"] = "indice"
        c["aide"] = bloc
    return couverture
