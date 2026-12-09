#!/usr/bin/env python3
"""Page de statut de Project OS, joignable seulement par le VPN.

Bibliothèque standard uniquement. Un fil vérifie les services toutes les
`interval` secondes ; les visiteurs lisent le dernier résultat (aucune requête
d'un visiteur ne déclenche de vérification). La page est rendue côté serveur,
sans JavaScript, et se recharge seule.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import html
import ipaddress
import http.client
import http.server
import json
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse

ETATS = {
    "up": "En ligne",
    "warn": "À surveiller",
    "down": "Hors service",
    "unknown": "En attente",
}
BODY_MAX = 64 * 1024
CERT_ALERTE_JOURS = 14
LENTEUR_S = 3.0
ERREURS = {
    "ConnectionRefusedError": "Connexion refusée",
    "TimeoutError": "Pas de réponse (délai dépassé)",
    "gaierror": "Nom introuvable (DNS)",
    "ConnectionResetError": "Connexion coupée",
    "RemoteDisconnected": "Connexion coupée",
    "SSLError": "Erreur TLS",
    "OSError": "Erreur réseau",
}


def erreur(exc: BaseException) -> str:
    return ERREURS.get(type(exc).__name__, type(exc).__name__)


def maintenant() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


# --- Vérifications -----------------------------------------------------------


def verifier_http(check: dict, timeout: float) -> dict:
    url = urllib.parse.urlsplit(check["url"])
    attendu = check.get("expect_status", [200])
    contient = check.get("contains")
    if url.scheme == "https":
        conn = http.client.HTTPSConnection(
            url.hostname, url.port or 443, timeout=timeout,
            context=ssl.create_default_context())
    elif url.scheme == "http":
        conn = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=timeout)
    else:
        return {"state": "down", "detail": "URL non prise en charge"}
    chemin = (url.path or "/") + (f"?{url.query}" if url.query else "")
    debut = time.monotonic()
    try:
        conn.request("GET", chemin, headers={"User-Agent": "projectos-status"})
        rep = conn.getresponse()
        corps = rep.read(BODY_MAX)
        duree = time.monotonic() - debut
        cert = conn.sock.getpeercert() if url.scheme == "https" and conn.sock else None
    except ssl.SSLCertVerificationError as exc:
        return {"state": "down", "detail": f"Certificat refusé : {exc.verify_message}"}
    except (OSError, http.client.HTTPException) as exc:
        return {"state": "down", "detail": erreur(exc)}
    finally:
        conn.close()

    resultat = {"latency_ms": round(duree * 1000)}
    if rep.status not in attendu:
        return resultat | {"state": "down", "detail": f"HTTP {rep.status}"}
    if contient and contient.encode() not in corps:
        return resultat | {"state": "down", "detail": "Réponse inattendue"}
    resultat |= {"state": "up", "detail": f"HTTP {rep.status}"}
    if cert and cert.get("notAfter"):
        fin = dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), dt.timezone.utc)
        jours = (fin - maintenant()).days
        resultat["cert_days"] = jours
        if jours < CERT_ALERTE_JOURS:
            resultat |= {"state": "warn", "detail": f"Certificat : expire dans {jours} j"}
    if resultat["state"] == "up" and duree > LENTEUR_S:
        resultat |= {"state": "warn", "detail": "Réponse lente"}
    return resultat


def verifier_systemd(check: dict, timeout: float) -> dict:
    try:
        sortie = subprocess.run(
            ["systemctl", "is-active", "--", check["unit"]],
            capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"state": "unknown", "detail": type(exc).__name__}
    etat = sortie.stdout.strip()
    if not etat:  # systemctl n'a pas pu lire l'état : panne de la sonde, pas du service
        message = (sortie.stderr.strip().splitlines() or ["sans message"])[-1]
        return {"state": "unknown", "detail": f"État illisible : {message[:120]}"}
    if etat == "active":
        return {"state": "up", "detail": "Service actif"}
    if etat in ("activating", "reloading"):
        return {"state": "warn", "detail": f"Service : {etat}"}
    return {"state": "down", "detail": f"Service : {etat}"}


VERIFICATEURS = {"http": verifier_http, "systemd": verifier_systemd}


def verifier(service: dict, timeout: float) -> dict:
    check = service["check"]
    try:
        resultat = VERIFICATEURS[check["type"]](check, timeout)
    except Exception as exc:  # une sonde cassée ne doit pas arrêter les autres
        resultat = {"state": "unknown", "detail": type(exc).__name__}
    return resultat | {"checked_at": maintenant().isoformat(timespec="seconds")}


class Etat:
    """Derniers résultats, partagés entre le fil de vérification et le serveur."""

    def __init__(self, config: dict):
        self.config = config
        self._verrou = threading.Lock()
        self._resultats: dict[str, dict] = {}
        self._derniere: str | None = None

    def rafraichir(self) -> None:
        services = self.config["services"]
        timeout = float(self.config.get("timeout", 8))
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futurs = {s["id"]: pool.submit(verifier, s, timeout) for s in services}
            resultats = {sid: f.result() for sid, f in futurs.items()}
        with self._verrou:
            self._resultats = resultats
            self._derniere = maintenant().isoformat(timespec="seconds")

    def instantane(self) -> dict:
        with self._verrou:
            resultats = dict(self._resultats)
            derniere = self._derniere
        services = []
        for s in self.config["services"]:
            r = resultats.get(s["id"], {"state": "unknown", "detail": "Première vérification en cours"})
            services.append({k: s[k] for k in ("id", "name", "group", "description", "link") if k in s} | r)
        return {"title": self.config.get("title", "Project OS"), "checked_at": derniere, "services": services}

    def boucle(self, intervalle: float, arret: threading.Event) -> None:
        while not arret.is_set():
            try:
                self.rafraichir()
            except Exception as exc:  # garder la page en vie
                print(f"vérification échouée : {exc!r}", file=sys.stderr, flush=True)
            arret.wait(intervalle)


# --- Rendu HTML --------------------------------------------------------------


def _e(valeur) -> str:
    return html.escape(str(valeur), quote=True)


def resume(services: list[dict]) -> tuple[str, str]:
    etats = [s["state"] for s in services]
    pannes = etats.count("down")
    if pannes:
        return "down", f"{pannes} service{'s' if pannes > 1 else ''} hors service"
    if "warn" in etats:
        return "warn", "Tout répond, avec des points à surveiller"
    if "unknown" in etats:
        return "unknown", "Vérification en cours"
    return "up", "Tous les services fonctionnent"


def heure_locale(iso: str | None) -> str:
    if not iso:
        return "pas encore"
    return dt.datetime.fromisoformat(iso).astimezone().strftime("%d/%m/%Y %H:%M:%S")


def carte(s: dict) -> str:
    infos = [s.get("detail", "")]
    if "latency_ms" in s:
        infos.append(f"{s['latency_ms']} ms")
    if "cert_days" in s:
        infos.append(f"certificat : {s['cert_days']} j")
    lien = ""
    if s.get("link"):
        lien = (f'<a class="btn" href="{_e(s["link"])}" target="_blank" rel="noopener noreferrer">'
                f'Ouvrir<span class="sr"> {_e(s["name"])}</span> ↗</a>')
    description = f'<p class="desc">{_e(s["description"])}</p>' if s.get("description") else ""
    return (
        f'<li class="card {_e(s["state"])}">'
        f'<div class="head"><span class="dot" aria-hidden="true"></span>'
        f'<h3>{_e(s["name"])}</h3><span class="badge">{_e(ETATS.get(s["state"], s["state"]))}</span></div>'
        f'{description}<p class="meta">{" · ".join(_e(i) for i in infos if i)}</p>{lien}</li>'
    )


def page(instantane: dict, intervalle: int) -> str:
    services = instantane["services"]
    etat, texte = resume(services)
    groupes: dict[str, list[dict]] = {}
    for s in services:
        groupes.setdefault(s.get("group", "Services"), []).append(s)
    sections = "".join(
        f'<section><h2>{_e(g)}</h2><ul class="grid">{"".join(carte(s) for s in liste)}</ul></section>'
        for g, liste in groupes.items())
    titre = _e(instantane["title"])
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{int(intervalle)}">
<meta name="robots" content="noindex, nofollow">
<title>{titre} · statut</title>
<link rel="stylesheet" href="/style.css">
</head>
<body>
<header>
<h1>{titre}</h1>
<p class="summary {etat}"><span class="dot" aria-hidden="true"></span>{_e(texte)}</p>
<p class="updated">Dernière vérification : {_e(heure_locale(instantane["checked_at"]))}
· mise à jour toutes les {int(intervalle)} s</p>
</header>
<main>{sections}</main>
<footer>Accessible uniquement par le VPN WireGuard.</footer>
</body>
</html>
"""


CSS = """\
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--text:#1b1f24;--muted:#5d6670;--line:#e2e5e9;
--up:#1a7f37;--warn:#9a6700;--down:#cf222e;--unknown:#6e7781;--accent:#0969da}
@media (prefers-color-scheme:dark){:root{--bg:#0d1117;--card:#161b22;--text:#e6edf3;--muted:#9198a1;
--line:#30363d;--up:#3fb950;--warn:#d29922;--down:#f85149;--unknown:#8b949e;--accent:#4493f8}}
*{box-sizing:border-box}
body{margin:0;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text)}
header,main,footer{max-width:1100px;margin:0 auto;padding:0 16px}
header{padding-top:28px}
h1{margin:0 0 12px;font-size:1.6rem}
h2{margin:28px 0 12px;font-size:.85rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
h3{margin:0;font-size:1.05rem;flex:1;min-width:0;overflow-wrap:anywhere}
.summary{display:flex;align-items:center;gap:10px;margin:0;padding:14px 16px;border-radius:10px;
background:var(--card);border:1px solid var(--line);border-left:5px solid var(--c);font-weight:600}
.updated{margin:8px 0 0;font-size:.85rem;color:var(--muted)}
.grid{list-style:none;margin:0;padding:0;display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}
.card{display:flex;flex-direction:column;gap:6px;padding:16px;border-radius:10px;background:var(--card);
border:1px solid var(--line);border-top:4px solid var(--c)}
.head{display:flex;align-items:center;gap:10px}
.dot{width:10px;height:10px;border-radius:50%;background:var(--c);flex:none}
.badge{font-size:.75rem;font-weight:600;color:var(--c);white-space:nowrap}
.desc{margin:0;color:var(--muted);font-size:.9rem}
.meta{margin:0;font-size:.85rem;color:var(--muted);overflow-wrap:anywhere}
.btn{align-self:flex-start;margin-top:auto;padding:8px 14px;border-radius:8px;background:var(--accent);
color:#fff;text-decoration:none;font-weight:600;font-size:.9rem}
.btn:hover,.btn:focus-visible{filter:brightness(1.1);outline:2px solid var(--accent);outline-offset:2px}
.up{--c:var(--up)}.warn{--c:var(--warn)}.down{--c:var(--down)}.unknown{--c:var(--unknown)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
footer{padding:32px 16px;font-size:.8rem;color:var(--muted)}
@media (max-width:520px){header{padding-top:18px}h1{font-size:1.3rem}.grid{grid-template-columns:1fr}
.btn{align-self:stretch;text-align:center;padding:12px}}
"""


# --- Serveur HTTP ------------------------------------------------------------

ENTETES_SECURITE = {
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; base-uri 'none'; "
                               "form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def fabrique_gestionnaire(etat: Etat, intervalle: int):
    class Gestionnaire(http.server.BaseHTTPRequestHandler):
        server_version = "projectos-status"
        sys_version = ""
        timeout = 10

        def _envoyer(self, code: int, type_: str, corps: str, tete: bool = False) -> None:
            donnees = corps.encode()
            self.send_response(code)
            self.send_header("Content-Type", type_)
            self.send_header("Content-Length", str(len(donnees)))
            for cle, valeur in ENTETES_SECURITE.items():
                self.send_header(cle, valeur)
            self.end_headers()
            if not tete:
                self.wfile.write(donnees)

        def _router(self, tete: bool) -> None:
            chemin = urllib.parse.urlsplit(self.path).path
            if chemin == "/":
                self._envoyer(200, "text/html; charset=utf-8", page(etat.instantane(), intervalle), tete)
            elif chemin == "/style.css":
                self._envoyer(200, "text/css; charset=utf-8", CSS, tete)
            elif chemin == "/api/status":
                self._envoyer(200, "application/json", json.dumps(etat.instantane(), ensure_ascii=False), tete)
            elif chemin == "/healthz":
                self._envoyer(200, "text/plain; charset=utf-8", "ok\n", tete)
            else:
                self._envoyer(404, "text/plain; charset=utf-8", "introuvable\n", tete)

        def do_GET(self):  # noqa: N802 (nom imposé par http.server)
            self._router(False)

        def do_HEAD(self):  # noqa: N802
            self._router(True)

        def log_message(self, fmt, *args):
            pass  # pas de journal par requête

    return Gestionnaire


class Serveur(http.server.ThreadingHTTPServer):
    """N'accepte que les clients des réseaux autorisés (boucle locale, VPN).

    Une règle UFW de K3s laisse les Pods joindre l'hôte : ce filtre les écarte.
    """

    daemon_threads = True

    def __init__(self, adresse, gestionnaire, clients_autorises):
        self.clients_autorises = [ipaddress.ip_network(r) for r in clients_autorises]
        super().__init__(adresse, gestionnaire)

    def verify_request(self, request, client_address):
        ip = ipaddress.ip_address(client_address[0])
        return any(ip in reseau for reseau in self.clients_autorises)


def charger_config(chemin: str) -> dict:
    with open(chemin, encoding="utf-8") as f:
        config = json.load(f)
    ids = [s["id"] for s in config["services"]]
    if len(ids) != len(set(ids)):
        raise ValueError("identifiants de service en double")
    for reseau in config.get("allowed_clients", []):
        ipaddress.ip_network(reseau)
    for s in config["services"]:
        if s["check"]["type"] not in VERIFICATEURS:
            raise ValueError(f"type de vérification inconnu : {s['check']['type']}")
    return config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--check", action="store_true", help="vérifier une fois, afficher le JSON et quitter")
    args = parser.parse_args(argv)

    config = charger_config(args.config)
    etat = Etat(config)
    if args.check:
        etat.rafraichir()
        print(json.dumps(etat.instantane(), ensure_ascii=False, indent=2))
        return 0

    intervalle = int(config.get("interval", 30))
    arret = threading.Event()
    threading.Thread(target=etat.boucle, args=(intervalle, arret), daemon=True).start()
    serveur = Serveur((config["listen_address"], int(config["listen_port"])),
                      fabrique_gestionnaire(etat, intervalle),
                      config.get("allowed_clients", ["127.0.0.0/8", "::1/128"]))
    print(f"page de statut sur http://{config['listen_address']}:{config['listen_port']}/", flush=True)
    try:
        serveur.serve_forever()
    finally:
        arret.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
