"""Paso 1 · Descubrir: qué dice la base de datos por sí sola.

Lee tablas, columnas y claves ajenas, y mira los valores de cada columna.
No interpreta nada: lo que no se puede saber mirando los datos lo apunta como
pregunta abierta. Escribe generar/evidencias/esquema.json.
"""
import json
import sqlite3
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "generar" / "evidencias" / "esquema.json"


def descubrir():
    con = sqlite3.connect(str(RAIZ / "datos" / "faro.db"))
    con.row_factory = sqlite3.Row
    tablas, preguntas = [], []
    nombres = [f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    for tabla in nombres:
        filas = con.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]
        ajenas = {f["from"]: "%s.%s" % (f["table"], f["to"]) for f in con.execute("PRAGMA foreign_key_list(%s)" % tabla)}
        columnas = []
        for col in con.execute("PRAGMA table_info(%s)" % tabla):
            nombre = col["name"]
            distintos, nulos, minimo, maximo = con.execute(
                "SELECT COUNT(DISTINCT {c}), SUM({c} IS NULL), MIN({c}), MAX({c}) FROM {t}".format(c=nombre, t=tabla)
            ).fetchone()
            info = {
                "columna": nombre, "tipo": col["type"], "clave": bool(col["pk"]),
                "apunta_a": ajenas.get(nombre), "valores_distintos": distintos, "nulos": nulos or 0,
                "minimo": minimo, "maximo": maximo,
            }
            if not col["pk"] and not ajenas.get(nombre) and distintos <= 8:
                info["valores"] = [
                    f[0] for f in con.execute("SELECT DISTINCT {c} FROM {t} ORDER BY 1".format(c=nombre, t=tabla))
                ]
            columnas.append(info)

            entero_suelto = col["type"] == "INTEGER" and not col["pk"] and not ajenas.get(nombre)
            if entero_suelto and "valores" in info and maximo <= 20:
                preguntas.append("%s.%s solo toma los valores %s. ¿Qué significa cada uno?" % (tabla, nombre, info["valores"]))
            elif entero_suelto and nombre != "cantidad":
                preguntas.append("%s.%s va de %s a %s. ¿En qué unidad está?" % (tabla, nombre, minimo, maximo))
            if nombre == "deleted_at":
                preguntas.append("%s.deleted_at tiene valor en %d filas. ¿Esas filas cuentan o no?" % (tabla, filas - (nulos or 0)))
            categorica = col["type"] == "TEXT" and "valores" in info and 1 < distintos and filas >= 3 * distintos
            if categorica and nombre != "deleted_at":
                preguntas.append("%s.%s toma los valores %s. ¿Alguno recibe un trato especial?" % (tabla, nombre, info["valores"]))
        fechas = [c["columna"] for c in columnas if c["columna"].endswith("_en")]
        if len(fechas) > 1:
            preguntas.append("%s tiene varias fechas (%s). ¿Cuál manda al asignar un periodo?" % (tabla, ", ".join(fechas)))
        tablas.append({"tabla": tabla, "filas": filas, "columnas": columnas})
    return {"tablas": tablas, "preguntas_abiertas": preguntas}


if __name__ == "__main__":
    resultado = descubrir()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    print("Tablas encontradas (candidatas a clase):")
    for t in resultado["tablas"]:
        enlaces = ["%s → %s" % (c["columna"], c["apunta_a"]) for c in t["columnas"] if c["apunta_a"]]
        print("  %-14s %4d filas   %s" % (t["tabla"], t["filas"], "; ".join(enlaces)))
    print("\nLo que el esquema no dice (%d preguntas abiertas):" % len(resultado["preguntas_abiertas"]))
    for p in resultado["preguntas_abiertas"]:
        print("  ?", p)
    print("\nGuardado en", SALIDA.relative_to(RAIZ))
