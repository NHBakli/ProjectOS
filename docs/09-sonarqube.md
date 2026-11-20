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
