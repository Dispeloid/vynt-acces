# Fichiers de VYNT UI

Copies du dépôt [Dispeloid/vynt-ui](https://github.com/Dispeloid/vynt-ui), version 0.4.1,
commit `b954b108f5eb4b1eb1aded14d6bf77c6b908102d` (10/12/2026). Licence MIT.

| Fichier ici | Source dans VYNT UI |
| --- | --- |
| `tokens.css` | `tokens/dist/tokens.css` |
| `components.css` | `components/dist/components.css` (généré par `scripts/build-components.mjs` : bouton, champ, mise en page, lien, message, tag) |
| `sprite-16.svg`, `sprite-20.svg`, `sprite-24.svg` | `icons/dist/` |
| `logo-symbole.svg` | `logos/logo_symbole_couleur_sombre.svg` |
| `icones/*.svg` | `icons/20/` (utilisées en masque CSS dans les messages, les détails et les boutons) |

L'interface de VYNT Acces ne contient aucune couleur ni taille en dur : tout passe par ces variables
et ces composants. Pour mettre à jour : recopier les fichiers depuis une version de VYNT UI, noter le
commit ici, relancer `python tests/run-web-tests.py`.

`tokens.css` n'a rien à voir avec `examples/tokens.css`, qui est une donnée de test figée de l'audit du design system.

## Polices (`../polices/`)

IBM Plex Sans (variable), IBM Plex Mono 400 et Fraunces 600, sous licence SIL Open Font License 1.1,
téléchargées depuis Google Fonts (licences : `OFL-*.txt`, depuis le dépôt google/fonts). Servies par l'outil lui-même : aucune requête vers un service externe.
