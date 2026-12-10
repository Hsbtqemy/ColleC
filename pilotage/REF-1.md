---
chantier: REF-1
statut: livré
---

# REF-1 — adopter Pilote, réduire CLAUDE.md, tag avant-refondation

**Arrêté sur** — Pilote installé et `CLAUDE.md` ramené à un guide (`8eba485`), puis la
consigne sur l'avertissement `audit:`, commit `1df4fce`,
10 décembre. Tag `avant-refondation` posé et poussé le même jour.

## Reste

### Tag
- [x] Le tag annoté et signé `avant-refondation` pointe sur `c3c54e1` (fusion de la
  PR #4 dans `main`) et existe sur `origin`

### Vérifications
- [x] `npm run verifier` sort en 0 sur le dossier `pilotage/`
- [x] `CLAUDE.md` ne porte plus d'historique de version ni de détail
  d'implémentation ; l'ancienne version se lit avec `git show c3c54e1:CLAUDE.md`
- [x] Les décisions d'architecture vivent dans `docs/developpeurs/decisions.md`,
  exclue du site, et `mkdocs build --strict` passe

## Contexte

Premier chantier de la refondation (`docs/developpeurs/refondation.md` § 8 et § 9).

Le tag a été posé à la main par Hugo : sur ce poste, git appelait par défaut le gpg
livré avec Git for Windows, dont le trousseau ne contient pas la clé de signature
(elle est dans celui de Gpg4win). Corrigé dans ce dépôt par
`git config gpg.program "C:/Program Files/GnuPG/bin/gpg.exe"`.

Port du journal : 4125 (4123 et 4124 servent d'autres dépôts). Fenêtre `--days 240` :
l'historique commence le 2026-04-23.
