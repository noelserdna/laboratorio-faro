"""Motor de la ontología: convierte el JSON en consultas y comprobaciones.

La ontología es un fichero de datos. Este motor es el programa determinista
que la obedece: calcula un término con su SQL certificado y, antes de ejecutar
una acción, comprueba una por una sus precondiciones. Lo usan el validador
(generar/5_validar.py) y el servidor MCP (mcp/ontologia.py).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import reloj  # noqa: E402


class Rechazo(Exception):
    """Una acción no cumple una precondición."""

    def __init__(self, precondicion):
        super().__init__(precondicion["mensaje"])
        self.precondicion = precondicion


class Ontologia:
    def __init__(self, datos):
        self.datos = datos
        self.clases = {c["id"]: c for c in datos.get("clases", [])}
        self.terminos = {t["id"]: t for t in datos.get("terminos", [])}
        self.acciones = {a["id"]: a for a in datos.get("acciones", [])}

    @classmethod
    def cargar(cls, ruta):
        return cls(json.loads(Path(ruta).read_text()))

    # --- clases -----------------------------------------------------------
    def linaje(self, clase_id):
        """La clase y sus madres, de la más general a la más concreta."""
        cadena = []
        while clase_id:
            clase = self.clases[clase_id]
            cadena.insert(0, clase)
            clase_id = clase.get("subclase_de")
        return cadena

    def resolver(self, clase_id):
        """Tabla, clave, condiciones y propiedades, contando lo heredado."""
        cadena = self.linaje(clase_id)
        propiedades = {}
        for clase in cadena:
            for propiedad in clase.get("propiedades") or []:
                propiedades[propiedad["id"]] = propiedad
        ids = {c["id"] for c in cadena}
        return {
            "tabla": next(c["tabla"] for c in reversed(cadena) if c.get("tabla")),
            "clave": next(c["clave"] for c in reversed(cadena) if c.get("clave")),
            "condiciones": [c["condicion"] for c in cadena if c.get("condicion")],
            "propiedades": propiedades,
            "relaciones": [r for r in self.datos.get("relaciones", []) if r["dominio"] in ids],
        }

    def consultar(self, con, clase_id, filtros=None, limite=20):
        clase = self.resolver(clase_id)
        columnas = [clase["clave"]] + [p["columna"] for p in clase["propiedades"].values()]
        nombres = ["id"] + list(clase["propiedades"])
        for relacion in clase["relaciones"]:
            columnas.append(relacion["columna"].split(".")[-1])
            nombres.append(relacion["id"])
        donde, valores = ["(%s)" % c for c in clase["condiciones"]], []
        for clave, valor in (filtros or {}).items():
            if clave == "id":
                columna = clase["clave"]
            elif clave in clase["propiedades"]:
                propiedad = clase["propiedades"][clave]
                columna = propiedad["columna"]
                inverso = {v: k for k, v in (propiedad.get("valores") or {}).items()}
                valor = inverso.get(str(valor), valor)
            else:
                relacion = next((r for r in clase["relaciones"] if r["id"] == clave), None)
                if relacion is None:
                    raise ValueError("%s no tiene la propiedad %s" % (clase_id, clave))
                columna = relacion["columna"].split(".")[-1]
            donde.append("%s = ?" % columna)
            valores.append(valor)
        sql = "SELECT %s FROM %s" % (", ".join(columnas), clase["tabla"])
        if donde:
            sql += " WHERE " + " AND ".join(donde)
        sql += " LIMIT %d" % int(limite)
        filas = []
        for fila in con.execute(sql, valores):
            objeto = dict(zip(nombres, fila))
            for nombre, propiedad in clase["propiedades"].items():
                traduccion = propiedad.get("valores") or {}
                if str(objeto[nombre]) in traduccion:
                    objeto[nombre] = traduccion[str(objeto[nombre])]
            filas.append(objeto)
        unidades = {n: p["unidad"] for n, p in clase["propiedades"].items() if p.get("unidad")}
        return {"clase": clase_id, "objetos": filas, "unidades": unidades}

    # --- términos ---------------------------------------------------------
    def calcular(self, con, termino_id, parametros=None):
        termino = self.terminos[termino_id]
        faltan = [p["nombre"] for p in termino.get("parametros", []) if p["nombre"] not in (parametros or {})]
        if faltan:
            raise ValueError("Faltan parámetros: %s" % ", ".join(faltan))
        fila = con.execute(termino["sql"], parametros or {}).fetchone()
        return {
            "termino": termino["nombre"], "valor": fila[0], "unidad": termino.get("unidad"),
            "definicion": termino["definicion"], "sql": " ".join(termino["sql"].split()),
            "fuentes": termino.get("fuentes", []),
        }

    # --- acciones ---------------------------------------------------------
    @staticmethod
    def _contexto(objeto_id, parametros, hoy=None):
        contexto = {"motivo": ""}
        contexto.update(parametros or {})
        contexto.update({
            "id": objeto_id,
            "hoy": (hoy or reloj.hoy()).isoformat(),
            "ahora": reloj.ahora(),
        })
        return contexto

    def comprobar(self, con, accion_id, objeto_id, parametros=None, hoy=None):
        """Devuelve la primera precondición que no se cumple, o None."""
        contexto = self._contexto(objeto_id, parametros, hoy)
        for precondicion in self.acciones[accion_id]["precondiciones"]:
            fila = con.execute(precondicion["sql"], contexto).fetchone()
            if fila is None or not fila[0]:
                return precondicion
        return None

    def ejecutar(self, con, accion_id, objeto_id, parametros=None, hoy=None):
        faltan = [p["nombre"] for p in self.acciones[accion_id].get("parametros", [])
                  if p.get("obligatorio") and not (parametros or {}).get(p["nombre"])]
        if faltan:
            raise ValueError("La acción %s necesita: %s" % (accion_id, ", ".join(faltan)))
        incumplida = self.comprobar(con, accion_id, objeto_id, parametros, hoy)
        if incumplida:
            raise Rechazo(incumplida)
        contexto = self._contexto(objeto_id, parametros, hoy)
        with con:  # todos los efectos, o ninguno
            for efecto in self.acciones[accion_id]["efectos"]:
                con.execute(efecto, contexto)
        return {"accion": accion_id, "id": objeto_id, "aplicada": True}
