# Fichiers de VYNT UI

Copies du dépôt [Dispeloid/vynt-ui](https://github.com/Dispeloid/vynt-ui), version 0.9.0,
commit `6326e2fdbfa13f7158a83e6f31643ccf24006b34` (22/12/2026, tag `v0.9.0`). Licence MIT.

| Fichier ici | Source dans VYNT UI |
| --- | --- |
| `tokens.css` | `tokens/dist/tokens.css` (thème sombre par défaut, clair avec `data-theme="light"` sur `<html>`, tokens de mouvement) |
| `components.css` | `components/dist/components.css` (généré par `scripts/build-components.mjs` : bouton, carte, fenêtre, avis, champ, footer, header, mise en page, lien, message, nav, note, tag, bascule) |
| `sprite-16.svg`, `sprite-20.svg`, `sprite-24.svg` | `icons/dist/` |
| `logo-symbole.svg` | `logos/logo_symbole_couleur_sombre.svg` de la version 0.4.1 : VYNT UI ne fournit plus de logo personnel depuis la 0.8.0 |
| `icones/*.svg` | `icons/20/` (utilisées en masque CSS dans les messages, les détails et les boutons) |

L'interface de VYNT Acces ne contient aucune couleur ni taille en dur : tout passe par ces variables
et ces composants. Pour mettre à jour : dans VYNT UI, `git checkout vX.Y.Z && npm run build`, recopier les fichiers, noter la
version ici et dans le pied de page (`web/templates/base.html`), relancer `python tests/run-web-tests.py`.

`tokens.css` n'a rien à voir avec `examples/tokens.css`, qui est une donnée de test figée de l'audit du design system.

## Polices (`../polices/`)

IBM Plex Sans (variable), IBM Plex Mono 400 et Fraunces 600, sous licence SIL Open Font License 1.1,
téléchargées depuis Google Fonts (licences : `OFL-*.txt`, depuis le dépôt google/fonts). Servies par l'outil lui-même : aucune requête vers un service externe.
