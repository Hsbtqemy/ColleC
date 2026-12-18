---
passe: En-tête en écran étroit
chantier: IHM-1
duree: 10 min
---

# QA — en-tête en écran étroit (IHM-1, lot 1)

Ce que la passe couvre : le menu « burger » de l'en-tête sous 1 280 px, dans ton
navigateur (le test e2e tourne dans Chromium). Ce qu'elle ne couvre pas : le contenu des
pages qui déborde encore en écran étroit (tableaux, liseuse, visionneuse), qui relève de
`UI-06`, la suite du lot.

Préparation : la base de démo (`uv run archives-tool demo init`), ou une copie de la
base d'exploration, le serveur lancé sur elle. Jamais `data/archives.db`. Réduire la
fenêtre, ou passer en mode appareil (outils de développement).

### Largeur pleine

- [ ] À 1 280 px de large ou plus, l'en-tête est inchangé : logo, recherche, nom de la
  base, les six liens, « Importer », « Mode consultation » sur la fiche ; pas de bouton
  « Menu »
- [ ] Juste sous 1 280 px, l'en-tête bascule : logo, recherche et « ☰ Menu » sur une
  ligne

### Écran étroit (400 px puis 320 px)

- [ ] Sur une fiche d'item, l'en-tête tient dans la fenêtre : aucun défilement
  horizontal dû à lui, la recherche reste lisible
- [ ] « Menu » déplie, en colonne : la base et l'utilisateur, Nakala, ShareDocs,
  Journal, Contrôler, Étiquettes, Personnes, Importer, Mode consultation ; chaque lien
  mène à sa page
- [ ] « Importer » ouvre son sous-menu sous lui, sans recouvrir la page ; Échap ferme le
  sous-menu seul, un second Échap ferme le menu
- [ ] Un clic dans la page referme le menu
- [ ] Au clavier : Tab jusqu'à « Menu », Entrée l'ouvre, Tab parcourt les liens, Échap
  le referme et le focus revient sur « Menu »
- [ ] Dans la liseuse, « Mode consultation actif » apparaît dans le menu
