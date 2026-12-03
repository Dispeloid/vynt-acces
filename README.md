# VYNT Acces

Outil d'audit d'accessibilité. Deux usages, un format de rapport commun.

## Ce qu'il fait

1. **Audit de page** : scan axe-core, traduit en constats RGAA, priorisés et accompagnés d'une recommandation et d'un exemple de correction, en français.
2. **Audit du design system** : vérifie le contraste de chaque état de composant (texte, interface, focus) et propose des tokens existants pour corriger, ou un token à créer lorsqu'aucune sémantique ne suffit.
3. **Rapport** : Markdown et HTML, avec synthèse, plan d'action P1 à P3, points à vérifier à la main et limites.

## Ce qu'il ne fait pas encore

- Il ne couvre qu'une partie du RGAA : 68 règles axe touchent 30 des 106 critères, dont 10 testés directement et 20 en partie. Les 76 autres demandent un contrôle humain. Le rapport liste les 106 critères avec, pour chacun, la méthode (automatique, en partie, manuelle) et le résultat sur la page. Il n'écrit jamais « conforme ».
- Il ne certifie aucune conformité (RGAA, WCAG, EN 301 549).
- Les correspondances règle axe → critère RGAA ont été vérifiées le 02/12/2026 sur le RGAA 4.1.2 officiel (fichier `criteres.json` publié par la DINUM). Une correspondance « partielle » (bonne pratique d'axe, ou règle qui ne couvre qu'une partie du critère) donne une confiance « moyenne » : le constat est à confirmer à la main.
- Les applications mobiles ne sont pas couvertes. Elles entrent dans le champ de l'obligation légale française, mais les critères du RGAA 4.1 sont pensés pour le web : un audit d'application s'appuie plutôt sur la norme EN 301 549 et sur le RAAM (référentiel luxembourgeois des applications mobiles).

## Installation

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

`vendor/axe.min.js` (axe-core 4.10.3) est fourni. Ne pas le remplacer sans relancer les tests.

## Application web

Une page pour lancer une analyse et lire le rapport, aux couleurs de VYNT UI.

```bash
pip install -r requirements.txt
python -m playwright install chromium
python web/serveur.py
```

Ouvrir ensuite http://127.0.0.1:8000 dans le navigateur. Pour arrêter le serveur : Ctrl+C dans le terminal.

Après chaque `pip install -r requirements.txt` qui met Playwright à jour, relancer `python -m playwright install chromium` : chaque version de Playwright a besoin de sa propre copie de Chromium.

- Le serveur n'écoute que sur cette machine (127.0.0.1) : personne d'autre sur le réseau ne peut lancer d'analyse.
- Seules les adresses `http://` et `https://` sont acceptées. Un `file://` permettrait de lire les fichiers du serveur.
- Une analyse à la fois, cinq au plus en attente. Le suivi « analyse en cours » est lu par les lecteurs d'écran.
- Chaque analyse est rangée dans `donnees/scans/<id>/` : le rapport JSON (source unique de la page et de l'export), la capture et les captures du parcours au clavier.
- Grille d'évaluation : depuis le rapport, « Évaluer les 106 critères ». Pour chaque critère, conforme, non conforme ou non applicable, avec une note. L'outil propose « non conforme » quand axe-core a trouvé une erreur et « non applicable » quand l'élément est absent de la page, jamais « conforme » ; les suggestions ne sont cochées que sur demande et rien n'est enregistré sans clic sur « Enregistrer la grille ». Les réponses sont rangées dans `grille.json`, à côté du rapport.
- Taux de conformité : critères conformes ÷ (conformes + non conformes), la règle du RGAA. Provisoire tant que les 106 critères ne sont pas évalués, et calculé sur une seule page (une déclaration d'accessibilité demande un échantillon de pages). L'export JSON ajoute le bloc `evaluation` (réponses, comptes, taux) dès qu'un critère est évalué.
- Variables utiles : `VYNT_DONNEES` (dossier des analyses), `VYNT_FUSEAU` (défaut `Europe/Paris`), `VYNT_CHROMIUM` (chemin d'un Chromium déjà installé), `VYNT_ADRESSES_PRIVEES` (`autoriser` ou `refuser`, voir plus bas).

L'interface utilise `web/static/vynt-ui/tokens.css`, copie des tokens de VYNT UI (voir `PROVENANCE.md`) : aucune couleur ni taille en dur, vérifié par les tests. L'appli passe sa propre analyse sans constat, focus visible à chaque arrêt et sans défilement horizontal à 320 px.

### Adresses du réseau local

Partagé sur un réseau, l'outil pourrait servir à visiter ce que seule sa machine peut joindre (sa propre interface d'administration, les autres conteneurs, le routeur) et à en montrer le contenu dans le rapport. Avec `VYNT_ADRESSES_PRIVEES=refuser`, il refuse ces adresses (`scripts/reseau.py`) :

- l'adresse demandée est résolue avant l'analyse : `192.168.x.x`, `10.x.x.x`, `localhost`, `100.64.x.x` (CGNAT, certains VPN) ou un nom public qui pointe vers l'une d'elles sont refusés dès le formulaire ;
- pendant l'analyse, les requêtes de la page vers ces adresses (images, cadres, scripts, WebSocket) sont bloquées ;
- si une redirection ou un DNS piégé mène quand même au réseau local, l'analyse s'arrête et rien n'est enregistré ni affiché. La requête redirigée part une fois, sans que son contenu soit montré.

Réglage par défaut : `autoriser` quand le serveur n'écoute que sur cette machine (`python web/serveur.py`, pour tester un site en développement), `refuser` dès qu'il écoute sur le réseau (`--hote 0.0.0.0`) et toujours dans l'image Docker.

## Sur un serveur du réseau local (Docker)

L'image part de l'image officielle de Playwright (Chromium et ses bibliothèques déjà installés) : environ 1 Go à télécharger la première fois. Accès depuis le réseau local seulement : **ne jamais publier le port sur Internet** (redirection de port, tunnel ou proxy inverse), l'outil n'a ni compte ni mot de passe.

Sur le serveur (ajouter `sudo` devant `docker` si l'utilisateur n'est pas dans le groupe `docker`) :

```bash
git clone https://github.com/Dispeloid/vynt-acces.git ~/vynt-acces
cd ~/vynt-acces
docker compose up -d --build
docker compose ps          # attendre « healthy »
```

Ouvrir ensuite `http://<adresse du serveur>:8000` depuis un appareil du réseau local.

- Mettre à jour : `cd ~/vynt-acces && git pull && docker compose up -d --build`. Les analyses sont gardées (volume `vynt-acces_donnees`).
- Port : 8000 par défaut. S'il est déjà pris, créer à côté de `compose.yaml` un fichier `.env` qui contient par exemple `VYNT_PORT=8090`, puis relancer `docker compose up -d`. Ce fichier reste sur le serveur : Git l'ignore.
- Voir les journaux : `docker compose logs -f` (Ctrl+C pour sortir). Arrêter : `docker compose down` (les analyses restent). `docker compose down -v` efface aussi toutes les analyses.
- Sonde de santé, pour un outil de surveillance : `http://<adresse du serveur>:8000/sante` répond `ok`.
- Le conteneur tourne sans droits d'administration (utilisateur `pwuser`, aucune capacité Linux), avec 2 Go de mémoire au plus et 1 Go de mémoire partagée pour Chromium.
- Mettre Playwright à jour : changer `PLAYWRIGHT` dans le `Dockerfile` (une étiquette existante de `mcr.microsoft.com/playwright/python`), puis reconstruire.

## Usage

Audit d'une page (scan en direct) :

```bash
python scripts/audit_pages.py https://exemple.fr --out dossier
python scripts/report.py dossier/rapport-accessibilite.json --out dossier --titre "Audit de exemple.fr"
```

Le scan en direct enregistre aussi `axe-brut.json`, le résultat brut d'axe, pour rejouer l'audit sans navigateur.

### Structure de la page

Pendant le scan en direct, l'outil relève les titres (h1 à h6) et les repères (en-tête, navigation, contenu principal, pied de page, formulaires et régions nommés), à la manière de HeadingsMap. Il les enregistre dans `structure.json`. Chaque constat et chaque texte testé est rattaché au dernier titre qui le précède dans son repère. Le rapport affiche cette arborescence, avec les sauts de niveau de titre signalés (RGAA 9.1).

Pour rejouer un audit avec sa structure : `python scripts/audit_pages.py --axe-json sortie/axe-brut.json --structure sortie/structure.json --out dossier`.

### Vocalisation

Pour chaque élément en échec, le scan en direct lit le rôle et le nom accessible que Chromium expose aux lecteurs d'écran (arbre d'accessibilité, via le protocole CDP). Le rapport les traduit en une annonce lisible, par exemple « lien, sans nom », « zone de texte, sans nom, obligatoire » ou « titre de niveau 4, « Tarifs » », et indique d'où vient le nom (contenu, `aria-label`, `alt`, `<label>`…). C'est une approximation : NVDA, JAWS ou VoiceOver peuvent formuler autrement. Elle est enregistrée dans `structure.json`.

### Contraste du texte : AA et AAA

Chaque texte testé par axe reçoit deux statuts :

- **AA** (critère RGAA 3.2) : 4,5:1, ou 3:1 pour un grand texte (18 pt, ou 14 pt en gras). Un échec devient un constat à corriger.
- **AAA** (WCAG 1.4.6, règle axe `color-contrast-enhanced`) : 7:1, ou 4,5:1 pour un grand texte. Le RGAA s'arrête au niveau AA : un échec AAA est affiché dans le rapport, mais ce n'est pas une non-conformité.

Le rapport liste les textes qui n'atteignent pas les deux niveaux, avec le ratio mesuré, la taille, la graisse et le seuil appliqué. Un texte dont le fond ne peut pas être mesuré (image, dégradé) est « à vérifier ».

### Aide aux vérifications à la main

Pour les critères qu'axe ne sait pas juger, l'outil prépare le travail sans rien conclure :

- **Critères probablement sans objet** : pas de vidéo ni de son, et la thématique Multimédia est marquée « probablement sans objet ». Pareil pour les tableaux, les formulaires, les cadres, les CAPTCHA, les documents à télécharger. C'est à confirmer : l'outil ne voit que ce qui est dans la page au moment du scan.
- **Matière à examiner** : images avec leur alternative, liens avec leur phrase, champs avec leur étiquette et d'où elle vient, tableaux, cadres, médias, changements de langue, documents (`scripts/manuel.js`).
- **Parcours au clavier** : l'outil appuie sur Tab (40 arrêts au plus). À chaque arrêt, il compare l'écran avec et sans le focus. Si rien ne change, le focus ne se voit probablement pas (10.7). Il relève aussi les retours en arrière dans la page (12.8) et un focus bloqué (12.9).
- **Captures** : zoom 200 % (10.4), 320 px de large avec détection du défilement horizontal (10.11), espacements du texte augmentés (10.12), page sans CSS (10.1 à 10.3).
- **Consigne par critère** (`rules/aide-manuelle.json`) : ce qu'il faut regarder, en une phrase, pour les 96 critères qui ne sont pas testés directement.

Le tout est enregistré dans `manuel.json` et `captures/`, et affiché dans le rapport (colonne « Comment vérifier » et section « Matière pour les vérifications à la main »). Un indice (par exemple « 1 arrêt sans changement à l'écran au focus ») n'est pas une non-conformité : c'est un endroit où regarder en premier.

Pour rejouer : `python scripts/audit_pages.py --axe-json sortie/axe-brut.json --structure sortie/structure.json --manuel sortie/manuel.json --out dossier`.

Audit à partir d'un résultat axe existant :

```bash
python scripts/audit_pages.py --axe-json resultat.json --out dossier
```

Audit du design system :

```bash
python scripts/ds_audit.py --tokens tokens.css --composants examples/ds-composants.json --out dossier-ds
python scripts/report.py dossier-ds/rapport-accessibilite.json --out dossier-ds --titre "Audit du design system"
```

La spécification `examples/ds-composants.json` déclare, pour chaque composant, les paires texte et fond de chaque état. Une paire absente de la spécification n'est pas testée.

Un état purement décoratif peut être sorti du contrôle, à condition d'écrire pourquoi :

```json
{"etat": "filet de séparation", "texte": "border-subtle", "fond": "bg-primary", "type": "interface",
 "decoratif": true, "justification": "Le filet ne délimite aucun composant : la carte est identifiée par son titre et son fond."}
```

L'état n'est alors pas compté comme constat, mais il reste affiché dans le rapport (section « Éléments exclus du contrôle ») avec son ratio mesuré et sa justification. Sans justification, l'audit refuse la spécification. Attention : une bordure qui est le seul repère visuel d'un composant (par exemple un champ dont le fond se confond avec la page) n'est pas décorative au sens du RGAA 3.3 et du WCAG 1.4.11.

## Tests

```bash
python tests/run-tests.py
python tests/run-web-tests.py
```

`tests/axe-fixture-structure.json` et `tests/structure-fixture.json` viennent de la même façon du scan de `tests/pages/structure.html`, et `tests/axe-fixture-manuel.json` et `tests/manuel-fixture.json` du scan de `tests/pages/manuel.html` (les captures ne sont pas versionnées).

`tests/axe-fixture-contraste.json` est un vrai résultat axe 4.10.3, obtenu en scannant `tests/pages/contraste.html` (`python scripts/audit_pages.py file:///chemin/vers/tests/pages/contraste.html --out sortie`, puis copie de `sortie/axe-brut.json`). Les tests n'ont pas besoin de navigateur.

`tests/pages/csp.html` interdit les scripts ajoutés à la page (Content Security Policy), comme beaucoup de sites. Son scan en direct doit réussir et trouver l'image sans alternative : le navigateur de l'audit lève la CSP (`bypass_csp`), sans quoi axe-core ne peut pas s'exécuter.

## Organisation

- `scripts/` : audit de page, audit du design system, rapport
- `web/` : application web (FastAPI, gabarits, tokens VYNT UI)
- `rules/rgaa-axe.json` : correspondance axe vers RGAA, en français
- `rules/aide-manuelle.json` : consigne, matière et condition « sans objet » pour chaque critère vérifié à la main
- `rules/rgaa-criteres.json` : les 106 critères du RGAA 4.1.2 (numéro, thématique, intitulé officiel, lien), repris du dépôt DISIC sous Licence Ouverte 2.0
- `schemas/rapport.schema.json` : format commun
- `examples/` : tokens VYNT UI et spécification de test
- `tests/` : fixtures et tests de non-régression

## Licence

MIT, voir `LICENSE`.
