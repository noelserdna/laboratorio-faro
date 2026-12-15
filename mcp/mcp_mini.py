"""Un servidor MCP mínimo, sin dependencias.

MCP por dentro es JSON-RPC: el cliente (Claude Code) escribe una línea de JSON
por la entrada estándar y el servidor contesta con otra por la salida. Solo
hacen falta tres mensajes: initialize, tools/list y tools/call.
"""
import json
import sys


def herramienta(nombre, descripcion, parametros=None, obligatorios=None):
    """Decorador que apunta una función como herramienta del servidor."""

    def registrar(funcion):
        funcion.mcp = {
            "name": nombre,
            "description": descripcion,
            "inputSchema": {
                "type": "object",
                "properties": parametros or {},
                "required": obligatorios or [],
            },
        }
        return funcion

    return registrar


def _enviar(mensaje):
    sys.stdout.write(json.dumps(mensaje, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def servir(nombre, funciones, instrucciones=""):
    herramientas = {f.mcp["name"]: f for f in funciones}
    for linea in sys.stdin:
        linea = linea.strip()
        if not linea:
            continue
        mensaje = json.loads(linea)
        ident, metodo = mensaje.get("id"), mensaje.get("method")
        parametros = mensaje.get("params") or {}
        if ident is None:
            continue  # notificación: no se contesta
        if metodo == "initialize":
            resultado = {
                "protocolVersion": parametros.get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": nombre, "version": "1.0"},
                "instructions": instrucciones,
            }
        elif metodo == "ping":
            resultado = {}
        elif metodo == "tools/list":
            resultado = {"tools": [f.mcp for f in herramientas.values()]}
        elif metodo == "tools/call":
            funcion = herramientas.get(parametros.get("name"))
            try:
                if funcion is None:
                    raise ValueError("No existe la herramienta %s" % parametros.get("name"))
                salida = funcion(**(parametros.get("arguments") or {}))
                texto = salida if isinstance(salida, str) else json.dumps(salida, ensure_ascii=False, indent=1)
                resultado = {"content": [{"type": "text", "text": texto}], "isError": False}
            except Exception as error:  # el error vuelve al agente como texto
                resultado = {"content": [{"type": "text", "text": "Error: %s" % error}], "isError": True}
        else:
            _enviar({"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Método desconocido"}})
            continue
        _enviar({"jsonrpc": "2.0", "id": ident, "result": resultado})
