"""HTTP local: python -m app.server --port 8000."""
import argparse
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .domain import APIError, fail
from .service import ROOT, Service

LOG = logging.getLogger("tcg")
MAX_BODY = 1024 * 1024


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, service=None, web_dir=None, *, db_path=None, data_dir=None):
        self.service = service or Service(db_path=db_path, data_dir=data_dir)
        self.web_dir = Path(web_dir or ROOT / "web").resolve()
        super().__init__(address, Handler)


def create_server(host="127.0.0.1", port=0, *, db_path=None, data_dir=None, web_dir=None):
    """Factory para aceite isolado: port=0 escolhe porta, sem alterar seed.

    Ap�s shutdown/server_close, feche server.service.close().
    """
    return LocalServer((host, port), db_path=db_path, data_dir=data_dir, web_dir=web_dir)


class Handler(BaseHTTPRequestHandler):
    server_version = "TCGLocal/1"
    protocol_version = "HTTP/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, format, *args):
        # N�o registrar URL, cookies, credenciais ou conte�do da cole��o.
        LOG.info("HTTP %s", args[1] if len(args) > 1 else "request")

    def send_bytes(self, status, body, content_type, headers=None, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' https: data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def send_json(self, status, payload, headers=None):
        self.send_bytes(status, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8", headers)

    def check_origin(self):
        host = self.headers.get("Host", "")
        try:
            parsed_host = urlparse("http://" + host)
            hostname = parsed_host.hostname
            port = parsed_host.port or 80
        except ValueError:
            fail(403, "INVALID_HOST", "Host inv�lido.")
        allowed = {"127.0.0.1", "localhost", self.server.server_address[0]}
        if hostname not in allowed or port != self.server.server_address[1]:
            fail(403, "INVALID_HOST", "Acesso restrito ao endere�o local do servidor.")
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{host}":
            fail(403, "CROSS_ORIGIN", "Origem da requisi��o n�o autorizada.")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            fail(403, "CROSS_ORIGIN", "Requisi��o de outro site n�o autorizada.")

    def dispatch(self, method, head=False):
        try:
            self.check_origin()
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if not path.startswith("/api/"):
                if method != "GET":
                    fail(404, "ENDPOINT_NOT_FOUND", "Endpoint n�o encontrado.")
                self.static(path, head)
                return
            if not path.startswith("/api/v1/"):
                fail(404, "ENDPOINT_NOT_FOUND", "Vers�o de API n�o encontrada.")
            if head:
                fail(405, "METHOD_NOT_ALLOWED", "Use GET para consultar a API.")
            payload = {}
            if method in ("POST", "PUT", "DELETE"):
                if self.headers.get("Transfer-Encoding"):
                    fail(400, "INVALID_BODY", "Transfer-Encoding n�o suportado.")
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    fail(400, "INVALID_BODY", "Content-Length inv�lido.")
                if length < 0 or length > MAX_BODY:
                    fail(413, "BODY_TOO_LARGE", "Limite de corpo de 1 MiB excedido.")
                if method in ("POST", "PUT") or length:
                    if self.headers.get_content_type() != "application/json":
                        fail(415, "JSON_REQUIRED", "Envie Content-Type: application/json.")
                    try:
                        raw = self.rfile.read(length)
                        payload = json.loads(raw.decode("utf-8"), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
                    except (ValueError, UnicodeError):
                        fail(400, "INVALID_JSON", "Corpo JSON inv�lido.")
                    if not isinstance(payload, dict):
                        fail(400, "INVALID_JSON", "O corpo JSON deve ser um objeto.")
            cookies = SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie", ""))
            except CookieError:
                pass
            token = cookies["tcg_session"].value if "tcg_session" in cookies else None
            query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
            status, body, headers = self.server.service.handle(method, path[len("/api/v1"):], payload, token, query)
            self.send_json(status, body, headers)
        except APIError as exc:
            error = dict(code=exc.code, message=exc.message)
            if exc.details is not None:
                error["details"] = exc.details
            self.send_json(exc.status, {"error": error})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except Exception:
            LOG.exception("Falha interna em requisi��o")
            self.send_json(500, {"error": {"code": "INTERNAL_ERROR", "message": "Falha interna no servidor."}})

    def static(self, path, head=False):
        root = self.server.web_dir
        target = (root / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            fail(404, "FILE_NOT_FOUND", "P�gina n�o encontrada.")
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        # Windows pode mapear JS para text/plain; imponha tipo utiliz�vel com nosniff.
        if target.suffix == ".js":
            content_type = "text/javascript"
        if content_type.startswith("text/") or content_type == "application/json":
            content_type += "; charset=utf-8"
        self.send_bytes(200, target.read_bytes(), content_type, head=head)

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET", head=True)

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.dispatch("PUT")

    def do_DELETE(self):
        self.dispatch("DELETE")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Comparador local de decks Pok�mon TCG")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--data-dir", help="Diret�rio de ingest�o; alternativa TCG_DATA_DIR")
    parser.add_argument("--db-path", help="Caminho SQLite; alternativa TCG_DB_PATH")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    server = create_server(args.host, args.port, db_path=args.db_path, data_dir=args.data_dir)
    print(f"TCG local: http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.service.close()


if __name__ == "__main__":
    main()

