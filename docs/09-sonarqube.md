# 9. Déployer SonarQube

SonarQube Community Build `26.9.0.129388` (chart `2026.5.1004`). Adresse : `https://sonarqube.TON-DOMAINE`.
Analyse la qualité du code des dépôts Flowly-PBS, lancée par GitHub Actions.

## Ce qui est installé

| Élément | Détail |
|---|---|
| SonarQube | 1 Pod, volume de 10 Gio (index de recherche, reconstruit seul) |
| PostgreSQL `17.10` | 1 Pod, volume de 5 Gio : **les vraies données** (`kubernetes/sonarqube/postgres.yaml`) |
| RAM | ~2,5 Gio mesurés (plafond 4 Gio). Il reste ~5 Gio sur le VPS. |
| Accès | HTTPS uniquement, connexion obligatoire |
| Valeurs | `helm/sonarqube-values.yaml` |
| Plugins communautaires | Dart/Flutter (`sonar-flutter` 0.6.1), Swift (`sonar-apple` 0.5.1) : voir plus bas |

Limite de la Community : seule la branche principale est analysée, pas les pull requests.

## Étapes

**1. Générer les secrets** (une seule fois, même mot de passe Vault)

```bash
./scripts/generate-secrets.sh sonarqube
```

**Attendu :** `Secrets « sonarqube » chiffrés dans …/sonarqube-secrets.vault.yml`.

**2. Sauvegarder Plane et n8n** (règle : sauvegarde avant tout changement)

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e @$HOME/.config/projectos/backup.vault.yml \
  infrastructure/ansible/playbooks/backup-plane.yml \
  infrastructure/ansible/playbooks/backup-n8n.yml
```

**3. Déployer** (5 à 15 min la première fois : image de ~1 Go)

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e sonarqube_deploy_approved=true \
  -e @$HOME/.config/projectos/platform.yml \
  -e @$HOME/.config/projectos/sonarqube-secrets.vault.yml \
  infrastructure/ansible/playbooks/deploy-sonarqube.yml
```

**Attendu :** `SonarQube répond en HTTPS`, `admin/admin est refusé`, `failed=0`.
Relancer une 2ᵉ fois : `changed=0`.

**4. Se connecter**

1. Lire le mot de passe admin :
   ```bash
   ansible-vault view ~/.config/projectos/sonarqube-secrets.vault.yml
   ```
   Ligne `sonarqube_admin_password`.
2. Ouvrir `https://sonarqube.TON-DOMAINE/`, se connecter avec `admin`.
3. Ne pas changer ce mot de passe dans l'interface : le Vault ne serait plus à jour.

## Brancher un dépôt GitHub

Exemple pour `Flowly-PBS/Backend`.
Libellés SonarQube pas encore vérifiés dans l'interface 26.9 : envoie une capture s'ils diffèrent.

1. Dans SonarQube : **Create Project** → **Local project**.
   - Project display name : `Backend` ; Project key : `flowly-backend`.
   - Main branch name : `main` → **Next** → **Use the global setting** → **Create project**.
2. **Locally** → **Generate** un token (expiration 90 jours). Le copier.
3. Dans GitHub, dépôt `Backend` → **Settings** → **Secrets and variables** → **Actions** :
   - **New repository secret** `SONAR_TOKEN` = le token ;
   - **New repository secret** `SONAR_HOST_URL` = `https://sonarqube.TON-DOMAINE`.
4. À la racine du dépôt, créer `sonar-project.properties` :
   ```properties
   sonar.projectKey=flowly-backend
   ```
5. Créer `.github/workflows/sonarqube.yml` :
   ```yaml
   name: SonarQube
   on:
     push:
       branches: [main]
   jobs:
     analyse:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v4
           with:
             fetch-depth: 0
         # v8.4.1
         - uses: SonarSource/sonarqube-scan-action@e805d875275f728fac1885b413934be6d7c63f65
           env:
             SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }}
             SONAR_HOST_URL: ${{ secrets.SONAR_HOST_URL }}
   ```

**Attendu :** après un push sur `main`, le job « SonarQube » est vert et le projet affiche ses résultats.

## Plugins communautaires (Dart, Swift)

La Community n'analyse ni le Dart ni le Swift. Deux plugins tiers les ajoutent :

| Plugin | Version | Ce qu'il apporte |
|---|---|---|
| [`sonar-flutter`](https://github.com/insideapp-oss/sonar-flutter) | 0.6.1 | Dart : lignes, duplication, issues de `flutter analyze`, couverture `coverage/lcov.info` |
| [`sonar-apple`](https://github.com/insideapp-oss/sonar-apple) | 0.5.1 | Swift : lignes, complexité, issues SwiftLint ; couverture si un `.xcresult` est fourni |

Comment ils sont installés : un init container (`install-community-plugins`) les télécharge à chaque démarrage du Pod et vérifie leur SHA-256. Une empreinte différente → le Pod ne démarre pas. Versions et empreintes : `helm/charts.lock.yaml` ; `./scripts/validate-helm.sh` vérifie qu'elles sont identiques dans les valeurs.

Testés le 2026-12-07 sur 26.9 en Docker local : les deux se chargent, Dart et Swift sont analysés.

Risques :

- un plugin tiers tourne dans SonarQube avec tous ses droits : changer de version seulement après lecture du changelog et test local ;
- `sonar-apple` est compilé pour SonarQube 9.9 : il peut casser à une mise à jour de SonarQube. Tester avant toute montée de version ;
- le Pod a besoin de GitHub pour démarrer (téléchargement des plugins).

**1. Sauvegarder SonarQube**

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e @$HOME/.config/projectos/backup.vault.yml \
  infrastructure/ansible/playbooks/backup-sonarqube.yml
```

**2. Déployer** : même commande que l'étape 3 plus haut. Le Pod SonarQube redémarre (2 à 3 min d'arrêt, les analyses lancées pendant ce temps échouent).

**Attendu :** `failed=0`, `SonarQube répond en HTTPS`.

**3. Vérifier, sur le VPS**

```bash
sudo k3s kubectl -n sonarqube logs sonarqube-0 -c install-community-plugins
sudo k3s kubectl -n sonarqube logs sonarqube-0 -c sonarqube | grep -E 'Deploy (Flutter|Swift)'
```

**Attendu :**

```
sonar-flutter-plugin-0.6.1.jar: OK
sonar-apple-plugin-0.5.1.jar: OK
… Deploy Flutter / 0.6.1 / null
… Deploy Swift/Objective-C Code Quality and Security / 0.5.1 / null
```

Dans l'interface : **Administration** → **Marketplace** → **Installed** liste les deux plugins.

**Côté dépôts** (pull requests #15 et #16 de `Flowly-PBS/Mobile`) :

- Android : `flutter test --coverage` avant le scan, Flutter présent sur le runner (le plugin lance `flutter analyze`), et dans `sonar-project.properties` :
  ```properties
  sonar.flutter.coverage.reportPath=coverage/lcov.info
  sonar.dart.analyzer.options.override=false
  ```
- iOS : SwiftLint installé sur le runner avant le scan (le plugin le lance). Couverture : lancer les tests avec `-resultBundlePath build/result.xcresult`.

**En cas de problème**

| Symptôme | Cause probable |
|---|---|
| Pod en `Init:Error` | `sudo k3s kubectl -n sonarqube logs sonarqube-0 -c install-community-plugins` : `FAILED` = empreinte différente ; erreur `curl` = GitHub injoignable |
| Pod en `CrashLoopBackOff` après une mise à jour | Plugin incompatible : `logs sonarqube-0 -c sonarqube \| grep -i plugin`, puis retour arrière |

**Retour arrière**

1. Supprimer les blocs `extraInitContainers`, `extraVolumes` et `extraVolumeMounts` de `helm/sonarqube-values.yaml`.
2. Relancer l'étape 3. Les analyses Dart et Swift déjà faites restent en base ; les nouvelles n'analysent plus ces langages.

## Sauvegarder et tester la restauration

`backup.yml` sauvegarde maintenant Plane, n8n **et** SonarQube. Seule la base est sauvegardée : l'index se reconstruit.

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e @$HOME/.config/projectos/backup.vault.yml \
  infrastructure/ansible/playbooks/backup-sonarqube.yml
```

Test de restauration (namespace jetable, supprimé à la fin). Remplacer `DOSSIER` par le dossier créé :

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e restore_test_approved=true \
  -e backup_dir=$HOME/projectos-backups/DOSSIER \
  -e @$HOME/.config/projectos/backup.vault.yml \
  infrastructure/ansible/playbooks/restore-test-sonarqube.yml
```

**Attendu :** `Restauration identique au manifeste`.

## Choix de sécurité

| Choix | Pourquoi |
|---|---|
| `initSysctl` désactivé | Conteneur privilégié. Inutile : l'hôte a déjà `vm.max_map_count = 1048576`. |
| `initFs` gardé | Root, seulement la capacité `CHOWN`, pour donner le volume à SonarQube. |
| Mot de passe admin changé par un Job du chart | `admin/admin` est connu de tous. Le playbook vérifie qu'il est refusé. |
| PostgreSQL sans Service public | Joignable seulement dans le cluster. |

## En cas de problème

| Symptôme | Commande |
|---|---|
| Installation bloquée | `sudo k3s kubectl -n kube-system logs job/helm-install-sonarqube` |
| Pod en erreur | `sudo k3s kubectl -n sonarqube get pods` puis `sudo k3s kubectl -n sonarqube logs sonarqube-0` |
| Base | `sudo k3s kubectl -n sonarqube logs sonarqube-postgres-0` |
| `OOMKilled` | Monter `resources.limits.memory` dans `helm/sonarqube-values.yaml`, relancer l'étape 3. |
| Certificat bloqué | `sudo k3s kubectl -n sonarqube describe certificate sonarqube-tls` |

## Mettre à jour

1. Sauvegarder.
2. Changer la version du chart dans `deploy-sonarqube.yml`, `helm/charts.lock.yaml` et `scripts/validate-helm.sh` (avec l'empreinte).
3. `./scripts/validate-helm.sh`, puis relancer l'étape 3.

## Retour arrière

```bash
sudo k3s kubectl -n kube-system delete helmchart sonarqube
sudo k3s kubectl -n sonarqube delete statefulset sonarqube-postgres
```

Les volumes restent. **Ne jamais** supprimer le namespace `sonarqube` sans sauvegarde testée.
