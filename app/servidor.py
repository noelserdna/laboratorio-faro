"""Backend y frontend de Librería Faro en un solo fichero, sin dependencias.

    python3 app/servidor.py        ->  http://localhost:8765

Cada petición pasa por app/reglas.py, que es donde están las reglas de negocio.
"""
import json
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "app"))
import reglas  # noqa: E402

BD = RAIZ / "datos" / "faro.db"
PUERTO = 8765


def conectar():
    con = sqlite3.connect(str(BD))
    con.row_factory = sqlite3.Row
    return con


def listar_pedidos(con):
    filas = con.execute(
        "SELECT p.id, c.nombre AS cliente, p.estado, p.canal, p.total, p.pagado_en, p.entregado_en "
        "FROM pedidos p JOIN clientes c ON c.id = p.cliente_id "
        "WHERE p.deleted_at IS NULL ORDER BY p.id DESC"
    ).fetchall()
    pedidos = []
    for fila in filas:
        pedido = dict(fila)
        try:
            pedido["estado"] = reglas.Estado(fila["estado"]).name
        except ValueError:
            pedido["estado"] = "¿%s?" % fila["estado"]
        pedidos.append(pedido)
    return pedidos


class Peticion(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, cuerpo, estado=200, tipo="application/json; charset=utf-8"):
        datos = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo, ensure_ascii=False).encode()
        self.send_response(estado)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        url = urlparse(self.path)
        consulta = {clave: valores[0] for clave, valores in parse_qs(url.query).items()}
        if url.path == "/":
            return self.responder((RAIZ / "app" / "web" / "index.html").read_bytes(), tipo="text/html; charset=utf-8")
        con = conectar()
        try:
            if url.path == "/api/resumen":
                desde = consulta.get("desde", "2026-07-01")
                hasta = consulta.get("hasta", "2026-09-30")
                fecha = consulta.get("fecha", "2026-11-30")
                return self.responder({
                    "desde": desde, "hasta": hasta, "fecha": fecha,
                    "ingresos_centimos": reglas.ingresos(con, desde, hasta),
                    "clientes_activos": reglas.clientes_activos(con, fecha),
                })
            if url.path == "/api/pedidos":
                return self.responder(listar_pedidos(con))
            if url.path == "/api/integridad":
                return self.responder(reglas.integridad(con))
        finally:
            con.close()
        self.responder({"error": "No existe"}, 404)

    def do_POST(self):
        coincide = re.match(r"^/api/pedidos/(\d+)/(reembolsar|cancelar)$", self.path)
        if not coincide:
            return self.responder({"error": "No existe"}, 404)
        pedido_id, accion = int(coincide.group(1)), coincide.group(2)
        con = conectar()
        try:
            if accion == "reembolsar":
                resultado = reglas.reembolsar(con, pedido_id, motivo="Desde la tienda")
            else:
                resultado = reglas.cancelar(con, pedido_id)
            self.responder(resultado)
        except reglas.ReglaIncumplida as error:
            self.responder({"error": error.mensaje, "regla": error.regla}, 409)
        finally:
            con.close()


if __name__ == "__main__":
    if not BD.exists():
        sys.exit("Falta la base de datos. Ejecuta antes: python3 datos/crear_bd.py")
    print("Librería Faro en http://localhost:%d  (Ctrl+C para parar)" % PUERTO)
    ThreadingHTTPServer(("127.0.0.1", PUERTO), Peticion).serve_forever()
