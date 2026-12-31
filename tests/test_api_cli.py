import io, json, threading, unittest, urllib.request, urllib.error
from contextlib import redirect_stdout
from http.server import ThreadingHTTPServer
from carbon_credit.server import make_handler
from carbon_credit.demo_data import seed_demo
from carbon_credit import cli

class TestAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(seed_demo()))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls): cls.server.shutdown(); cls.server.server_close()
    def call(self, path, payload=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Content-Type": "application/json"},
            method="POST" if payload is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=5) as r: return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
    def test_health_and_stats(self):
        self.assertEqual(self.call("/api/health")[1]["status"], "ok")
        self.assertTrue(self.call("/api/stats")[1]["audit_valid"])
    def test_projects_and_batches(self):
        self.assertGreaterEqual(len(self.call("/api/projects")[1]["projects"]), 1)
        self.assertEqual(self.call("/api/batches")[1]["batches"][0]["vintage_year"], 2025)
    def test_quote_endpoint(self):
        status, q = self.call("/api/pools/pool-2025/quote?side=buy&amount=100")
        self.assertEqual(status, 200); self.assertGreater(float(q["amount_out"]), 0)
    def test_create_project_then_mrv_flow(self):
        s, _ = self.call("/api/projects", {"project_id": "p-api", "name": "API Demo", "owner": "o-api",
            "project_type": "cookstoves", "country": "KE", "methodology": "AMS-II.G", "start_year": 2024})
        self.assertEqual(s, 201)
        s, _ = self.call("/api/projects/p-api/mrv", {"record_id": "m-api", "period_start": "2025-01-01",
                                                    "period_end": "2025-12-31", "measured_tonnes": "500"})
        self.assertEqual(s, 201)
        s, rec = self.call("/api/mrv/m-api/verify", {"verifier": "v-api"})
        self.assertEqual(rec["status"], "verified")
    def test_error_shape_and_404(self):
        s, body = self.call("/api/projects/nope")
        self.assertEqual(s, 404); self.assertEqual(body["error"]["code"], "not_found")
    def test_validation_error(self):
        s, body = self.call("/api/transfer", {"batch_id": "batch-2025", "sender": "buyer-demo",
                                              "recipient": "buyer-demo", "tokens": "1"})
        self.assertEqual(s, 422)
    def test_audit_endpoint(self):
        self.assertTrue(self.call("/api/audit")[1]["valid"])

class TestCLI(unittest.TestCase):
    def run_cli(self, argv):
        buf = io.StringIO()
        with redirect_stdout(buf): code = cli.main(argv)
        return code, buf.getvalue()
    def test_demo(self):
        code, out = self.run_cli(["demo"]); self.assertEqual(code, 0); self.assertIn("DEMO DATA", out)
    def test_quote_and_retire_cost(self):
        self.assertIn("amount_out", self.run_cli(["quote", "--amount", "100"])[1])
        self.assertIn('"cost": "9.0"', self.run_cli(
            ["retire-cost", "--tokens", "500", "--price-per-credit", "18"])[1])
if __name__ == "__main__": unittest.main()
