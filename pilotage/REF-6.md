---
chantier: REF-6
statut: à venir
---

# REF-6 — identité par points d'injection, compatible proxy

**Point de départ** — refondation § 7. Les trois points d'injection de `api/deps.py`
(`get_utilisateur_courant`, `get_owner_key`, `est_lecture_seule`) existent ; la table
`Utilisateur` est livrée (phase 1, juin 2026).

## Reste

### Points d'injection
- [ ] En local, l'identité vient de `config_local.yaml` et rien ne change pour
  l'utilisateur
- [ ] Les en-têtes d'identité d'un proxy ne sont lus que si la configuration déclare
  ce proxy ; sinon ils sont ignorés (test)
- [ ] Aucun secret en base ; `Utilisateur` n'est qu'un miroir d'affichage

### Abandon du login maison
- [ ] `deploiement-future.md` ne décrit plus le cookie HMAC ni la page de sélection
  d'un nom, et renvoie vers la refondation

## Contexte

Modèle BéDéditeur : l'application n'authentifie personne, elle fait confiance à
Authelia derrière Caddy. Les droits par collection ou par projet de BéDéditeur
(`docs/modele-et-droits.md`) restent une référence, pas un engagement. La recette de
déploiement (Docker, Caddy, Authelia, sauvegardes) se reprendra de `BD_ditor/deploy/`
dans un chantier à part, quand l'hébergement sera d'actualité.
