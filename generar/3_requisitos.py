"""Paso 3 · Leer los requisitos: el vocabulario y las reglas, con su número.

Unos requisitos bien escritos ya tienen forma: un glosario en tabla y reglas
numeradas (RN-01, RN-02…). Este paso solo los separa en piezas para poder
citarlas. Escribe generar/evidencias/requisitos.json.
"""
import json
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "generar" / "evidencias" / "requisitos.json"


def leer():
    texto = (RAIZ / "requisitos.md").read_text()
    glosario = []
    for linea in texto.splitlines():
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if linea.startswith("|") and len(celdas) == 3 and celdas[0] not in ("Término", "---"):
            glosario.append({
                "termino": celdas[0],
                "sinonimos": [s.strip() for s in celdas[1].split(",") if s.strip()],
                "definicion": celdas[2],
            })
    reglas = []
    for bloque in re.split(r"^### ", texto, flags=re.M)[1:]:
        cabecera, _, cuerpo = bloque.partition("\n")
        codigo, _, titulo = cabecera.partition(" · ")
        reglas.append({"id": codigo.strip(), "titulo": titulo.strip(), "texto": cuerpo.strip()})
    return {"fichero": "requisitos.md", "glosario": glosario, "reglas": reglas}


if __name__ == "__main__":
    resultado = leer()
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
    print("Glosario (%d términos):" % len(resultado["glosario"]))
    for g in resultado["glosario"]:
        print("  %-16s sinónimos: %s" % (g["termino"], ", ".join(g["sinonimos"])))
    print("Reglas (%d):" % len(resultado["reglas"]))
    for r in resultado["reglas"]:
        print("  %s  %s" % (r["id"], r["titulo"]))
    print("\nGuardado en", SALIDA.relative_to(RAIZ))
