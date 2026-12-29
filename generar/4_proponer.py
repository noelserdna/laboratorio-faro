"""Paso 4 · Proponer: un modelo de lenguaje une las tres evidencias.

Es el único paso que usa un modelo. Le pasa las instrucciones de
generar/4_prompt.md y las tres evidencias, sin herramientas ni acceso a
ficheros, y guarda lo que devuelve en ontologia/borrador.json.

Necesita Claude Code instalado (el comando `claude`). Cada ejecución puede dar
un borrador algo distinto: por eso después vienen la validación y la persona.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EVIDENCIAS = RAIZ / "generar" / "evidencias"
SALIDA = RAIZ / "ontologia" / "borrador.json"


def montar_prompt():
    partes = [(RAIZ / "generar" / "4_prompt.md").read_text()]
    for nombre in ("esquema", "codigo", "requisitos"):
        fichero = EVIDENCIAS / (nombre + ".json")
        if not fichero.exists():
            sys.exit("Falta %s. Ejecuta antes los pasos 1, 2 y 3." % fichero.relative_to(RAIZ))
        partes.append("===== %s =====\n%s" % (nombre.upper(), fichero.read_text()))
    return "\n\n".join(partes)


def extraer_json(texto):
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto.strip())
    return json.loads(texto[texto.index("{"): texto.rindex("}") + 1])


if __name__ == "__main__":
    prompt = montar_prompt()
    print("Enviando %d caracteres de instrucciones y evidencias al modelo…" % len(prompt))
    orden = [shutil.which("claude") or "claude", "-p", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
             "--output-format", "json"] + sys.argv[1:]
    with tempfile.TemporaryDirectory() as vacio:  # carpeta vacía: el modelo no ve el proyecto
        proceso = subprocess.run(orden, input=prompt, capture_output=True, text=True, cwd=vacio)
    if proceso.returncode != 0:
        sys.exit("El modelo no respondió:\n" + (proceso.stderr or proceso.stdout)[-2000:])
    respuesta = json.loads(proceso.stdout)
    borrador = extraer_json(respuesta["result"])
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(borrador, ensure_ascii=False, indent=1))
    print("Borrador guardado en", SALIDA.relative_to(RAIZ))
    for clave in ("clases", "relaciones", "terminos", "acciones", "conflictos", "preguntas_abiertas"):
        print("  %-18s %d" % (clave, len(borrador.get(clave, []))))
    coste = respuesta.get("total_cost_usd")
    if coste is not None:
        print("  coste aproximado   %.2f USD" % coste)
