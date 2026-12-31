"""REST API on the stdlib http.server — no third-party dependencies.

Routes (JSON in/out, errors as {"error": {"code", "message"}}):
  GET  /api/health            GET  /api/stats
  GET  /api/projects          POST /api/projects
  GET  /api/projects/{id}     POST /api/projects/{id}/mrv
  POST /api/mrv/{id}/verify   POST /api/batches          GET /api/batches
  POST /api/transfer          POST /api/retire
  GET  /api/portfolio/{holder}
  GET  /api/pools             POST /api/pools            GET /api/pools/{id}/quote?side=buy&amount=
  GET  /api/audit             GET  /  (web demo UI)
Demo seed data is loaded by default and labelled as demo in the UI.
"""
from __future__ import annotations
import json, logging, os
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
from .demo_data import seed_demo
from .errors import CarbonError, NotFoundError, ValidationError
from .registry import CarbonRegistry

log = logging.getLogger("carbon_credit.server")
WEB = Path(__file__).resolve().parent.parent / "web" / "index.html"

def make_handler(registry: CarbonRegistry):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, fmt, *args): log.info("%s %s", self.command, self.path)
        def _send(self, status, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status); self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(raw)
        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError as exc:
                raise ValidationError("invalid Content-Length") from exc
            if length < 0 or length > 1_000_000: raise ValidationError("request body too large")
            raw = self.rfile.read(length) if length else b"{}"
            try: data = json.loads(raw or b"{}")
            except json.JSONDecodeError as exc: raise ValidationError("body must be valid JSON") from exc
            if not isinstance(data, dict): raise ValidationError("body must be a JSON object")
            return data
        def _route(self, method):
            parsed = urlparse(self.path); parts = [unquote(p) for p in parsed.path.split("/") if p]
            q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            r = registry
            if method == "GET" and parsed.path in ("/", "/index.html"):
                return self._send(200, WEB.read_bytes() if WEB.exists() else b"<h1>Carbon Credit Tokenisation</h1>", "text/html; charset=utf-8")
            if parts[:1] != ["api"]: raise NotFoundError("route not found")
            rest = parts[1:]
            if method == "GET" and rest == ["health"]: return self._send(200, {"status": "ok", "demo_data": True})
            if method == "GET" and rest == ["stats"]: return self._send(200, r.stats())
            if method == "GET" and rest == ["projects"]:
                return self._send(200, {"projects": [p.to_dict() for p in r.projects.values()]})
            if method == "POST" and rest == ["projects"]:
                d = self._body()
                p = r.register_project(d["project_id"], d["name"], d["owner"], d["project_type"],
                                       d["country"], d["methodology"], d["start_year"],
                                       d.get("buffer_percent", "10"), d.get("additionality_score", "0.8"))
                return self._send(201, p.to_dict())
            if method == "GET" and len(rest) == 2 and rest[0] == "projects":
                return self._send(200, r.get_project(rest[1]).to_dict())
            if method == "POST" and len(rest) == 3 and rest[0] == "projects" and rest[2] == "mrv":
                d = self._body()
                rec = r.submit_mrv(d["record_id"], rest[1], d["period_start"], d["period_end"], d["measured_tonnes"])
                return self._send(201, rec.to_dict())
            if method == "POST" and len(rest) == 3 and rest[0] == "mrv" and rest[2] == "verify":
                d = self._body()
                if not isinstance(d.get("approve", True), bool):
                    raise ValidationError("approve must be a boolean")
                return self._send(200, r.verify_mrv(rest[1], d.get("verifier", ""), d.get("approve", True)).to_dict())
            if method == "GET" and rest == ["batches"]:
                return self._send(200, {"batches": [b.to_dict() for b in r.batches.values()]})
            if method == "POST" and rest == ["batches"]:
                d = self._body()
                b = r.issue_credits(d["batch_id"], d["mrv_record_id"], d["vintage_year"],
                                    d.get("tokens_per_credit", "1000"))
                return self._send(201, b.to_dict())
            if method == "POST" and rest == ["transfer"]:
                d = self._body()
                return self._send(200, r.transfer_tokens(d["batch_id"], d["sender"], d["recipient"], d["tokens"]))
            if method == "POST" and rest == ["retire"]:
                d = self._body()
                cert = r.retire(d["batch_id"], d["holder"], d["tokens"], d["beneficiary"], d.get("reason", "offset"))
                return self._send(201, cert.to_dict())
            if method == "GET" and len(rest) == 2 and rest[0] == "portfolio":
                return self._send(200, r.holder_portfolio(rest[1]))
            if method == "GET" and rest == ["pools"]:
                return self._send(200, {"pools": [p.to_dict() for p in r.pools.values()]})
            if method == "POST" and rest == ["pools"]:
                d = self._body()
                pool = r.create_pool(d["pool_id"], d["batch_id"], d["reserve_tokens"],
                                     d["reserve_quote"], d.get("fee_bps", 30), d.get("provider"))
                return self._send(201, pool.to_dict())
            if method == "GET" and len(rest) == 3 and rest[0] == "pools" and rest[2] == "quote":
                pool = r.get_pool(rest[1]); amount = q.get("amount", "100")
                side = q.get("side", "buy")
                if side not in ("buy", "sell"):
                    raise ValidationError("side must be buy or sell")
                quote = pool.quote_buy_tokens(amount) if side == "buy" else pool.quote_sell_tokens(amount)
                return self._send(200, quote.to_dict())
            if method == "GET" and rest == ["audit"]:
                return self._send(200, {"valid": r.audit.verify(),
                                        "entries": [e.to_dict() for e in r.audit.entries]})
            raise NotFoundError(f"no route for {method} {parsed.path}")
        def _handle(self, method):
            try: self._route(method)
            except CarbonError as exc:
                self._send(exc.http_status, {"error": {"code": exc.code, "message": str(exc)}})
            except KeyError as exc:
                self._send(422, {"error": {"code": "validation_error", "message": f"missing field {exc}"}})
            except Exception:  # never leak a stack trace to clients
                log.exception("unhandled error"); self._send(500, {"error": {"code": "internal", "message": "internal error"}})
        def do_GET(self): self._handle("GET")
        def do_POST(self): self._handle("POST")
    return Handler

def serve(host="127.0.0.1", port=8765, registry=None):
    registry = registry if registry is not None else seed_demo()
    server = ThreadingHTTPServer((host, port), make_handler(registry))
    print(f"Carbon Credit Tokenisation demo API on http://{host}:{port} (demo data)")
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    serve(os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8765")))
