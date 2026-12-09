# État du projet

Mis à jour le 2026-12-09.

## Le serveur

| | |
|---|---|
| Type | VM KVM (avant : conteneur LXC) |
| Système | Ubuntu 24.04.5, noyau 6.8 |
| Ressources | 9 vCPU, ~11 Gio RAM, ~123 Go libres |
| Pare-feu | UFW actif (géré par AegisOps) + Fail2ban |
| Ports ouverts sur Internet | 22, 80, 443 uniquement |

## Ce qui marche

- ✅ K3s `v1.37.1+k3s1` installé, nœud `Ready`
- ✅ Redémarre seul après un reboot de la VM
- ✅ Le rôle Ansible est idempotent : une 2ᵉ exécution ne change rien
- ✅ DNS interne, trafic entre Pods, volumes persistants, accès Internet des Pods
- ✅ API 6443, kubelet 10250 et NodePorts fermés depuis Internet
- ✅ Traefik + cert-manager : certificat Let's Encrypt obtenu
- ✅ Plane v1.4.2 en ligne en HTTPS, compte admin créé
- ✅ Bases de Plane (PostgreSQL, Redis, RabbitMQ, MinIO) fermées depuis Internet
- ✅ Sauvegarde Plane chiffrée vers le poste, restauration testée
- ✅ n8n v2.44.5 en ligne en HTTPS, compte propriétaire créé
- ✅ Sauvegarde n8n chiffrée vers le poste, restauration testée (clé vérifiée)
- ✅ SonarQube en ligne, plugins Dart et Swift chargés → [09-sonarqube.md](09-sonarqube.md)
- ✅ Page de statut par le VPN déployée (2026-12-09) → [10-page-statut.md](10-page-statut.md)

## Ce qui reste

1. Générer le PLD depuis Plane et GitHub : ✅ générateur prêt → [08-pld.md](08-pld.md). Reste le premier vrai PLD (clé Plane). Historique ClickUp : ✅ importé.
2. Copier les sauvegardes hors du poste, puis les automatiser → [sauvegardes.md](sauvegardes.md)
3. Passer à un vrai domaine avant d'inviter l'équipe → [03-https.md](03-https.md)

## Reprendre ici (prochaine session)

1. Supprimer la clé Plane « Import ClickUp » et son fichier CSV, régénérer le token ClickUp, `git push`.
2. Plan du PLD revu le 2026-11-06 (cartes Plane + GitHub, période au choix) → [plan-pld.md](plan-pld.md). Prochaine remise : 2026-12-02. Membres : 8 prénoms dans `pld.yml`.
3. **Générateur de PLD terminé** : lancer le premier vrai PLD (`./scripts/generer-pld.sh 2`, clé Plane) et le relire → [08-pld.md](08-pld.md), section 2.

## À faire de ton côté (en attente)

1. **Après l'import ClickUp** : supprimer la clé Plane « Import ClickUp » et `~/Downloads/secret-key-1793653601856.csv`, régénérer le token ClickUp.
2. Noter les dates d'expiration du token GitHub et de la clé Plane (90 jours si le réglage proposé a été suivi).
3. Pour le PLD : date de la remise précédente (sinon la période commence le 2026-10-02) ; responsable, e-mail, promotion (`pld.yml`) ; qui est la responsable de la DA citée dans le brouillon du Sprint 1 (absente de `pld.membres`) ; `Backend#35` « Error-free test » est encore ouverte.
4. Remplir dans les projets GitHub : **Estimate**, **Start date**, **Target date**, assignés (le rapport de cohérence liste les cartes concernées).
5. Installer le modèle d'issue « Carte PLD » dans `Frontend`, `Backend`, `Mobile`, `DevOps` → [08-pld.md](08-pld.md), section 4.
6. `git push` des derniers commits.

## Journal

| Date | Événement |
|---|---|
| 2026-10-26 | Test des prérequis sur l'ancien conteneur LXC : bloqué (`ip_forward`, `/proc/sys` en lecture seule). |
| 2026-10-30 | Le VPS passe en VM KVM. Test des prérequis : seuls `ip_forward` et le module `overlay` manquent. |
| 2026-10-31 | K3s installé. Tests réseau et stockage réussis. |
| 2026-10-31 | Reboot de la VM : tout revient seul. |
| 2026-10-31 | Traefik activé, ports 80/443 ouverts. |
| 2026-10-31 | Fuite trouvée : les NodePorts contournaient UFW. Corrigée (limités à `127.0.0.1`). |
| 2026-10-31 | cert-manager installé, test HTTPS réussi avec sslip.io. |
| 2026-10-31 | Plane déployé : 11 composants prêts, certificat valide jusqu'au 2027-01-28 (renouvelé automatiquement). Compte admin créé. Le serveur utilise ~3,2 Gio de RAM. |
| 2026-10-31 | n8n déployé, certificat valide, compte propriétaire créé. Sauvegarde n8n et test de restauration préparés. |
| 2026-10-31 | Fichier Vault n8n recréé depuis le Secret du cluster (mot de passe différent à la création). Test de restauration n8n réussi. |
| 2026-10-31 | Sens choisi : Plane → GitHub, routage par label vers les dépôts de Flowly-PBS. Workflow écrit d'après le code de Plane v1.4.2, testé dans n8n 2.44.5 local (7 cas, 0 échec). Pas encore installé. |
| 2026-10-31 | Workflow installé. Test réel : issue `Frontend#47` créée avec le lien Plane, mais **pas ajoutée** au projet GitHub « Frontend Team » (cause à lire dans l'exécution n8n). |
| 2026-10-31 | Traduction FR → EN par DeepL API Free ajoutée au workflow (original FR replié). Testée en local (8 cas, 0 échec). Pas encore installée. |
| 2026-11-01 | Workflow avec traduction installé. Test réel réussi : `Frontend#48` et `Backend#34` en anglais, original FR, lien Plane, dans leurs projets. Fausse erreur « already exists in this project » (auto-add GitHub) corrigée dans le workflow. |
| 2026-11-01 | Import ClickUp → Plane choisi (API, sprints = cycles). Script d'extraction en lecture seule écrit, testé face à un faux ClickUp (3 tests). Pas encore lancé sur le vrai ClickUp. |
| 2026-11-02 | Extraction ClickUp réelle : 4 sprints (tâches parentes), 38 tâches. Table ClickUp → issues GitHub validée. Importeur écrit, 8 tests face à un faux Plane. Pas encore lancé sur Plane. |
| 2026-11-02 | Sauvegardes Plane et n8n faites. Import dans un projet jetable : OK. Ajout des tickets parents (phases, sprints) et des dates du sprint, à la demande de l'utilisateur. |
| 2026-11-03 | Relance sur le projet jetable : tickets parents et dates validés par l'utilisateur. Import réel pas encore lancé. |
| 2026-11-06 | Projet jetable `test` supprimé. Import ClickUp réel dans Flowly : 42 tickets, 33 liens, 4 cycles (essai à blanc : 79 actions). |
| 2026-11-06 | Plan du PLD revu : cartes Plane + GitHub croisées, fiches stories par modèle d'issue GitHub, période choisie au lancement. |
| 2026-11-06 | RAM mesurée : 3,6 Go utilisés, 8,3 Go disponibles (le 92 % du panneau compte le cache). Plan de console web : [plan-console.md](plan-console.md). |
| 2026-11-06 | Générateur de PLD, étapes 3 à 7 : lecture GitHub, croisement, contrôles, rapport, Excel et Word sur les modèles officiels. 56 tests OK. Essai complet : vrai GitHub + Plane simulé (depuis l'import ClickUp) → PLD de 27 pages relu en PDF. Vrai Plane pas encore lu. |
| 2026-11-06 | Générateur de PLD, étape 2 : lecture seule de Plane (`--extraire`), JSON sans e-mail ni clé, période par sprints résolue depuis les cycles. 44 tests OK face à un faux Plane. Pas encore lancé sur le vrai Plane. |
| 2026-11-06 | Générateur de PLD, étape 1 : `scripts/generer-pld.sh` (période par dates ou sprints), config, modèle d'issue « Carte PLD », lecture des fiches stories. 33 tests OK. Lancé sur la vraie config : OK, rien lu ni écrit. |
| 2026-11-06 | Issues et tickets de test (`Frontend#47`, `Frontend#49`, `Backend#35`) supprimés par l'utilisateur. |
| 2026-11-20 | Guide générique « ajouter une application au cluster » écrit, avant SonarQube. Ressources mesurées : 8,2 Go de RAM disponibles, `vm.max_map_count` déjà suffisant. |
| 2026-12-08 | Plugins SonarQube déployés sur le VPS (sauvegarde avant). Empreintes `OK`, `Deploy Flutter / 0.6.1` et `Deploy Swift/Objective-C … / 0.5.1` dans les logs, Pod prêt, RAM inchangée (~2 Go). CI Mobile (iOS, Android) fusionnée dans `main`. |
| 2026-12-09 | Page de statut écrite (`status/`, rôle `status_page`) : services Plane, n8n, SonarQube, Grafana, Prometheus, node_exporter, K3s, WireGuard, Fail2ban, avec liens. Écoute sur `10.66.66.1:8080`, VPN seulement. Sondes vérifiées en lecture seule depuis le VPS (toutes en 200). 17 tests OK (Python 3.12 et 3.14), rendu bureau et mobile relu. Pas encore déployée. |
| 2026-12-09 | Page de statut déployée par l'utilisateur : sondes HTTP OK, sondes systemd « inconnu ». Cause : `DynamicUser=yes` casse D-Bus. Corrigé : utilisateur système fixe (testé par `systemd-run` sur le VPS), sonde illisible affichée en gris. |
| 2026-12-07 | Plugins SonarQube `sonar-flutter` 0.6.1 et `sonar-apple` 0.5.1 ajoutés à l'IaC (init container, SHA-256 vérifié). Testés en Docker local sur 26.9 : Dart (92 fichiers, couverture 94 %) et Swift (63 fichiers) analysés. Pas encore lancé sur le VPS. |
| 2026-11-20 | SonarQube Community préparé : chart `2026.5.1004`, PostgreSQL `17.10`, secrets, déploiement, sauvegarde, test de restauration. Testé : `helm lint`/`template`, rendu Jinja, appli en Docker local (2,5 Gio de RAM, admin/admin remplacé). Pas encore lancé sur le VPS. |
| 2026-10-31 | 1ʳᵉ sauvegarde Plane rapatriée (chiffrée). Test de restauration réussi : données identiques (2 utilisateurs, 1 projet, 7 tickets). Aucun fichier joint à ce moment-là. |

## Bugs corrigés en route

Utile si tu écris de nouveaux playbooks :

- `(... | from_json).items` désigne la méthode Python, pas la clé JSON. Écrire `['items']`.
- En YAML, `- -` est une liste imbriquée. Pour passer l'argument `-`, écrire `- '-'`.
- Un NodePort ou un `hostPort` **contourne UFW**. Ne pas en créer.
- Le CLI de n8n écrit ses journaux sur la sortie standard : ne jamais compter ses lignes. Lire la base en lecture seule (`node:sqlite`).
- Plusieurs fichiers Vault doivent partager le même mot de passe, sinon un playbook qui les charge ensemble échoue. Le script de génération le vérifie maintenant.
