"""MCP con ontología: el agente no ve tablas, ve el negocio.

No hay ninguna herramienta de SQL. El agente busca un término, lee su
definición certificada, pide su cifra, consulta objetos por su clase y ejecuta
acciones que comprueban las reglas antes de escribir. Cada acción, aplicada o
rechazada, queda apuntada en ontologia/auditoria.jsonl.
"""
import json
import os
import sqlite3
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "mcp"))
sys.path.insert(0, str(RAIZ / "ontologia"))
from mcp_mini import herramienta, servir  # noqa: E402
from motor import Ontologia, Rechazo  # noqa: E402

BD = os.environ.get("FARO_BD") or str(RAIZ / "datos" / "faro.db")
FICHERO = os.environ.get("FARO_ONTOLOGIA") or str(RAIZ / "ontologia" / "ontologia.json")
AUDITORIA = RAIZ / "ontologia" / "auditoria.jsonl"


def onto():
    return Ontologia.cargar(FICHERO)  # se relee en cada llamada: si se recertifica, se nota al momento


def plano(texto):
    sin_tildes = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")


def certificada(pieza):
    if not pieza.get("certificado"):
        raise ValueError("«%s» es un borrador sin certificar y no se puede usar" % pieza["id"])


def apuntar(registro):
    registro["cuando"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with AUDITORIA.open("a") as fichero:
        fichero.write(json.dumps(registro, ensure_ascii=False) + "\n")


@herramienta("resumen", "Enseña qué hay en la ontología de Librería Faro: clases, relaciones, términos de negocio y acciones.")
def resumen():
    o = onto()
    return {
        "clases": [{"id": c["id"], "subclase_de": c.get("subclase_de"), "descripcion": c["descripcion"]} for c in o.datos["clases"]],
        "relaciones": ["%s —%s→ %s" % (r["dominio"], r["id"], r["rango"]) for r in o.datos["relaciones"]],
        "terminos": [{"id": t["id"], "nombre": t["nombre"], "sinonimos": t.get("sinonimos", []),
                      "certificado": bool(t.get("certificado"))} for t in o.datos["terminos"]],
        "acciones": [{"id": a["id"], "clase": a["clase"], "descripcion": a["descripcion"],
                      "certificado": bool(a.get("certificado"))} for a in o.datos["acciones"]],
    }


@herramienta(
    "buscar",
    "Busca una palabra del negocio (o un sinónimo) entre los términos, clases y acciones de la ontología.",
    {"texto": {"type": "string", "description": "Por ejemplo: facturación, cliente activo, devolver"}},
    ["texto"],
)
def buscar(texto):
    o, aguja, hallazgos = onto(), plano(texto), []
    for tipo, piezas in (("termino", o.datos["terminos"]), ("clase", o.datos["clases"]), ("accion", o.datos["acciones"])):
        for pieza in piezas:
            pajar = " ".join([pieza["id"], pieza.get("nombre", ""), pieza.get("descripcion", ""),
                              pieza.get("definicion", "")] + pieza.get("sinonimos", []))
            if aguja in plano(pajar) or any(palabra in plano(pajar) for palabra in aguja.split() if len(palabra) > 3):
                hallazgos.append({"tipo": tipo, "id": pieza["id"],
                                  "resumen": pieza.get("definicion") or pieza.get("descripcion")})
    return hallazgos or "Nada con ese nombre. Usa «resumen» para ver todo lo que hay."


@herramienta(
    "ver",
    "Devuelve la ficha completa de un término, una clase o una acción: definición, reglas, de dónde sale y quién la certificó.",
    {"id": {"type": "string", "description": "El id tal como aparece en «resumen» o «buscar»"}},
    ["id"],
)
def ver(id):
    o = onto()
    if id in o.terminos:
        return o.terminos[id]
    if id in o.acciones:
        return o.acciones[id]
    if id in o.clases:
        resuelta = o.resolver(id)
        return {
            "clase": o.clases[id], "hereda_de": [c["id"] for c in o.linaje(id)[:-1]],
            "propiedades": list(resuelta["propiedades"].values()),
            "relaciones": [{"id": r["id"], "hacia": r["rango"], "descripcion": r.get("descripcion")} for r in resuelta["relaciones"]],
            "acciones": [a["id"] for a in o.datos["acciones"] if a["clase"] in {c["id"] for c in o.linaje(id)}],
        }
    raise ValueError("No hay nada con el id %s" % id)


@herramienta(
    "calcular",
    "Calcula un término de negocio certificado (una cifra) con su definición oficial. Devuelve el valor, la unidad, el SQL usado y las fuentes.",
    {"termino": {"type": "string"},
     "parametros": {"type": "object", "description": "Los que pida el término; míralos con «ver»."}},
    ["termino"],
)
def calcular(termino, parametros=None):
    o = onto()
    if termino not in o.terminos:
        raise ValueError("No existe el término %s. Prueba con «buscar»." % termino)
    certificada(o.terminos[termino])
    resultado = o.calcular(sqlite3.connect(BD), termino, parametros)
    resultado["certificado_por"] = o.terminos[termino].get("certificado_por")
    return resultado


@herramienta(
    "consultar",
    "Lista objetos de una clase (por ejemplo Pedido o Cliente) con sus propiedades ya traducidas al lenguaje del negocio.",
    {"clase": {"type": "string"},
     "filtros": {"type": "object", "description": "Propiedad y valor, por ejemplo {\"id\": 1042} o {\"estado\": \"ENTREGADO\"}"},
     "limite": {"type": "integer", "description": "Máximo de objetos (20 si no se indica)"}},
    ["clase"],
)
def consultar(clase, filtros=None, limite=20):
    o = onto()
    if clase not in o.clases:
        raise ValueError("No existe la clase %s" % clase)
    return o.consultar(sqlite3.connect(BD), clase, filtros, min(int(limite), 100))


@herramienta(
    "ejecutar_accion",
    "Ejecuta una acción de negocio sobre un objeto. Antes comprueba sus reglas: si alguna no se cumple, no cambia nada y explica cuál.",
    {"accion": {"type": "string"},
     "id": {"type": "integer", "description": "La clave del objeto, por ejemplo el número de pedido"},
     "parametros": {"type": "object", "description": "Los que pida la acción; míralos con «ver»."}},
    ["accion", "id"],
)
def ejecutar_accion(accion, id, parametros=None):
    o = onto()
    if accion not in o.acciones:
        raise ValueError("No existe la acción %s. Mira las disponibles con «resumen»." % accion)
    certificada(o.acciones[accion])
    try:
        resultado = o.ejecutar(sqlite3.connect(BD), accion, id, parametros)
        apuntar({"accion": accion, "id": id, "resultado": "aplicada"})
        return resultado
    except Rechazo as rechazo:
        regla = rechazo.precondicion
        apuntar({"accion": accion, "id": id, "resultado": "rechazada", "regla": regla.get("fuente")})
        return {"accion": accion, "id": id, "aplicada": False, "motivo": regla["mensaje"],
                "regla": regla.get("fuente"), "cambios": "ninguno"}


INSTRUCCIONES = (
    "Ontología de negocio de Librería Faro. Para cualquier cifra usa «buscar» y «calcular», "
    "que aplican la definición certificada. Para cambiar datos usa «ejecutar_accion». "
    "Los importes están en la unidad que indique cada respuesta."
)

if __name__ == "__main__":
    if not Path(FICHERO).exists():
        sys.exit("Falta ontologia/ontologia.json. Genera y certifica la ontología (pasos 1 a 6).")
    servir("faro-ontologia", [resumen, buscar, ver, calcular, consultar, ejecutar_accion], INSTRUCCIONES)
