# Construire l'installateur LASTKEEP

Prérequis (machine de build uniquement, Windows 10/11 x64) : Python 3.11+, Inno Setup 6.

    build_windows.bat

Le script : crée un venv, installe `requirements-build.txt`, génère l'icône, compile le jeu et
le launcher en mode fenêtré, exécute `LASTKEEP.exe --selftest` sur le build gelé (échec = arrêt),
puis compile `installer/LASTKEEP.iss`.
Sortie : `dist\LASTKEEP\LASTKEEP-Setup-<version>.exe`.

Le raccourci Bureau et le bouton de fin d'installation ouvrent `LASTKEEP-Launcher.exe` :
accueil LASTKEEP, notes de version, ouverture des journaux/dossier, bouton Jouer et bouton
Mettre à jour. Celui-ci consulte la dernière release publique de `zxkiuby/LASTKEEP-Updates`. Si une
version plus récente est disponible, le launcher télécharge l'installateur, vérifie son SHA-256,
puis demande un second clic pour le démarrer. L'installation utilise le même installateur Inno
Setup et conserve les sauvegardes. Le raccourci « LASTKEEP (jeu direct) » démarre le jeu sans
passer par le launcher.

Version : `GAME_VERSION` dans `config.py` (aussi à reporter dans `installer/version_info.txt`).
Ne jamais exclure `numpy` du spec : sans lui le jeu démarre mais sans aucun son
(`--selftest` le détecte).

## Publier une mise à jour sur GitHub

Le dépôt source `zxkiuby/LASTKEEP` peut rester privé. Les joueurs ne reçoivent que l'installateur
et son fichier SHA-256 depuis le dépôt public `zxkiuby/LASTKEEP-Updates`, qui ne doit pas contenir
les sources. Le workflow du dépôt privé construit l'installateur et le fournit comme artefact Actions.
Pour chaque mise à jour :

1. Modifier `GAME_VERSION` dans `config.py` et la version de `installer/version_info.txt`.
2. Envoyer les changements sur GitHub.
3. Créer et pousser un tag correspondant, par exemple `git tag v1.0.1` puis `git push origin v1.0.1`.
4. Dans le dépôt privé, onglet Actions : attendre la fin de « Windows release », puis télécharger
   l'artefact `LASTKEEP-Setup-v1.0.1` depuis l'exécution.
5. Dans le dépôt public `LASTKEEP-Updates`, créer une release avec le tag `v1.0.1` et joindre les
   deux fichiers de l'artefact : `LASTKEEP-Setup-1.0.1.exe` et son `.sha256`.
6. Le bouton Mettre à jour détectera cette release publique et vérifiera le SHA-256 avant lancement.

Le workflow n'a besoin que de lire le dépôt privé et d'enregistrer un artefact Actions. Le launcher
utilise l'API publique GitHub Releases du dépôt d'installateurs et ne demande aucun jeton aux joueurs.

## Check-list à dérouler sur une machine propre (VM Windows sans Python)
- [ ] Installation : dossier personnalisé accepté, pas d'admin requis en mode « utilisateur »
- [ ] Raccourci Bureau et Menu Démarrer présents, icône du donjon, lancement direct
- [ ] Aucune fenêtre console, ni au lancement ni pendant la partie (Gestionnaire des tâches :
      pas de cmd.exe / python.exe enfant)
- [ ] Menus, niveaux 1 à 10, tours/ennemis affichés avec leurs sprites, sons et musique
- [ ] Partie sauvegardée, jeu fermé/relancé : progression conservée dans %APPDATA%\neon_bastion
- [ ] `LASTKEEP.exe --selftest` puis exit code 0 et « SELFTEST OK » dans le journal
- [ ] Erreur provoquée (renommer `Sprites` puis lancer) : repli procédural, avertissement visible dans le journal
- [ ] Désinstallation : dossier d'installation supprimé, raccourcis supprimés, sauvegardes intactes

## Audio (à vérifier à l'oreille — non testé en jeu par l'auteur du kit)
- [ ] Musique breakcore au menu, en partie et sur les boss (transition en fondu)
- [ ] Nouveaux bruitages : succès, pause/reprise, soin, téléportation, bouclier, élite, tic 3-2-1
- [ ] Fichiers déposés dans %APPDATA%\neon_bastion\Music\... : lus en ordre aléatoire, enchaînement automatique
- [ ] Un fichier audio corrompu est ignoré et signalé dans lastkeep.log (le jeu continue)

## Armurerie (non testée en jeu par l'auteur du kit)
- [ ] Une défaite rapporte des couronnes (toast « +N crowns » et ligne sur l'écran de fin)
- [ ] Armory : acheter x1 et x10, animation de révélation, doublons remboursés
- [ ] Barres de pitié qui avancent ; garantie respectée
- [ ] Équiper un skin dans Collection puis lancer une partie : la tour affiche le skin
- [ ] Prismatic (Exotic) animé ; fermer/relancer le jeu : collection et couronnes conservées

## Daily login et succès (non testés en jeu par l'auteur du kit)
- [ ] Menu : carte « Daily reward » (dorée quand une récompense est prête), toast au lancement
- [ ] Claim : récompense créditée, bouton remplacé par le compte à rebours, relance du jeu = pas de 2e claim
- [ ] Avancer la date du PC d'un jour : série +1 ; de deux jours : série remise à 1 ; reculer : refusé
- [ ] Jours 7/14/21/30 : tickets de caisse ; bouton « Use ticket » dans Armory
- [ ] Succès : onglets, secrets masqués (« ??? ») jusqu'au déblocage, toasts XP/couronnes/titre
- [ ] Titles : équiper un titre, visible sous le niveau dans le menu, conservé après redémarrage

## Événements saisonniers (non testés en jeu par l'auteur du kit)
Tester sans changer la date du PC : `set LASTKEEP_FAKE_NOW=2026-10-15T12:00` (puis lancer le jeu).
- [ ] Octobre / décembre / juillet-août : bandeau d'événement dans le menu + ambiance (lucioles / neige / soleil)
- [ ] Hors période : bandeau « Next event » grisé, écran d'événement = compte à rebours, jeu d'événement refusé
- [ ] Carte d'événement jouable (20 vagues, boss aux vagues 10 et 20), musique d'événement, ennemis exclusifs visibles
- [ ] Fin de partie : points d'événement + paliers versés (toasts), skins visibles dans Armory > Collection (« Event »)
- [ ] Campagne intacte : étoiles / niveaux / classement / fantômes inchangés après une partie d'événement
- [ ] Reculer la date du PC de plusieurs jours : événements et daily suspendus, message explicite

## Correctifs récents (à vérifier en jeu)
- [ ] Son OK sur une carte son 7.1 (sinon le message rouge du menu indique la cause)
- [ ] Redimensionner la fenêtre : le ratio reste 16:9, pas de bandes noires ; Windows à 125/150 % OK
- [ ] Fantômes ciblés par 8 types de tours ; prestige Beacon/Nexus compté en assistances
- [ ] Vague de boss : séquence d'apparition (simulation gelée), clic/Espace la passe, aucun clic ne traverse

## Multijoueur (voir docs/MULTIPLAYER.txt) — à valider à deux vraies machines
- [ ] Menu : bouton « Multiplayer » ; hub, créer, rejoindre, lobby, historique, profil, invitations, serveur s'affichent sans texte qui déborde
- [ ] Pare-feu Windows : autoriser LASTKEEP au premier hébergement
- [ ] 2 PC sur le même réseau (code LK-) : lancer, construire des deux côtés, les tours apparaissent partout
- [ ] 2 PC sur des réseaux différents (avec serveur relayserver.py et sans port ouvert → relais)
- [ ] Couper le Wi-Fi d'un client 20 s puis le rétablir : « Reconnecting… » puis la partie reprend, mêmes ennemis
- [ ] Hôte qui ferme le jeu : le client revient au menu avec un message, sauvegarde intacte

## Correctifs multijoueur / affichage (à valider en jeu)
- [ ] Hub multijoueur : « Menu » revient au menu même après un échec de connexion (plus de bouton Back mort)
- [ ] Pseudo#1234 partout (lobby, historique, profil) ; « Change name / profile » ouvre le champ pseudo
- [ ] Création de lobby : « Internet play: automatic » → « Internet code » affiché si la box accepte l'UPnP, sinon message clair
- [ ] Settings > Display : Windowed / Fullscreen / Borderless, F11 ; plus de bande de 10 px manquante à droite
- [ ] Ouverture de caisse : la carte se retourne, la tour sort et revient, la carte est « capturée »
