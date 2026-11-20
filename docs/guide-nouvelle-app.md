# Ajouter une application au cluster

La recette suivie pour Plane et n8n. À réutiliser pour toute nouvelle appli (ex. SonarQube).
Modèle le plus simple à copier : n8n (`deploy-n8n.yml`, `helm/n8n-values.yaml`).

## Le principe

```
Poste (Ansible)
  └─ kubectl apply HelmChart ──► K3s installe le chart (job helm-install-X)
                                   └─ Pods + volumes + Service + Ingress
Internet ──HTTPS──► Traefik ──► Service ──► Pod
                    (certificat Let's Encrypt via cert-manager)
```

Rien n'est installé à la main : tout part d'un fichier du dépôt.

## Le vocabulaire utile

| Mot | En une phrase |
|---|---|
| Pod | Un conteneur qui tourne. |
| Deployment / StatefulSet | Garde le Pod en vie, le recrée s'il tombe. StatefulSet : pour les bases. |
| Service | Adresse interne stable vers les Pods. |
| Ingress | Règle « tel domaine → tel Service », lue par Traefik. |
| PVC | Volume disque qui survit au Pod. Ici : `local-path`, sur le disque du VPS. |
| Secret | Mot de passe ou clé, lu par le Pod. |
| Namespace | Dossier qui range les objets d'une appli. |
| Chart Helm | Paquet de tous ces objets, réglable par un fichier de **values**. |
| `HelmChart` | Objet propre à K3s : « installe ce chart avec ces values ». |

## Avant de commencer : 5 questions

1. **Ressources** : combien de RAM ? Comparer à ce qui reste :
   ```bash
   sudo k3s kubectl top nodes
   ```
2. **Données** : faut-il une base, un volume ? Que faut-il sauvegarder ?
3. **Accès** : public sur Internet ou interne seulement ? Qui se connecte ?
4. **Secrets** : quels mots de passe ou clés ?
5. **Privilèges** : le chart demande-t-il `privileged`, `hostPath`, `hostNetwork` ou root ? Si oui, le désactiver ou trouver une autre voie.

## Étapes

**1. Choisir et épingler le chart**

Prendre le chart officiel de l'éditeur. Noter la version exacte, jamais `latest`.

```bash
helm repo add NOM URL-DU-REPO
helm pull NOM/CHART --version VERSION
sha256sum CHART-VERSION.tgz
```

Reporter version et empreinte dans `helm/charts.lock.yaml`.
Chart OCI (`oci://…`) : K3s ne sait pas le lire. Mettre l'archive dans `helm/charts/`, comme n8n.

**2. Lire le chart**

```bash
helm show values CHART-VERSION.tgz > /tmp/values-defaut.yaml
helm template test CHART-VERSION.tgz | grep -nE 'privileged|hostPath|hostNetwork|runAsUser: 0'
```

Repérer : image et version, ressources, volumes, Ingress, Secret existant possible (`existingSecret`).

**3. Écrire `helm/X-values.yaml`**

Ne mettre que ce qui change par rapport aux valeurs par défaut :

- image avec une version fixe ;
- `resources` : `requests` (réservé) et `limits` (plafond) ;
- volume en `local-path` ;
- Ingress `traefik` avec ces annotations :
  ```yaml
  cert-manager.io/cluster-issuer: letsencrypt-prod
  traefik.ingress.kubernetes.io/router.middlewares: X-redirect-https@kubernetescrd
  ```
- domaine factice `x.example.invalid` : le playbook met le vrai ;
- **aucun secret** : pointer vers un Secret existant.

**4. Préparer les secrets**

1. Ajouter un cas `X` dans `scripts/generate-secrets.sh` (noms des champs et longueur).
2. Le playbook crée le Secret Kubernetes à partir du fichier Vault.
3. Le chart le lit par `existingSecret`.

**5. Valider en local**

Ajouter le chart dans `scripts/validate-helm.sh` (empreinte, `helm lint`, `helm template`), puis :

```bash
./scripts/validate-helm.sh
./scripts/validate.sh
```

**Attendu :** aucune erreur.

**6. Écrire `infrastructure/ansible/playbooks/deploy-X.yml`**

Copier `deploy-n8n.yml` et garder le même ordre :

| Tâche | Pourquoi |
|---|---|
| `assert` (`X_deploy_approved`, domaine, secrets) | Rien ne part sans accord ni secret. |
| Vérifier l'empreinte du chart | Le chart est bien celui qu'on a relu. |
| Namespace + middleware `redirect-https` | HTTP redirige vers HTTPS. |
| `kubectl diff` puis `apply` du Secret, sous `no_log` | Idempotent, rien d'affiché. |
| `HelmChart` | Lance l'installation. |
| Attendre `job/helm-install-X`, puis le `rollout` | L'appli est prête. |
| Attendre le certificat, tester l'URL | HTTPS fonctionne. |

**7. Déployer** (lancé par toi)

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml --ask-vault-pass \
  -e X_deploy_approved=true \
  -e @$HOME/.config/projectos/platform.yml \
  -e @$HOME/.config/projectos/X-secrets.vault.yml \
  infrastructure/ansible/playbooks/deploy-X.yml
```

**Attendu :** `failed=0`. Relancer une 2ᵉ fois : `changed=0`.

**8. Créer le compte admin tout de suite**

La première personne qui ouvre la page en prend souvent le contrôle (ou le compte par défaut est connu, ex. `admin/admin`).

**9. Sauvegarder**

1. Écrire `backup-X.yml` (copier `backup-n8n.yml`) : base ou volume, chiffré, rapatrié sur le poste.
2. Écrire `restore-test-X.yml` et le lancer une fois.
3. Ajouter X à `backup.yml`.

Une sauvegarde jamais restaurée ne compte pas.

**10. Documenter**

- `docs/NN-X.md` (copier `docs/05-n8n.md`) ;
- liens dans `README.md` ;
- `docs/00-etat.md` (journal) et `docs/decisions.md` (pourquoi ce choix).

## Contrôle sécurité

- [ ] Pas de `privileged`, `hostPath`, `hostNetwork`.
- [ ] Aucun NodePort ni `hostPort` (ils contournent UFW).
- [ ] Exposé seulement via Traefik, en HTTPS, avec un compte.
- [ ] Aucun secret ni IP dans Git : `git diff | grep` sur l'IP.
- [ ] Versions épinglées : chart et image.

## En cas de problème

| Symptôme | Commande |
|---|---|
| Installation bloquée | `sudo k3s kubectl -n kube-system logs job/helm-install-X` |
| Pod en erreur | `sudo k3s kubectl -n X get pods` puis `sudo k3s kubectl -n X describe pod NOM` |
| Journaux de l'appli | `sudo k3s kubectl -n X logs NOM` |
| Pod tué (`OOMKilled`) | Monter `limits.memory` dans les values. |
| Certificat bloqué | `sudo k3s kubectl -n X describe certificate X-tls` |

## Retour arrière

```bash
sudo k3s kubectl -n kube-system delete helmchart X
```

Les volumes restent. **Ne jamais** supprimer le namespace sans sauvegarde testée.
