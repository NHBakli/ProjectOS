# 10. Page de statut (VPN seulement)

Une page qui montre si chaque service répond, avec le lien pour l'ouvrir.
Adresse : **<http://statut.10-66-66-1.sslip.io:8080>** (ou <http://10.66.66.1:8080>), joignable **seulement avec le VPN WireGuard** d'AegisOps.

Le nom vient de sslip.io, gratuit comme pour Plane et n8n : `10-66-66-1.sslip.io` renvoie l'adresse VPN `10.66.66.1`. Sans VPN, le nom ne mène nulle part. Pas de HTTPS : Let's Encrypt ne peut pas joindre une adresse privée (le tunnel chiffre déjà tout).
Elle s'adapte au téléphone.

## Ce qui est affiché

| Groupe | Service | Vérification | Lien |
|---|---|---|---|
| Applications | Plane | page d'accueil en HTTPS | ✅ |
| Applications | n8n | `/healthz` = `"status":"ok"` | ✅ |
| Applications | SonarQube | `/api/system/status` = `"status":"UP"` | ✅ |
| Supervision | Grafana | `/api/health` | ✅ (`http://10.66.66.1:3000`) |
| Supervision | Prometheus, node_exporter | réponse locale (`127.0.0.1`) | non (locaux au serveur) |
| Serveur | K3s, WireGuard, Fail2ban | `systemctl is-active` | non |

États : **En ligne** (vert), **À surveiller** (orange : certificat à moins de 14 jours, réponse de plus de 3 s), **Hors service** (rouge), **En attente** (gris : la vérification elle-même a échoué, le service n'est pas forcément en panne).
Vérification toutes les 30 s, la page se recharge seule. Les certificats HTTPS affichent leurs jours restants.

Pour ajouter un service : une entrée dans `status_page_services` (`infrastructure/ansible/roles/status_page/defaults/main.yml`), puis relancer le playbook.

## Comment c'est protégé

Même modèle que Grafana (voir `docs/vpn.md` d'AegisOps) :

| Protection | Détail |
|---|---|
| Écoute | sur `10.66.66.1:8080` seulement (interface `wg0`), jamais sur l'adresse publique |
| UFW | port 8080 autorisé **sur `wg0` uniquement**, commentaire « Project OS status page via VPN » |
| Application | refuse tout client hors de `127.0.0.0/8` et `10.66.66.0/24` (les Pods K3s, autorisés vers l'hôte par UFW, sont refusés) |
| Service systemd | utilisateur système `projectos-statuspage` sans shell ni droit, système en lecture seule, 96 Mo de RAM max, filtre IP propre |
| Page | aucun JavaScript, aucune ressource externe, en-têtes de sécurité (CSP stricte) |

Le trafic est en HTTP simple : il passe déjà chiffré dans le tunnel WireGuard.
Pas de mot de passe : être connecté au VPN suffit.

## Ce qui est installé sur le serveur

| Élément | Chemin |
|---|---|
| Application (Python, bibliothèque standard) | `/opt/projectos-status/projectos_status.py` (source : `status/projectos_status.py`) |
| Liste des services | `/etc/projectos-status/config.json` |
| Service | `projectos-status.service` (démarre après `wg-quick@wg0`) |
| Règle UFW | `10.66.66.1 8080/tcp on wg0`, « Project OS status page via VPN » |

Aucun conteneur, aucune donnée à sauvegarder : tout est recréé par le playbook.

## Prérequis

- VPN AegisOps en place (`wg0` avec l'adresse `10.66.66.1`) et ton appareil connecté.
- `~/.config/projectos/platform.yml` (le domaine).
- `export ANSIBLE_CONFIG=infrastructure/ansible.cfg` dans le terminal, à la racine du dépôt ([guide 1](01-poste-local.md)).

## Étapes

**1. Tester sans rien changer** (depuis la racine du dépôt)

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml \
  -e @$HOME/.config/projectos/platform.yml \
  -e status_page_deploy_approved=true \
  infrastructure/ansible/playbooks/deploy-status-page.yml --check --diff
```

**Attendu :** `failed=0`, `ignored=2`. Les fichiers et la règle UFW sont en `changed`. À blanc, deux `Could not find the requested service projectos-status` suivis de `...ignoring` sont normaux : le service n'existe pas encore.

**2. Installer**

Même commande sans `--check --diff`.

**Attendu :** `failed=0`, la tâche « Vérifier que la page répond sur l'adresse VPN » en `ok`, puis `Page de statut (VPN connecté) : http://statut.10-66-66-1.sslip.io:8080/`.

**3. Vérifier l'idempotence**

Relancer la commande de l'étape 2.

**Attendu :** `changed=0`.

**4. Ouvrir la page**

VPN connecté, ouvrir <http://statut.10-66-66-1.sslip.io:8080> sur le PC ou le téléphone.

**Attendu :** les services en vert.

**5. Vérifier que la page est fermée hors VPN**

VPN coupé, depuis ton PC (remplace `IP_DU_VPS` par l'adresse publique) :

```bash
curl -m 5 http://IP_DU_VPS:8080/
```

**Attendu :** échec (`Connection timed out` ou `Failed to connect`).

**6. Prévenir la vérification d'AegisOps**

`verify` d'AegisOps signale toute règle UFW qu'il ne connaît pas. Dans `~/Desktop/Dev/AegisOps/hardening-vars.yml`, ajouter la ligne :

```yaml
verify_firewall_accepted_external_comments:
  - Project OS K3s
  - Project OS ingress
  - Project OS status page via VPN
```

## En cas de problème

| Symptôme | Cause probable | Solution |
|---|---|---|
| La page ne s'ouvre pas | VPN non connecté | Vérifier que <http://10.66.66.1:3000> (Grafana) s'ouvre. Sinon, voir le VPN. |
| Le nom ne s'ouvre pas, l'adresse <http://10.66.66.1:8080> oui | Ta box ou ton DNS bloque les noms publics qui pointent vers une adresse privée (« protection DNS rebinding ») | Utiliser l'adresse IP, ou un autre DNS (ex. 1.1.1.1) |
| L'assertion du playbook échoue sur `wg0` | VPN AegisOps absent ou adresse différente | Installer le VPN (`playbooks/vpn.yml` d'AegisOps) ou passer `-e status_page_listen_address=…` |
| Le service ne démarre pas | wg0 pas encore monté, erreur de config | `sudo journalctl -u projectos-status -n 50` |
| Plane, n8n ou SonarQube « Hors service » alors qu'ils marchent | sonde bloquée par le filtre IP | `sudo journalctl -u projectos-status` ; vérifier `IPAddressAllow` dans `systemctl cat projectos-status` |
| K3s, WireGuard ou Fail2ban en gris, « État illisible » | `systemctl` ne joint pas D-Bus | Ne pas remettre `DynamicUser=yes` dans l'unité : il casse D-Bus |
| Toutes les vérifications à la main | — | `sudo -u projectos-statuspage python3 -I /opt/projectos-status/projectos_status.py --config /etc/projectos-status/config.json --check` |

## Retour arrière

Tout retirer (service, fichiers, règle UFW) :

```bash
ansible-playbook -i ~/.config/projectos/hosts.yml \
  -e @$HOME/.config/projectos/platform.yml \
  -e status_page_deploy_approved=true -e status_page_state=absent \
  infrastructure/ansible/playbooks/deploy-status-page.yml
```

**Attendu :** `failed=0`. `sudo ufw status | grep 8080` ne renvoie plus rien.
Puis retirer la ligne ajoutée dans `hardening-vars.yml` d'AegisOps.
