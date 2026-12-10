---
chantier: REF-1
statut: interrompu
---

# REF-1 — adopter Pilote, réduire CLAUDE.md, tag avant-refondation

**Arrêté sur** — Pilote installé et `CLAUDE.md` ramené à un guide (`8eba485`), puis la
consigne sur l'avertissement `audit:`, commit `1df4fce`,
10 décembre. Le tag attend la clé GPG de Hugo.

## Reste

### Tag
- [ ] Le tag annoté et signé `avant-refondation` pointe sur `c3c54e1` (fusion de la
  PR #4 dans `main`) et existe sur `origin`

### Vérifications
- [x] `npm run verifier` sort en 0 sur le dossier `pilotage/`
- [x] `CLAUDE.md` ne porte plus d'historique de version ni de détail
  d'implémentation ; l'ancienne version se lit avec `git show c3c54e1:CLAUDE.md`
- [x] Les décisions d'architecture vivent dans `docs/developpeurs/decisions.md`,
  exclue du site, et `mkdocs build --strict` passe

## Contexte

Premier chantier de la refondation (`docs/developpeurs/refondation.md` § 8 et § 9).

Le tag n'a pas pu être posé dans la session du 10 décembre : la configuration git du
poste (`tag.gpgsign true`) signe les tags avec une clé absente de l'environnement de
Claude Code, et on ne contourne pas la signature. À poser par Hugo :
`git tag -s avant-refondation c3c54e1 -m "…"` puis `git push origin avant-refondation`.
`CLAUDE.md` cite déjà le commit `c3c54e1` en plus du nom du tag, pour rester juste
d'ici là.

Port du journal : 4125 (4123 et 4124 servent d'autres dépôts). Fenêtre `--days 240` :
l'historique commence le 2026-04-23.
