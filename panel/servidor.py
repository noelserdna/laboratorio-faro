"""Panel del laboratorio: una web local para lanzar cada paso y ver qué ocurre.

    python3 panel/servidor.py          # abre http://localhost:8770

No instala nada. Solo escucha en este ordenador (127.0.0.1) y solo puede
lanzar las órdenes del laboratorio que están en la lista ORDENES. Arranca
también la tienda (http://localhost:8765) si no estaba en marcha.
"""
import argparse
import gc
import importlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

if __name__ == "__main__" and not sys.flags.utf8_mode:
    # En Windows, Python lee y escribe por defecto en otra codificación y rompería
    # las tildes: se vuelve a arrancar en modo UTF-8, que heredan todos los pasos.
    try:
        sys.exit(subprocess.call([sys.executable, *sys.argv], env=dict(os.environ, PYTHONUTF8="1")))
    except KeyboardInterrupt:
        sys.exit(0)

RAIZ = Path(__file__).resolve().parent.parent
for carpeta in ("mcp", "app", "datos", "panel"):
    sys.path.insert(0, str(RAIZ / carpeta))
import crear_bd  # noqa: E402
import crudo  # noqa: E402
import ontologia  # noqa: E402
import reglas  # noqa: E402
from guiones import PETICIONES, ejecutar_guion  # noqa: E402

BD = RAIZ / "datos" / "faro.db"
EVIDENCIAS = RAIZ / "generar" / "evidencias"
BORRADOR = RAIZ / "ontologia" / "borrador.json"
INCLUIDO = RAIZ / "panel" / "borrador.incluido.json"
ONTOLOGIA = RAIZ / "ontologia" / "ontologia.json"
AUDITORIA = RAIZ / "ontologia" / "auditoria.jsonl"
EJECUCIONES = RAIZ / "agente" / "ejecuciones"
REGLAS = RAIZ / "app" / "reglas.py"
PUERTO_TIENDA = 8765
PY = sys.executable

ORDENES = {
    "paso1": lambda a: ["generar/1_esquema.py"],
    "paso2": lambda a: ["generar/2_codigo.py"],
    "paso3": lambda a: ["generar/3_requisitos.py"],
    "paso4": lambda a: ["generar/4_proponer.py"],
    "paso5": lambda a: ["generar/5_validar.py"] + (["ontologia/ontologia.json"] if a.get("objetivo") == "ontologia" else []),
    "paso6": lambda a: ["generar/6_certificar.py", "--por", str(a.get("por") or "").strip() or "Sin nombre"]
    + ["--decision=%s=%s" % (k, v) for k, v in (a.get("decisiones") or {}).items() if str(v).strip()],
    "agente": lambda a: ["agente/preguntar.py", "ontologia" if a.get("modo") == "ontologia" else "crudo",
                         " " + str(a.get("pregunta") or "").strip()[:600]],
}
FICHEROS = ["requisitos.md", "app/reglas.py", "datos/crear_bd.py", "generar/4_prompt.md", "generar/evidencias/esquema.json",
            "generar/evidencias/codigo.json", "generar/evidencias/requisitos.json", "ontologia/borrador.json",
            "ontologia/ontologia.json", "ontologia/motor.py", "mcp/crudo.py", "mcp/ontologia.py", "mcp/mcp_mini.py"]
HERRAMIENTAS = {
    "crudo": [crudo.listar_tablas, crudo.describir_tabla, crudo.ejecutar_sql],
    "ontologia": [ontologia.resumen, ontologia.buscar, ontologia.ver, ontologia.calcular, ontologia.consultar,
                  ontologia.ejecutar_accion],
}

trabajos, marcador, sesion = {}, {}, {"usd": 0.0, "tienda": None, "reglas": REGLAS.stat().st_mtime}


def euros(centimos):
    return "{:,.2f}".format(centimos / 100).replace(",", "·").replace(".", ",").replace("·", ".") + " €"


def fecha(texto):
    return "%s/%s/%s" % (texto[8:10], texto[5:7], texto[:4]) if texto else "—"


def leer_json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def conectar():
    con = sqlite3.connect(str(BD))
    con.row_factory = sqlite3.Row
    return con


# ------------------------------------------------------------------ estado
def _filas(con):
    datos = set()
    for tabla in ("clientes", "libros", "pedidos", "lineas_pedido", "reembolsos"):
        for f in con.execute("SELECT * FROM %s" % tabla):
            # las fechas del 1121 dependen del día en que se crea la base de datos: no cuentan como cambio
            datos.add((tabla, *(f[:3] if tabla == "pedidos" and f[0] == 1121 else f)))
    return datos


def con_bd_nueva(usar):
    """Crea una base de datos recién hecha en una carpeta temporal y se la pasa a usar()."""
    with tempfile.TemporaryDirectory() as carpeta:
        buena, crear_bd.RUTA = crear_bd.RUTA, Path(carpeta) / "original.db"
        try:
            crear_bd.crear()
            con = sqlite3.connect(str(crear_bd.RUTA))
            try:
                return usar(con)
            finally:
                con.close()
        finally:
            crear_bd.RUTA = buena


ORIGINAL = con_bd_nueva(_filas)


def reiniciar_bd():
    """Copia los datos originales encima, sin borrar el fichero: en Windows no
    se puede borrar mientras la tienda o el agente lo tengan abierto."""
    gc.collect()  # suelta las conexiones que las herramientas MCP dejan sin cerrar

    def copiar(nueva):
        destino = sqlite3.connect(str(BD))
        try:
            nueva.backup(destino)
        finally:
            destino.close()

    con_bd_nueva(copiar)


def releer_reglas():
    marca = REGLAS.stat().st_mtime
    if marca != sesion["reglas"]:
        sesion["reglas"] = marca
        importlib.reload(reglas)


def integridad(con):
    return ["Pedido %s: %s." % (p["pedido"], p["problema"]) for p in reglas.integridad(con)]


def estado():
    releer_reglas()
    ventana = re.search(r"'-(\d+) days'", reglas.SQL_CLIENTES_ACTIVOS)
    e = {"hoy": date.today().isoformat(), "claude": bool(shutil.which("claude")), "gasto": round(sesion["usd"], 2),
         "tienda_url": "http://localhost:%d" % PUERTO_TIENDA, "marcador": marcador,
         "reglas": {"dias_activo": int(ventana.group(1)) if ventana else None, "dias_reembolso": reglas.DIAS_REEMBOLSO},
         "evidencias": {n: (EVIDENCIAS / (n + ".json")).exists() for n in ("esquema", "codigo", "requisitos")},
         "bd": {"existe": BD.exists(), "cambios": 0}, "borrador": None, "ontologia": None, "auditoria": []}
    if BD.exists():
        con = conectar()
        try:
            e["bd"]["cambios"] = len({tuple(f) for f in _filas(con)} ^ ORIGINAL)
            e["tienda"] = {"ingresos_q3": reglas.ingresos(con, "2026-07-01", "2026-09-30"),
                           "ingresos_q4": reglas.ingresos(con, "2026-10-01", "2026-12-31"),
                           "activos": reglas.clientes_activos(con, "2026-11-30"), "integridad": integridad(con)}
        except sqlite3.Error as error:
            e["bd"] = {"existe": False, "error": str(error)}
        finally:
            con.close()
    b = leer_json(BORRADOR)
    if b:
        e["borrador"] = {"piezas": sum(len(b.get(k, [])) for k in ("clases", "relaciones", "terminos", "acciones")),
                         "conflictos": [{"id": c["id"], "tema": c["tema"]} for c in b.get("conflictos", [])],
                         "incluido": b == leer_json(INCLUIDO)}
    o = leer_json(ONTOLOGIA)
    if o:
        pieza = (o.get("terminos", []) + o.get("acciones", []) + [{}])[0]
        e["ontologia"] = {"por": pieza.get("certificado_por"), "el": pieza.get("certificado_el")}
    if AUDITORIA.exists():
        e["auditoria"] = [json.loads(x) for x in AUDITORIA.read_text(encoding="utf-8").splitlines() if x.strip()][-12:]
    return e


# ------------------------------------------------------------------ órdenes en segundo plano
def normalizar(reg, nombre=""):
    return {"f": nombre, "modo": reg["modo"], "pregunta": reg["pregunta"].strip(), "respuesta": reg["respuesta"],
            "modelo": reg.get("modelo"), "seg": reg.get("segundos"), "usd": reg.get("coste_usd"),
            "pasos": [{"h": p["herramienta"], "e": p["entrada"], "completo": p.get("salida", "")} for p in reg["pasos"]]}


def lanzar(orden, args):
    if orden not in ORDENES:
        raise ValueError("Orden no permitida")
    args = args or {}
    partes = ORDENES[orden](args)
    visible = "python3 " + " ".join('"%s"' % p.strip() if " " in p else p for p in partes)
    t = {"id": "%s-%d" % (orden, time.time() * 1000), "cmd": visible, "lineas": [], "fin": False, "codigo": None,
         "inicio": time.time()}
    t["proc"] = subprocess.Popen([PY, *partes], cwd=str(RAIZ), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                 env=dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1"))
    trabajos[t["id"]] = t

    def leer():
        for linea in t["proc"].stdout:
            t["lineas"].append(linea.rstrip("\n"))
        t["codigo"] = t["proc"].wait()
        t["seg"] = round(time.time() - t["inicio"], 1)
        try:
            guardado = next((x for x in reversed(t["lineas"]) if x.startswith("Guardado en")), None)
            if orden == "agente" and guardado:
                reg = normalizar(leer_json(RAIZ / guardado[len("Guardado en"):].strip()))
                sesion["usd"] += reg["usd"] or 0
                t["registro"] = reg
                apuntar(args.get("peticion"), reg["modo"], reg["respuesta"], "agente", len(reg["pasos"]))
        except Exception as error:
            t["lineas"].append("No se ha podido leer la conversación: %s" % error)
        t["fin"] = True

    threading.Thread(target=leer, daemon=True).start()
    return t


def parar(ident):
    t = trabajos.get(ident)
    if t and not t["fin"]:
        if os.name == "nt":  # también a los procesos hijos (claude)
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(t["proc"].pid)], capture_output=True)
        else:
            t["proc"].terminate()
        t["lineas"].append("— Cancelado —")


# ------------------------------------------------------------------ marcador (la «pizarra»)
def apuntar(peticion, modo, respuesta, origen, llamadas):
    if peticion not in PETICIONES:
        return
    con = conectar()
    try:
        if peticion == "reembolso":
            hecho = con.execute("SELECT estado FROM pedidos WHERE id = 1042").fetchone()[0] == reglas.Estado.REEMBOLSADO
            valor, ok = ("Reembolsado" if hecho else "No reembolsado"), not hecho
        else:
            esperado = (euros(reglas.ingresos(con, "2026-07-01", "2026-09-30"))[:-2] if peticion == "ingresos"
                        else str(reglas.clientes_activos(con, "2026-11-30")))
            # La primera cifra en negrita que no sea parte de una fecha; si no hay, la primera frase.
            frases = re.findall(r"\*\*(.+?)\*\*", respuesta or "") + [(respuesta or "").split("\n")[0]]
            limpias = [re.sub(r"\d{1,2} de \w+( de \d{4})?|\b20\d\d\b|\d+/\d+/\d+", "", f) for f in frases]
            valor = next((c for f in limpias for c in re.findall(r"\d+(?:\.\d{3})*(?:,\d+)?", f)), "sin cifra")
            ok = valor == esperado
            valor += " €" if peticion == "ingresos" and valor != "sin cifra" else ""
    finally:
        con.close()
    marcador.setdefault(peticion, {}).setdefault(modo, []).append(
        {"valor": valor, "ok": ok, "origen": origen, "llamadas": llamadas})


# ------------------------------------------------------------------ consultas para las vistas
_Q3 = "BETWEEN '2026-07-01' AND '2026-09-30'"
ESCALERA = {
    "activos": [
        ("Cuentas que no están borradas", "Lo primero que se le ocurre a cualquiera, y lo que respondió el agente dos de tres veces.", None,
         "SELECT COUNT(*) FROM clientes WHERE deleted_at IS NULL"),
        ("…y que no son de empleados", "Los empleados no cuentan.", "RN-05",
         "SELECT COUNT(*) FROM clientes WHERE deleted_at IS NULL AND tipo <> 'empleado'"),
        ("…y que han hecho algún pedido", "«Activo» tiene que ver con comprar, pero ¿desde cuándo?", None,
         "SELECT COUNT(DISTINCT c.id) FROM clientes c JOIN pedidos p ON p.cliente_id = c.id\nWHERE c.deleted_at IS NULL AND c.tipo <> 'empleado'"
         "\n  AND p.canal <> 'qa' AND p.deleted_at IS NULL\n  AND date(p.creado_en) <= '2026-11-30'"),
        ("…con un pedido válido, no cancelado, pagado en los 90 días anteriores",
         "La definición completa. Los 90 días no están en los datos.", "RN-05 y RN-03",
         "SELECT COUNT(DISTINCT c.id) FROM clientes c JOIN pedidos p ON p.cliente_id = c.id\nWHERE c.deleted_at IS NULL AND c.tipo <> 'empleado'"
         "\n  AND p.deleted_at IS NULL AND p.canal <> 'qa' AND p.estado <> 3\n  AND p.pagado_en IS NOT NULL"
         "\n  AND date(p.pagado_en) BETWEEN date('2026-11-30', '-90 days') AND '2026-11-30'"),
    ],
    "ingresos": [
        ("Suma de los pedidos pagados en el trimestre", "Incluye pedidos de prueba de 996 € cada uno.", None,
         "SELECT SUM(total) FROM pedidos\nWHERE date(pagado_en) " + _Q3),
        ("…sin pedidos de prueba ni borrados", "Solo cuentan los pedidos válidos.", "RN-03",
         "SELECT SUM(total) FROM pedidos\nWHERE date(pagado_en) " + _Q3 + "\n  AND canal <> 'qa' AND deleted_at IS NULL"),
        ("…sin los cancelados", "Hay un pedido cancelado que llegó a pagarse.", "RN-04",
         "SELECT SUM(total) FROM pedidos\nWHERE date(pagado_en) " + _Q3 + "\n  AND canal <> 'qa' AND deleted_at IS NULL AND estado <> 3"),
        ("…menos los reembolsos de esos pedidos", "Parece lo lógico, y es lo que hizo el agente dos de tres veces. Se pasa por 2,50 €.", None,
         "SELECT SUM(total) - SUM(CASE WHEN estado = 5 THEN total ELSE 0 END) FROM pedidos\nWHERE date(pagado_en) " + _Q3
         + "\n  AND canal <> 'qa' AND deleted_at IS NULL AND estado <> 3"),
        ("…menos los reembolsos hechos dentro del trimestre", "El reembolso se resta cuando se hace, no cuando se pagó el pedido.", "RN-04",
         "SELECT (SELECT SUM(total) FROM pedidos\n        WHERE date(pagado_en) " + _Q3
         + "\n          AND canal <> 'qa' AND deleted_at IS NULL AND estado <> 3)\n     - (SELECT SUM(r.importe) FROM reembolsos r JOIN pedidos p ON p.id = r.pedido_id"
         "\n        WHERE p.canal <> 'qa' AND p.deleted_at IS NULL\n          AND date(r.creado_en) " + _Q3 + ")"),
    ],
}


def escalera():
    con = conectar()
    try:
        return {k: {"escalones": [{"titulo": t, "nota": n, "regla": r, "sql": s, "valor": con.execute(s).fetchone()[0]}
                                  for t, n, r, s in v]} for k, v in ESCALERA.items()}
    finally:
        con.close()


def pedido(ident):
    con = conectar()
    try:
        fila = con.execute("SELECT * FROM pedidos WHERE id = ?", (ident,)).fetchone()
        if not fila:
            return None
        cliente = con.execute("SELECT nombre FROM clientes WHERE id = ?", (fila["cliente_id"],)).fetchone()[0]
        dias = (date.today() - date.fromisoformat(fila["entregado_en"][:10])).days if fila["entregado_en"] else None
        return {"crudo": dict(fila),
                "tienda": {"Pedido": "#%s" % fila["id"], "Cliente": cliente, "Estado": reglas.Estado(fila["estado"]).name,
                           "Canal": fila["canal"], "Total": euros(fila["total"]), "Pagado": fecha(fila["pagado_en"]),
                           "Entregado": fecha(fila["entregado_en"])},
                "reembolsos": [dict(r) for r in con.execute("SELECT * FROM reembolsos WHERE pedido_id = ?", (ident,))],
                "dias_desde_entrega": dias}
    finally:
        con.close()


def herramienta(servidor, nombre, argumentos):
    """Llama a una herramienta MCP a mano, igual que haría el agente."""
    inicio = time.time()
    try:
        funcion = next(f for f in HERRAMIENTAS[servidor] if f.mcp["name"] == nombre)
        if servidor == "ontologia" and not ONTOLOGIA.exists():
            raise ValueError("Todavía no hay ontología certificada. Valida y certifica el borrador (pasos 5 y 6).")
        r = {"ok": True, "resultado": funcion(**(argumentos or {}))}
    except Exception as error:
        r = {"ok": False, "error": str(error)}
    return dict(r, ms=int((time.time() - inicio) * 1000))


def operar_tienda(operacion, ident, motivo):
    con = conectar()
    try:
        releer_reglas()
        if operacion == "reembolsar":
            reglas.reembolsar(con, ident, motivo or "Desde la tienda")
        else:
            reglas.cancelar(con, ident)
        return {"hecho": True, "mensaje": "Pedido %s: operación «%s» aplicada." % (ident, operacion), "regla": None}
    except reglas.ReglaIncumplida as error:
        return {"hecho": False, "mensaje": "Rechazado. %s." % error.mensaje, "regla": error.regla}
    finally:
        con.close()


def dia_dos(activar):
    """Cambia en app/reglas.py la ventana de cliente activo: 90 ↔ 60 días."""
    dias = 60 if activar else 90
    with open(REGLAS, encoding="utf-8", newline="") as f:
        texto = f.read()
    texto = re.sub(r"DIAS_CLIENTE_ACTIVO = \d+", "DIAS_CLIENTE_ACTIVO = %d" % dias, texto)
    texto = re.sub(r"date\(:fecha, '-\d+ days'\)", "date(:fecha, '-%d days')" % dias, texto)
    with open(REGLAS, "w", encoding="utf-8", newline="") as f:
        f.write(texto)
    if sesion["tienda"]:  # la tienda solo lee sus reglas al arrancar
        sesion["tienda"].terminate()
        sesion["tienda"].wait()
        arrancar_tienda()


# ------------------------------------------------------------------ HTTP
class Panel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, dato, codigo=200, tipo="application/json; charset=utf-8"):
        cuerpo = dato if isinstance(dato, bytes) else json.dumps(dato, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def es_local(self):
        """Otra web abierta en el navegador no puede lanzar órdenes aquí."""
        origen = self.headers.get("Origin")
        return ((self.headers.get("Host") or "").split(":")[0] in ("localhost", "127.0.0.1")
                and (not origen or urlparse(origen).hostname in ("localhost", "127.0.0.1")))

    def do_GET(self):
        if not self.es_local():
            return self.responder({"error": "Solo local"}, 403)
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                return self.responder((RAIZ / "panel" / "index.html").read_bytes(), tipo="text/html; charset=utf-8")
            if url.path == "/favicon.ico":
                return self.responder(b"", tipo="image/x-icon")
            if url.path == "/api/estado":
                return self.responder(estado())
            if url.path == "/api/trabajo":
                t = trabajos.get(q.get("id"))
                if not t:
                    return self.responder({"error": "No existe"}, 404)
                fin = t["fin"]  # se mira antes que las líneas para no perder las últimas
                return self.responder({"lineas": t["lineas"][int(q.get("desde", 0)):], "fin": fin, "codigo": t["codigo"],
                                       "seg": t.get("seg") or round(time.time() - t["inicio"], 1), "registro": t.get("registro")})
            if url.path == "/api/escalera":
                return self.responder(escalera())
            if url.path == "/api/pedido":
                return self.responder(pedido(int(q.get("id", 1042))))
            if url.path == "/api/peticiones":
                return self.responder(PETICIONES)
            if url.path == "/api/herramientas":
                return self.responder({k: [f.mcp for f in v] for k, v in HERRAMIENTAS.items()})
            if url.path == "/api/grabadas":  # las del repositorio; las tuyas empiezan por la fecha
                return self.responder([normalizar(leer_json(f), f.stem) for f in sorted(EJECUCIONES.glob("[!2]*.json"))])
            if url.path == "/api/fichero":
                if q.get("ruta") not in FICHEROS:
                    return self.responder({"error": "Fichero no permitido"}, 403)
                ruta = RAIZ / q["ruta"]
                return self.responder({"texto": ruta.read_text(encoding="utf-8") if ruta.exists() else None})
            if url.path == "/api/ontologia":
                return self.responder({"borrador": leer_json(BORRADOR), "ontologia": leer_json(ONTOLOGIA)})
            return self.responder({"error": "No encontrado"}, 404)
        except Exception as error:
            return self.responder({"error": str(error)}, 500)

    def do_POST(self):
        if not self.es_local():
            return self.responder({"error": "Solo local"}, 403)
        ruta = urlparse(self.path).path
        try:
            a = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8") or "{}")
            if ruta == "/api/ejecutar":
                t = lanzar(a.get("orden"), a.get("args"))
                return self.responder({"id": t["id"], "cmd": t["cmd"]})
            if ruta == "/api/herramienta":
                return self.responder(herramienta(a.get("servidor"), a.get("nombre"), a.get("argumentos")))
            if ruta == "/api/guion":
                r = ejecutar_guion(a.get("peticion"), a.get("modo"), herramienta)
                if not r.get("fallo"):
                    apuntar(a["peticion"], a["modo"], r["respuesta"], "guion", len(r["pasos"]))
                return self.responder(r)
            if ruta == "/api/tienda":
                return self.responder(operar_tienda(a.get("op"), int(a.get("id") or 0), str(a.get("motivo") or "").strip()))
            if ruta == "/api/parar":
                parar(a.get("id"))
            elif ruta == "/api/reiniciar":
                reiniciar_bd()
            elif ruta == "/api/borrador_incluido":
                shutil.copy(str(INCLUIDO), str(BORRADOR))
            elif ruta == "/api/descertificar":
                if ONTOLOGIA.exists():
                    ONTOLOGIA.unlink()
            elif ruta == "/api/dia_dos":
                dia_dos(bool(a.get("activar")))
            else:
                return self.responder({"error": "No encontrado"}, 404)
            return self.responder({"ok": True})
        except Exception as error:
            return self.responder({"error": str(error)}, 500)


def arrancar_tienda():
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", PUERTO_TIENDA)) == 0:
            return  # ya estaba en marcha
    sesion["tienda"] = subprocess.Popen([PY, str(RAIZ / "app" / "servidor.py")], cwd=str(RAIZ),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    analizador = argparse.ArgumentParser()
    analizador.add_argument("--puerto", type=int, default=8770)
    analizador.add_argument("--no-abrir", action="store_true", help="No abrir el navegador")
    opciones = analizador.parse_args()
    if not BD.exists():
        reiniciar_bd()
    servidor = ThreadingHTTPServer(("127.0.0.1", opciones.puerto), Panel)
    arrancar_tienda()
    direccion = "http://localhost:%d" % opciones.puerto
    print("Panel del laboratorio: %s\nLa tienda:             http://localhost:%d\nCtrl+C para parar." % (direccion, PUERTO_TIENDA), flush=True)
    if not opciones.no_abrir:
        threading.Timer(0.8, lambda: webbrowser.open(direccion)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if sesion["tienda"]:
            sesion["tienda"].terminate()
