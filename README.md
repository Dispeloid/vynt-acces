# VYNT Acces

Audit d'accessibilité web aligné sur le **RGAA 4.1.2** : analyse automatique avec axe-core, préparation de l'évaluation manuelle, grille de conformité et rapports en français.

## Fonctionnalités

- **Constats RGAA** : les résultats d'axe-core 4.10.3 sont traduits en constats rattachés à un critère, avec priorité (P1 à P3), effort, impact, correctif et exemple de code.
- **Couverture des 106 critères** : pour chaque critère, la méthode (automatique, partielle ou manuelle) et le résultat sur la page. L'outil ne déclare jamais un critère conforme.
- **Contraste** : double statut AA (RGAA 3.2) et AAA (WCAG 1.4.6) pour chaque texte testé.
- **Structure** : arborescence des titres et des repères ARIA, avec les constats rattachés et les sauts de niveau signalés (RGAA 9.1).
- **Vocalisation** : rôle et nom accessible exposés par Chromium pour chaque élément en échec.
- **Aide à l'évaluation manuelle** : parcours au clavier (focus visible, ordre, piège), captures à 200 %, à 320 px, avec espacements augmentés et sans CSS, critères probablement sans objet et consigne de vérification par critère.
- **Grille d'évaluation** : conforme, non conforme ou non applicable pour chaque critère, avec des suggestions à valider et le taux de conformité RGAA.
- **Audit de site** : un échantillon de 2 à 20 pages d'un même site, analysées l'une après l'autre. L'échantillon peut être proposé à partir des liens de l'accueil : pages exigées par le RGAA repérées (contact, mentions légales, accessibilité, plan du site, aide, authentification) et pages tirées au hasard (au moins 10 %), à ajuster avant de lancer. Erreurs regroupées sur l'ensemble des pages (une erreur partout vient souvent du gabarit commun), résultat de chaque critère sur le site, taux de conformité du site et taux moyen selon les règles du RGAA, export JSON.
- **Audit de design system** : contraste de chaque état de composant, avec des corrections qui réutilisent les tokens existants.
- **Rapports** : Markdown, HTML et JSON, validés par un schéma commun (`schemas/rapport.schema.json`).

## Démarrage

### Application web

```bash
pip install -r requirements.txt
python -m playwright install chromium
python web/serveur.py
```

L'application est servie sur http://127.0.0.1:8000.

### Docker

```bash
docker compose up -d --build
```

L'image repose sur `mcr.microsoft.com/playwright/python` et publie le port 8000 (`VYNT_PORT` pour en changer). Les analyses sont conservées dans un volume.

> L'application n'a pas d'authentification. Réservez-la à un réseau de confiance et ne l'exposez pas sur Internet.

### Ligne de commande

```bash
# Audit d'une page
python scripts/audit_pages.py https://exemple.fr --out sortie
python scripts/report.py sortie/rapport-accessibilite.json --out sortie --titre "Audit de exemple.fr"

# Audit d'un design system
python scripts/ds_audit.py --tokens tokens.css --composants examples/ds-composants.json --out sortie-ds
```

Un audit peut être rejoué sans navigateur à partir de ses fichiers bruts : `--axe-json axe-brut.json --structure structure.json --manuel manuel.json`.

## Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `VYNT_DONNEES` | `donnees/` (`/donnees` dans l'image) | Dossier des analyses |
| `VYNT_ADRESSES_PRIVEES` | `autoriser` sur 127.0.0.1, `refuser` sinon | Refus des adresses non publiques |
| `VYNT_FUSEAU` | `Europe/Paris` | Fuseau horaire de l'interface |
| `VYNT_CHROMIUM` | | Chemin d'un Chromium déjà installé |
| `VYNT_PORT` | `8000` | Port publié par `compose.yaml` |

## Sécurité

- Seules les URL `http` et `https` sont acceptées.
- Avec `VYNT_ADRESSES_PRIVEES=refuser`, l'outil ne peut pas servir à explorer le réseau qui l'héberge (SSRF) : l'adresse est résolue avant l'analyse, les requêtes de la page vers une adresse non publique sont bloquées, et l'analyse s'arrête si l'IP réellement jointe n'est pas publique. Limite connue : une redirection HTTP vers une adresse interne est émise une fois, sans que sa réponse soit enregistrée ni affichée.
- Dans le conteneur : utilisateur non privilégié, aucune capacité Linux, `no-new-privileges`, mémoire plafonnée.

## Méthode et limites

- 68 règles axe-core couvrent 30 des 106 critères du RGAA : 10 directement, 20 en partie. Les correspondances sont vérifiées sur le référentiel officiel ; une correspondance partielle donne un constat à confirmer.
- Le taux de conformité suit la règle du RGAA : conformes ÷ (conformes + non conformes). Il porte sur une page, alors qu'une déclaration d'accessibilité exige un échantillon.
- Le niveau AAA est informatif : le RGAA s'arrête au niveau AA.
- La vocalisation est une approximation : NVDA, JAWS ou VoiceOver peuvent formuler autrement.
- Les indices de l'aide manuelle signalent où regarder en premier ; ce ne sont pas des non-conformités.
- L'outil ne certifie aucune conformité. Les applications mobiles ne sont pas couvertes (voir EN 301 549 et RAAM).

## Structure

| Dossier | Contenu |
|---|---|
| `scripts/` | Moteur d'audit, audit de design system, rapports |
| `web/` | Application FastAPI, gabarits, VYNT UI v0.9.0 (thèmes sombre et clair) |
| `rules/` | Correspondances axe-core vers RGAA, consignes manuelles, critères du RGAA 4.1.2 |
| `schemas/` | Schéma JSON du rapport |
| `examples/` | Tokens et spécification de design system d'exemple |
| `tests/` | Pages de test, fixtures et tests de non-régression |
| `vendor/` | axe-core 4.10.3 |

## Tests

```bash
python tests/run-tests.py
python tests/run-web-tests.py
```

Les tests tournent sans navigateur. Les fixtures `tests/axe-fixture-*.json` sont des résultats réels d'axe-core 4.10.3, obtenus en scannant les pages de `tests/pages/`.

## Licence

MIT, voir `LICENSE`. axe-core est distribué sous licence MPL 2.0 par Deque Systems. Les critères du RGAA proviennent de la DINUM, sous Licence Ouverte 2.0.
