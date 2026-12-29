"""Paso 6 · Certificar: una persona firma el borrador y decide los conflictos.

    python3 generar/6_certificar.py --por "Tu nombre" --decision C-1="Manda el requisito"

No certifica si la validación tiene bloqueos o si queda algún conflicto sin
decidir. Escribe ontologia/ontologia.json, que es lo que sirve el MCP.
"""
import argparse
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "app"))
import reloj  # noqa: E402

ONTO = RAIZ / "ontologia"

if __name__ == "__main__":
    analizador = argparse.ArgumentParser()
    analizador.add_argument("--por", required=True, help="Quién certifica")
    analizador.add_argument("--decision", action="append", default=[], metavar="C-1=texto")
    opciones = analizador.parse_args()

    validacion = ONTO / "validacion.json"
    if not validacion.exists() or json.loads(validacion.read_text())["fichero"] != "borrador.json":
        sys.exit("Valida antes el borrador: python3 generar/5_validar.py")
    if json.loads(validacion.read_text())["bloqueos"]:
        sys.exit("La validación tiene bloqueos. No se certifica un borrador que falla sus pruebas.")

    datos = json.loads((ONTO / "borrador.json").read_text())
    decisiones = dict(d.split("=", 1) for d in opciones.decision)
    for conflicto in datos.get("conflictos", []):
        conflicto["decision"] = decisiones.get(conflicto["id"], conflicto.get("decision"))
    sin_decidir = [c for c in datos.get("conflictos", []) if not c["decision"]]
    if sin_decidir:
        print("Quedan conflictos sin decidir. Añade una opción --decision por cada uno:")
        for c in sin_decidir:
            print('  --decision %s="…"   (%s)' % (c["id"], c["tema"]))
        sys.exit(1)

    for pieza in datos.get("terminos", []) + datos.get("acciones", []):
        pieza.update({"certificado": True, "certificado_por": opciones.por, "certificado_el": reloj.hoy().isoformat()})
    datos["version"] = datos.get("version", 0) + 1
    (ONTO / "ontologia.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1))
    print("Certificada por %s: %d términos y %d acciones." % (
        opciones.por, len(datos.get("terminos", [])), len(datos.get("acciones", []))))
    for c in datos.get("conflictos", []):
        print("  %s → %s" % (c["id"], c["decision"]))
    print("Guardada en ontologia/ontologia.json")
