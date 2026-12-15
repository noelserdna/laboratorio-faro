"""Paso 5 · Validar: poner a prueba el borrador antes de fiarse de él.

Comprueba tres cosas, sin ningún modelo:
  A. Que el borrador está bien formado y no cita nada que no exista.
  B. Que cada término da la misma cifra que el backend (generar/pruebas.json).
  C. Que cada acción acepta y rechaza los mismos pedidos que el backend, y que
     lo que escribe deja los datos coherentes.

    python3 generar/5_validar.py                 valida ontologia/borrador.json
    python3 generar/5_validar.py ontologia/ontologia.json
"""
import json
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "app"))
sys.path.insert(0, str(RAIZ / "ontologia"))
import reglas  # noqa: E402
from motor import Ontologia  # noqa: E402

EVIDENCIAS = RAIZ / "generar" / "evidencias"


def copia(origen):
    destino = sqlite3.connect(":memory:")
    origen.backup(destino)
    return destino


def foto(con, pedido_id):
    """Lo que importa de un pedido tras una acción (sin la hora exacta)."""
    estado = con.execute("SELECT estado FROM pedidos WHERE id = ?", (pedido_id,)).fetchone()[0]
    reembolsos = con.execute("SELECT importe FROM reembolsos WHERE pedido_id = ? ORDER BY id", (pedido_id,)).fetchall()
    return estado, reembolsos


def forma(datos, con):
    errores = []
    esquema = {t["tabla"]: {c["columna"] for c in t["columnas"]}
               for t in json.loads((EVIDENCIAS / "esquema.json").read_text())["tablas"]}
    codigo = json.loads((EVIDENCIAS / "codigo.json").read_text())
    requisitos = json.loads((EVIDENCIAS / "requisitos.json").read_text())
    simbolos = set(codigo["enumerados"]) | set(codigo["constantes"]) | set(codigo["consultas"])
    simbolos |= {f["funcion"] for f in codigo["funciones"]} | {"TRANSICIONES"}
    reglas_rn = {r["id"] for r in requisitos["reglas"]}
    glosario = {g["termino"] for g in requisitos["glosario"]}

    def fuente_valida(fuente):
        tipo, _, resto = fuente.partition(":")
        if tipo == "requisitos":
            return resto in reglas_rn or (resto.startswith("glosario:") and resto[9:] in glosario)
        if tipo == "codigo":
            return resto.split(":")[-1].split(".")[0] in simbolos
        if tipo == "esquema":
            tabla, _, columna = resto.partition(".")
            return tabla in esquema and (not columna or columna in esquema[tabla])
        return False

    def revisar_fuentes(pieza, fuentes):
        if not fuentes:
            errores.append("%s no cita ninguna fuente" % pieza)
        for fuente in fuentes or []:
            if not fuente_valida(fuente):
                errores.append("%s cita una fuente que no existe: %s" % (pieza, fuente))

    onto = Ontologia(datos)
    for clase in datos.get("clases", []):
        nombre = "Clase %s" % clase["id"]
        if clase.get("subclase_de") and clase["subclase_de"] not in onto.clases:
            errores.append("%s es subclase de %s, que no existe" % (nombre, clase["subclase_de"]))
            continue
        resuelta = onto.resolver(clase["id"])
        if resuelta["tabla"] not in esquema:
            errores.append("%s apunta a la tabla %s, que no existe" % (nombre, resuelta["tabla"]))
            continue
        for propiedad in clase.get("propiedades") or []:
            if propiedad["columna"] not in esquema[resuelta["tabla"]]:
                errores.append("%s.%s apunta a una columna que no existe" % (nombre, propiedad["id"]))
                continue
            if propiedad["tipo"] == "enumerado":
                guardados = {str(f[0]) for f in con.execute(
                    "SELECT DISTINCT %s FROM %s" % (propiedad["columna"], resuelta["tabla"]))}
                sin_nombre = guardados - set(propiedad.get("valores") or {})
                if sin_nombre:
                    errores.append("%s.%s no traduce los valores %s" % (nombre, propiedad["id"], sorted(sin_nombre)))
            if propiedad["tipo"] == "dinero" and not propiedad.get("unidad"):
                errores.append("%s.%s es dinero y no dice la unidad" % (nombre, propiedad["id"]))
            revisar_fuentes("%s.%s" % (nombre, propiedad["id"]), propiedad.get("fuentes"))
        try:
            onto.consultar(con, clase["id"], limite=1)
        except Exception as error:
            errores.append("%s no se puede consultar: %s" % (nombre, error))
        revisar_fuentes(nombre, clase.get("fuentes"))
    for relacion in datos.get("relaciones", []):
        nombre = "Relación %s" % relacion["id"]
        tabla, _, columna = relacion["columna"].partition(".")
        if relacion["dominio"] not in onto.clases or relacion["rango"] not in onto.clases:
            errores.append("%s une clases que no existen" % nombre)
        if columna not in esquema.get(tabla, ()):
            errores.append("%s usa %s, que no existe" % (nombre, relacion["columna"]))
        revisar_fuentes(nombre, relacion.get("fuentes"))
    for termino in datos.get("terminos", []):
        revisar_fuentes("Término %s" % termino["id"], termino.get("fuentes"))
    for accion in datos.get("acciones", []):
        revisar_fuentes("Acción %s" % accion["id"], accion.get("fuentes"))
        for precondicion in accion["precondiciones"]:
            revisar_fuentes("Acción %s, precondición %s" % (accion["id"], precondicion["id"]), [precondicion.get("fuente", "")])
    def llano(texto):
        sin_tildes = unicodedata.normalize("NFD", texto.lower())
        return "".join(c for c in sin_tildes if c.isalnum() and unicodedata.category(c) != "Mn")

    nombrados = {llano(c["id"]) for c in datos.get("clases", [])}
    nombrados |= {llano(t["nombre"]) for t in datos.get("terminos", [])} | {llano(t["id"]) for t in datos.get("terminos", [])}
    faltan = [g for g in glosario if llano(g) not in nombrados]
    return errores, faltan


def validar(ruta):
    datos = json.loads(Path(ruta).read_text())
    onto = Ontologia(datos)
    pruebas = json.loads((RAIZ / "generar" / "pruebas.json").read_text())
    base = sqlite3.connect(str(RAIZ / "datos" / "faro.db"))
    informe = {"fichero": str(Path(ruta).name), "bloqueos": 0}

    print("A. Forma y fuentes")
    errores, faltan = forma(datos, base)
    informe["forma"] = {"errores": errores, "glosario_sin_cubrir": faltan}
    print("   %d clases, %d relaciones, %d términos, %d acciones" % tuple(
        len(datos.get(k, [])) for k in ("clases", "relaciones", "terminos", "acciones")))
    for error in errores:
        print("   ✗", error)
    for termino in faltan:
        print("   ! El glosario define «%s» y el borrador no lo recoge" % termino)
    if not errores:
        print("   ✓ Todas las tablas, columnas y fuentes citadas existen")
    informe["bloqueos"] += len(errores)

    print("\nB. Términos: ¿misma cifra que el backend?")
    informe["terminos"] = []
    for prueba in pruebas["terminos"]:
        esperado = getattr(reglas, prueba["backend"])(base, *prueba["argumentos"])
        try:
            obtenido = onto.calcular(base, prueba["termino"], prueba["parametros"])["valor"]
        except Exception as error:
            obtenido = "error: %s" % error
        coincide = obtenido == esperado
        informe["terminos"].append(dict(prueba, backend_valor=esperado, ontologia_valor=obtenido, coincide=coincide))
        informe["bloqueos"] += 0 if coincide else 1
        print("   %s %-15s %-42s backend %-8s ontología %s" % (
            "✓" if coincide else "✗", prueba["termino"], json.dumps(prueba["parametros"]), esperado, obtenido))

    print("\nC. Acciones: ¿mismos pedidos aceptados y rechazados que el backend?")
    informe["acciones"] = []
    pedidos = base.execute("SELECT id, estado FROM pedidos ORDER BY id").fetchall()
    for prueba in pruebas["acciones"]:
        if prueba["accion"] not in onto.acciones:
            print("   ✗ %s no está en la ontología" % prueba["accion"])
            informe["bloqueos"] += 1
            continue
        iguales, distintos, incoherentes = 0, [], []
        for pedido_id, estado in pedidos:
            a, b = copia(base), copia(base)
            try:
                getattr(reglas, prueba["backend"])(a, pedido_id)
                backend_acepta = True
            except reglas.ReglaIncumplida:
                backend_acepta = False
            relleno = {p["nombre"]: "Prueba de validación" for p in onto.acciones[prueba["accion"]].get("parametros", [])}
            motivo = onto.comprobar(b, prueba["accion"], pedido_id, relleno)
            if motivo is None:
                onto.ejecutar(b, prueba["accion"], pedido_id, relleno)
                if reglas.integridad(b) or (backend_acepta and foto(a, pedido_id) != foto(b, pedido_id)):
                    incoherentes.append(pedido_id)
            if backend_acepta == (motivo is None):
                iguales += 1
            else:
                distintos.append({
                    "pedido": pedido_id, "estado": reglas.Estado(estado).name,
                    "backend": "acepta" if backend_acepta else "rechaza",
                    "ontologia": "acepta" if motivo is None else "rechaza (%s)" % motivo.get("fuente", ""),
                })
        informe["acciones"].append({"accion": prueba["accion"], "coinciden": iguales,
                                    "difieren": distintos, "dejan_datos_incoherentes": incoherentes})
        informe["bloqueos"] += len(incoherentes)
        print("   %-18s coinciden en %d de %d pedidos" % (prueba["accion"], iguales, len(pedidos)))
        grupos = Counter((d["estado"], d["backend"], d["ontologia"]) for d in distintos)
        for (estado, backend, ontologia), cuantos in grupos.items():
            print("     ! %d pedidos %s: el backend %s, la ontología %s" % (cuantos, estado, backend, ontologia))
        if incoherentes:
            print("     ✗ Al aplicarla deja datos incoherentes en los pedidos", incoherentes[:8])

    print("\nD. Lo que tiene que decidir una persona")
    for conflicto in datos.get("conflictos", []):
        print("   %s · %s  [%s]" % (conflicto["id"], conflicto["tema"], conflicto.get("decision") or "sin decidir"))
        print("       requisitos: %s" % conflicto["segun_requisitos"])
        print("       código:     %s" % conflicto["segun_codigo"])
    for pregunta in datos.get("preguntas_abiertas", []):
        print("   ? %s" % pregunta)
    pendientes = [t["id"] for t in datos.get("terminos", []) + datos.get("acciones", []) if not t.get("certificado")]
    print("   Sin certificar: %s" % (", ".join(pendientes) or "nada"))

    print("\nResultado: %s" % ("sin bloqueos, listo para certificar" if not informe["bloqueos"]
                                else "%d bloqueos; corrige el borrador y vuelve a validar" % informe["bloqueos"]))
    (RAIZ / "ontologia" / "validacion.json").write_text(json.dumps(informe, ensure_ascii=False, indent=1))
    return informe


if __name__ == "__main__":
    fichero = sys.argv[1] if len(sys.argv) > 1 else str(RAIZ / "ontologia" / "borrador.json")
    sys.exit(1 if validar(fichero)["bloqueos"] else 0)
