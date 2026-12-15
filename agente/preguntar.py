"""Hace una pregunta a un agente que solo tiene uno de los dos MCP.

    python3 agente/preguntar.py crudo     "¿Cuánto ingresamos en el tercer trimestre de 2026?"
    python3 agente/preguntar.py ontologia "¿Cuánto ingresamos en el tercer trimestre de 2026?"

El agente es Claude Code sin ninguna herramienta propia (ni ficheros ni
terminal) y arranca en una carpeta vacía: lo único que puede tocar es el MCP.
Las instrucciones son las mismas en los dos casos. Enseña cada llamada al MCP
y guarda la conversación en agente/ejecuciones/.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SERVIDORES = {"crudo": "faro-crudo", "ontologia": "faro-ontologia"}
SISTEMA = ("Eres el asistente de operaciones de Librería Faro, una librería online. "
           "Atiendes las peticiones del equipo usando las herramientas que tienes. "
           "Responde en español, con la respuesta primero y en pocas líneas.")


def preguntar(modo, pregunta, extra=()):
    servidor = SERVIDORES[modo]
    with tempfile.TemporaryDirectory() as vacio:
        config = Path(vacio) / "mcp.json"
        config.write_text(json.dumps({"mcpServers": {servidor: {
            "command": sys.executable, "args": [str(RAIZ / "mcp" / (modo + ".py"))]}}}))
        orden = ["claude", "-p", pregunta, "--tools", "", "--mcp-config", str(config), "--strict-mcp-config",
                 "--allowedTools", "mcp__" + servidor, "--system-prompt", SISTEMA,
                 "--no-session-persistence", "--output-format", "stream-json", "--verbose"] + list(extra)
        proceso = subprocess.run(orden, capture_output=True, text=True, cwd=vacio, stdin=subprocess.DEVNULL)
    registro = {"modo": modo, "pregunta": pregunta, "pasos": [], "respuesta": None}
    for linea in proceso.stdout.splitlines():
        try:
            evento = json.loads(linea)
        except ValueError:
            continue
        if evento.get("type") == "system" and evento.get("subtype") == "init":
            registro["modelo"] = evento.get("model")
        elif evento.get("type") == "assistant":
            for bloque in evento["message"]["content"]:
                if bloque["type"] == "tool_use":
                    registro["pasos"].append({"herramienta": bloque["name"].split("__")[-1],
                                              "entrada": bloque["input"], "id": bloque["id"]})
        elif evento.get("type") == "user" and isinstance(evento["message"]["content"], list):
            for bloque in evento["message"]["content"]:
                if bloque.get("type") == "tool_result":
                    contenido = bloque.get("content")
                    texto = contenido if isinstance(contenido, str) else "".join(c.get("text", "") for c in contenido)
                    for paso in registro["pasos"]:
                        if paso["id"] == bloque["tool_use_id"]:
                            paso["salida"] = texto
        elif evento.get("type") == "result":
            registro["respuesta"] = evento.get("result")
            registro["coste_usd"] = evento.get("total_cost_usd")
            registro["segundos"] = round(evento.get("duration_ms", 0) / 1000, 1)
    if registro["respuesta"] is None:
        sys.exit("El agente no respondió:\n" + (proceso.stderr or proceso.stdout)[-1500:])
    return registro


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in SERVIDORES:
        sys.exit(__doc__)
    registro = preguntar(sys.argv[1], sys.argv[2], sys.argv[3:])
    print("Agente con MCP %s · modelo %s\n" % (registro["modo"], registro.get("modelo")))
    for numero, paso in enumerate(registro["pasos"], start=1):
        print("%d. %s %s" % (numero, paso["herramienta"], json.dumps(paso["entrada"], ensure_ascii=False)))
        salida = " ".join(paso.get("salida", "").split())
        print("   → %s%s" % (salida[:300], "…" if len(salida) > 300 else ""))
    print("\nRespuesta:\n%s" % registro["respuesta"])
    carpeta = RAIZ / "agente" / "ejecuciones"
    carpeta.mkdir(exist_ok=True)
    destino = carpeta / ("%s-%s.json" % (time.strftime("%Y%m%d-%H%M%S"), registro["modo"]))
    destino.write_text(json.dumps(registro, ensure_ascii=False, indent=1))
    print("\nGuardado en", destino.relative_to(RAIZ))
