"""Tests de la page de statut, face à de faux services locaux."""

import http.client
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import projectos_status as ps  # noqa: E402


class FauxService(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        reponses = {"/ok": (200, b'{"status":"UP"}'), "/ko": (503, b"down"), "/autre": (200, b"bonjour")}
        code, corps = reponses.get(self.path, (404, b""))
        self.send_response(code)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


def demarrer(serveur):
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    return serveur


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestVerifications(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faux = demarrer(http.server.ThreadingHTTPServer(("127.0.0.1", 0), FauxService))
        cls.base = f"http://127.0.0.1:{cls.faux.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.faux.shutdown()
        cls.faux.server_close()

    def http(self, chemin, **extra):
        return ps.verifier({"id": "x", "check": {"type": "http", "url": self.base + chemin, **extra}}, 3)

    def test_http_en_ligne(self):
        r = self.http("/ok", contains='"status":"UP"')
        self.assertEqual(r["state"], "up")
        self.assertIn("latency_ms", r)
        self.assertNotIn("cert_days", r)

    def test_http_mauvais_code(self):
        r = self.http("/ko")
        self.assertEqual((r["state"], r["detail"]), ("down", "HTTP 503"))

    def test_http_code_attendu_different(self):
        self.assertEqual(self.http("/ko", expect_status=[503])["state"], "up")

    def test_http_contenu_inattendu(self):
        self.assertEqual(self.http("/autre", contains="UP")["detail"], "Réponse inattendue")

    def test_http_connexion_refusee(self):
        r = ps.verifier({"id": "x", "check": {"type": "http", "url": f"http://127.0.0.1:{port_libre()}/"}}, 2)
        self.assertEqual((r["state"], r["detail"]), ("down", "Connexion refusée"))

    def test_schema_non_pris_en_charge(self):
        r = ps.verifier({"id": "x", "check": {"type": "http", "url": "ftp://exemple/"}}, 2)
        self.assertEqual(r["state"], "down")

    def test_systemd(self):
        cas = {"active\n": "up", "activating\n": "warn", "failed\n": "down", "inactive\n": "down"}
        for sortie, attendu in cas.items():
            with mock.patch.object(ps.subprocess, "run",
                                   return_value=subprocess.CompletedProcess([], 3, sortie, "")) as run:
                r = ps.verifier({"id": "x", "check": {"type": "systemd", "unit": "k3s"}}, 2)
            self.assertEqual(r["state"], attendu, sortie)
            self.assertEqual(run.call_args.args[0], ["systemctl", "is-active", "--", "k3s"])

    def test_systemd_illisible(self):
        erreur = "Failed to retrieve unit state: Transport endpoint is not connected\n"
        with mock.patch.object(ps.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 1, "", erreur)):
            r = ps.verifier({"id": "x", "check": {"type": "systemd", "unit": "k3s"}}, 2)
        self.assertEqual(r["state"], "unknown")
        self.assertIn("Transport endpoint", r["detail"])

    def test_sonde_cassee_isolee(self):
        with mock.patch.dict(ps.VERIFICATEURS, {"http": mock.Mock(side_effect=RuntimeError)}):
            r = ps.verifier({"id": "x", "check": {"type": "http", "url": "http://x/"}}, 2)
        self.assertEqual(r["state"], "unknown")


class TestRendu(unittest.TestCase):
    def test_resume(self):
        self.assertEqual(ps.resume([{"state": "up"}])[0], "up")
        self.assertEqual(ps.resume([{"state": "up"}, {"state": "warn"}])[0], "warn")
        self.assertEqual(ps.resume([{"state": "down"}, {"state": "down"}, {"state": "warn"}]),
                         ("down", "2 services hors service"))

    def test_page_echappe_et_lien(self):
        instantane = {"title": "<b>OS</b>", "checked_at": None, "services": [
            {"id": "a", "name": "n8n<script>", "group": "Apps", "link": "https://n8n.exemple/?a=1&b=2",
             "state": "up", "detail": "HTTP 200", "latency_ms": 12, "cert_days": 60},
            {"id": "b", "name": "K3s", "group": "Serveur", "state": "down", "detail": "Service : failed"}]}
        html = ps.page(instantane, 30)
        self.assertNotIn("<script>", html)
        self.assertIn("n8n&lt;script&gt;", html)
        self.assertIn('href="https://n8n.exemple/?a=1&amp;b=2"', html)
        self.assertIn('rel="noopener noreferrer"', html)
        self.assertIn("1 service hors service", html)
        self.assertIn('name="viewport"', html)
        self.assertIn("certificat : 60 j", html)
        self.assertEqual(html.count('class="btn"'), 1)


class TestServeur(unittest.TestCase):
    def setUp(self):
        config = {"title": "Test", "services": [
            {"id": "k3s", "name": "K3s", "group": "Serveur", "check": {"type": "systemd", "unit": "k3s"}}]}
        self.etat = ps.Etat(config)
        self.serveur = demarrer(ps.Serveur(
            ("127.0.0.1", 0), ps.fabrique_gestionnaire(self.etat, 30), ["127.0.0.0/8"]))
        self.base = f"http://127.0.0.1:{self.serveur.server_address[1]}"

    def tearDown(self):
        self.serveur.shutdown()
        self.serveur.server_close()

    def lire(self, chemin):
        with urllib.request.urlopen(self.base + chemin, timeout=5) as rep:
            return rep.status, dict(rep.headers), rep.read().decode()

    def test_page_avant_premiere_verification(self):
        code, entetes, corps = self.lire("/")
        self.assertEqual(code, 200)
        self.assertIn("Vérification en cours", corps)
        self.assertIn("default-src 'none'", entetes["Content-Security-Policy"])
        self.assertEqual(entetes["Server"].strip(), "projectos-status")

    def test_api_apres_verification(self):
        with mock.patch.object(ps.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, "active\n", "")):
            self.etat.rafraichir()
        _, entetes, corps = self.lire("/api/status")
        donnees = json.loads(corps)
        self.assertEqual(entetes["Content-Type"], "application/json")
        self.assertEqual(donnees["services"][0]["state"], "up")
        self.assertIsNotNone(donnees["checked_at"])

    def test_routes(self):
        self.assertEqual(self.lire("/healthz")[2], "ok\n")
        self.assertIn("text/css", self.lire("/style.css")[1]["Content-Type"])
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.lire("/../etc/passwd")
        self.assertEqual(ctx.exception.code, 404)
        ctx.exception.close()


class TestClientsAutorises(unittest.TestCase):
    def test_client_hors_reseau_refuse(self):
        serveur = demarrer(ps.Serveur(("127.0.0.1", 0), ps.fabrique_gestionnaire(ps.Etat({"services": []}), 30),
                                      ["10.66.66.0/24"]))
        self.addCleanup(serveur.server_close)
        self.addCleanup(serveur.shutdown)
        with self.assertRaises((urllib.error.URLError, ConnectionError, http.client.HTTPException)):
            urllib.request.urlopen(f"http://127.0.0.1:{serveur.server_address[1]}/healthz", timeout=5)


class TestConfig(unittest.TestCase):
    def ecrire(self, config):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(config, f)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_doublon_refuse(self):
        s = {"id": "a", "name": "A", "check": {"type": "systemd", "unit": "a"}}
        with self.assertRaises(ValueError):
            ps.charger_config(self.ecrire({"services": [s, s]}))

    def test_reseau_invalide_refuse(self):
        with self.assertRaises(ValueError):
            ps.charger_config(self.ecrire({"allowed_clients": ["pas-un-reseau"], "services": []}))

    def test_type_inconnu_refuse(self):
        with self.assertRaises(ValueError):
            ps.charger_config(self.ecrire({"services": [{"id": "a", "name": "A", "check": {"type": "ping"}}]}))


if __name__ == "__main__":
    unittest.main()
