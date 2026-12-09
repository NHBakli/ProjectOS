#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

export ANSIBLE_CONFIG="$repo_root/infrastructure/ansible.cfg"
export ANSIBLE_LOCAL_TEMP="${TMPDIR:-/tmp}/projectos-ansible-local"
export ANSIBLE_REMOTE_TEMP="${TMPDIR:-/tmp}/projectos-ansible-remote"
export XDG_CACHE_HOME="${TMPDIR:-/tmp}/projectos-cache"

yamllint -d '{extends: relaxed, rules: {line-length: {max: 120}}}' \
  .github/workflows/ci.yml infrastructure/ansible/inventories/production/hosts.example.yml \
  infrastructure/ansible/inventories/production/k3s-approval.example.yml \
  infrastructure/ansible/inventories/production/platform.example.yml \
  infrastructure/ansible/requirements.yml \
  infrastructure/ansible/playbooks/ infrastructure/ansible/roles/k3s/defaults/ \
  infrastructure/ansible/roles/k3s/tasks/ infrastructure/ansible/roles/k3s/handlers/ \
  infrastructure/ansible/roles/status_page/defaults/ infrastructure/ansible/roles/status_page/tasks/ \
  infrastructure/ansible/roles/status_page/handlers/ \
  infrastructure/kind/cluster.yaml kubernetes/smoke/ kubernetes/cert-manager/ kubernetes/sonarqube/ helm/ \
  pld/pld.example.yml pld/modeles/
bash -n scripts/generer-pld.sh
for playbook in infrastructure/ansible/playbooks/*.yml; do
  ansible-playbook --syntax-check "$playbook"
done
ansible-lint infrastructure/ansible/playbooks/*.yml
python3 -m unittest discover -s pld/tests
python3 -m unittest discover -s status/tests
# Tests Word/Excel du générateur de PLD : avec son environnement s'il existe (./scripts/generer-pld.sh le crée)
pld_python="${PROJECTOS_PLD_VENV:-$HOME/.cache/projectos/pld-venv}/bin/python"
if [[ -x "$pld_python" ]]; then
  "$pld_python" -m unittest discover -s pld/tests
fi
