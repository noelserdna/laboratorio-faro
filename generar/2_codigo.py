"""Paso 2 · Leer el software: qué reglas hay escritas en el backend.

Analiza app/reglas.py sin ejecutarlo (con el módulo ast de Python) y saca los
enumerados, las constantes, la tabla de transiciones, las consultas SQL y las
reglas que cada función puede rechazar. Escribe generar/evidencias/codigo.json.
"""
import ast
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUENTE = RAIZ / "app" / "reglas.py"
SALIDA = RAIZ / "generar" / "evidencias" / "codigo.json"


def nombre_de(nodo):
    return nodo.attr if isinstance(nodo, ast.Attribute) else getattr(nodo, "id", None)


def leer():
    arbol = ast.parse(FUENTE.read_text())
    enumerados, constantes, consultas, transiciones, funciones = {}, {}, {}, {}, []
    for nodo in arbol.body:
        if isinstance(nodo, ast.ClassDef) and any(nombre_de(b) == "IntEnum" for b in nodo.bases):
            enumerados[nodo.name] = {
                str(a.value.value): a.targets[0].id for a in nodo.body if isinstance(a, ast.Assign)
            }
        elif isinstance(nodo, ast.Assign) and isinstance(nodo.targets[0], ast.Name):
            nombre, valor = nodo.targets[0].id, nodo.value
            if isinstance(valor, ast.Constant) and nombre.startswith("SQL_"):
                consultas[nombre] = {"linea": nodo.lineno, "sql": valor.value.strip()}
            elif isinstance(valor, ast.Constant):
                constantes[nombre] = {"linea": nodo.lineno, "valor": valor.value}
            elif isinstance(valor, ast.Dict) and nombre == "TRANSICIONES":
                for clave, destinos in zip(valor.keys, valor.values):
                    transiciones[nombre_de(clave)] = [nombre_de(d) for d in destinos.elts]
        elif isinstance(nodo, ast.FunctionDef) and not nodo.name.startswith("_"):
            rechazos = []
            for interior in ast.walk(nodo):
                if isinstance(interior, ast.Call) and nombre_de(interior.func) == "ReglaIncumplida":
                    regla, mensaje = interior.args[0], interior.args[1]
                    if isinstance(mensaje, ast.BinOp):
                        mensaje = mensaje.left
                    rechazos.append({"linea": interior.lineno, "regla": regla.value, "mensaje": mensaje.value})
            escrituras = [
                n.value for n in ast.walk(nodo)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and n.value.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            ]
            funciones.append({
                "funcion": nodo.name, "linea": nodo.lineno, "descripcion": ast.get_docstring(nodo),
                "parametros": [a.arg for a in nodo.args.args if a.arg != "con"],
                "rechaza_si": rechazos, "escribe": escrituras,
            })
    return {
        "fichero": "app/reglas.py", "enumerados": enumerados, "constantes": constantes,
        "transiciones": transiciones, "consultas": consultas, "funciones": funciones,
    }


if __name__ == "__main__":
    resultado = leer()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    for nombre, valores in resultado["enumerados"].items():
        print("Enumerado %s:" % nombre, ", ".join("%s=%s" % par for par in valores.items()))
    print("Constantes:", ", ".join("%s=%r" % (k, v["valor"]) for k, v in resultado["constantes"].items()))
    print("Transiciones permitidas por el código:")
    for origen, destinos in resultado["transiciones"].items():
        print("  %-12s → %s" % (origen, ", ".join(destinos) or "(final)"))
    print("Consultas con nombre:", ", ".join(resultado["consultas"]))
    print("Funciones:")
    for f in resultado["funciones"]:
        reglas = sorted({r["regla"] for r in f["rechaza_si"]})
        print("  %-18s %s" % (f["funcion"], ("puede rechazar por " + ", ".join(reglas)) if reglas else ""))
    print("\nGuardado en", SALIDA.relative_to(RAIZ))
