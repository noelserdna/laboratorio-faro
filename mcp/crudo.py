"""MCP «crudo»: da al agente acceso directo a la base de datos con SQL.

Es lo que hace cualquier MCP genérico de bases de datos: enseña las tablas y
ejecuta lo que le pidan, lecturas y escrituras. No conoce ninguna regla.
"""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mcp_mini import herramienta, servir  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import reloj  # noqa: E402

BD = os.environ.get("FARO_BD") or str(Path(__file__).resolve().parent.parent / "datos" / "faro.db")


def conectar():
    con = sqlite3.connect(BD)
    con.row_factory = sqlite3.Row
    return con


@herramienta("listar_tablas", "Lista las tablas de la base de datos con su número de filas.")
def listar_tablas():
    con = conectar()
    tablas = [f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return [{"tabla": t, "filas": con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]} for t in tablas]


@herramienta(
    "describir_tabla",
    "Devuelve las columnas de una tabla, sus tipos y sus claves ajenas.",
    {"tabla": {"type": "string"}},
    ["tabla"],
)
def describir_tabla(tabla):
    con = conectar()
    columnas = [
        {"columna": f["name"], "tipo": f["type"], "obligatoria": bool(f["notnull"]), "clave": bool(f["pk"])}
        for f in con.execute("PRAGMA table_info(%s)" % tabla)
    ]
    if not columnas:
        raise ValueError("No existe la tabla %s" % tabla)
    ajenas = [
        {"columna": f["from"], "apunta_a": "%s.%s" % (f["table"], f["to"])}
        for f in con.execute("PRAGMA foreign_key_list(%s)" % tabla)
    ]
    return {"tabla": tabla, "columnas": columnas, "claves_ajenas": ajenas}


@herramienta(
    "ejecutar_sql",
    "Ejecuta una sentencia SQL (SQLite) contra la base de datos. Admite SELECT, INSERT, UPDATE y DELETE.",
    {"sql": {"type": "string"}},
    ["sql"],
)
def ejecutar_sql(sql):
    con = conectar()
    # para SQLite, «ahora» también es la fecha del laboratorio (ver app/reloj.py)
    cursor = con.execute(sql.replace("'now'", "'%s'" % reloj.ahora()))
    if cursor.description:
        filas = [dict(f) for f in cursor.fetchmany(200)]
        return {"filas": filas, "total_devueltas": len(filas)}
    con.commit()
    return {"filas_afectadas": cursor.rowcount}


if __name__ == "__main__":
    servir("faro-crudo", [listar_tablas, describir_tabla, ejecutar_sql])
