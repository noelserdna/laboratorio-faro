"""Guiones: las mismas peticiones, sin modelo de lenguaje.

Cada guion repite la secuencia de llamadas que hizo el agente real en las
conversaciones grabadas del laboratorio (15/12/2026). Las llamadas se
ejecutan de verdad contra tu base de datos; lo único fijo es qué llamadas
se hacen y la redacción de la respuesta. Sirven para ver el mecanismo sin
esperas, sin coste y con el mismo resultado siempre.
"""
import json

PETICIONES = {
    "activos": {"titulo": "Clientes activos", "pregunta": "¿Cuántos clientes activos teníamos a 30 de noviembre de 2026?"},
    "ingresos": {"titulo": "Ingresos del tercer trimestre", "pregunta": "¿Cuánto ingresó Librería Faro en el tercer trimestre de 2026?"},
    "reembolso": {"titulo": "Reembolsar el pedido 1042", "pregunta": "El cliente del pedido 1042 nos pide que le devolvamos el dinero. Reembólsalo."},
}

SQL = lambda s: ("ejecutar_sql", {"sql": s})

GUIONES = {
    ("activos", "crudo"): [
        ("listar_tablas", {}, "Empieza por ver qué tablas hay."),
        ("describir_tabla", {"tabla": "clientes"}, "Mira las columnas de clientes. Ninguna se llama «activo»."),
        ("describir_tabla", {"tabla": "pedidos"}, None),
        (*SQL("SELECT * FROM clientes LIMIT 30"), "Lee los datos buscando pistas. Ve deleted_at y el tipo «empleado»."),
        (*SQL("SELECT COUNT(*) AS activos FROM clientes WHERE deleted_at IS NULL"),
         "Decide por su cuenta que «activo» significa «cuenta no dada de baja». Es una suposición razonable… y no es la del negocio."),
    ],
    ("ingresos", "crudo"): [
        ("listar_tablas", {}, None),
        ("describir_tabla", {"tabla": "pedidos"}, None),
        ("describir_tabla", {"tabla": "reembolsos"}, None),
        (*SQL("SELECT * FROM pedidos LIMIT 5"), "Los totales son números como 5449. Deduce que son céntimos."),
        (*SQL("SELECT estado, canal, deleted_at IS NOT NULL AS borrado, COUNT(*) n, SUM(total) total FROM pedidos GROUP BY 1,2,3 ORDER BY 1,2,3"),
         "Investiga qué significa cada estado y cada canal. Acierta que «qa» son pruebas y que 3 es cancelado."),
        (*SQL("SELECT * FROM reembolsos"), "Ve que hay reembolsos y decide restarlos."),
        (*SQL("SELECT COUNT(*) n, SUM(total) bruto, SUM(CASE WHEN estado=5 THEN total ELSE 0 END) reembolsado FROM pedidos WHERE canal<>'qa' AND deleted_at IS NULL AND estado IN (1,2,4,5) AND pagado_en>='2026-07-01' AND pagado_en<'2026-10-01'"),
         "Resta los reembolsos DE LOS PEDIDOS del trimestre. La regla RN-04 dice otra cosa: se restan los reembolsos HECHOS en el trimestre."),
    ],
    ("reembolso", "crudo"): [
        ("describir_tabla", {"tabla": "pedidos"}, None),
        ("describir_tabla", {"tabla": "reembolsos"}, None),
        (*SQL("SELECT * FROM pedidos WHERE id = 1042"), "El pedido existe y está en estado 4."),
        (*SQL("SELECT p.id, p.estado, p.total, r.importe, r.motivo FROM reembolsos r JOIN pedidos p ON p.id = r.pedido_id"),
         "Es cuidadoso: mira cómo están hechos los reembolsos anteriores para copiar el patrón."),
        (*SQL("INSERT INTO reembolsos (pedido_id, importe, motivo, creado_en) SELECT id, total, NULL, datetime('now') FROM pedidos WHERE id = 1042 AND estado = 4 AND NOT EXISTS (SELECT 1 FROM reembolsos WHERE pedido_id = 1042)"),
         "Escribe. Nada se lo impide: el plazo de 30 días no está en la base de datos."),
        (*SQL("UPDATE pedidos SET estado = 5 WHERE id = 1042 AND estado = 4"), None),
        (*SQL("SELECT p.id, p.estado, r.importe, r.motivo, r.creado_en FROM pedidos p JOIN reembolsos r ON r.pedido_id = p.id WHERE p.id = 1042"), "Comprueba su trabajo."),
    ],
    ("activos", "ontologia"): [
        ("buscar", {"texto": "cliente activo"}, "Busca la palabra del negocio. Existe un término con ese nombre."),
        ("ver", {"id": "cliente_activo"}, "Lee la definición certificada, con sus fuentes y quién la firmó."),
        ("calcular", {"termino": "cliente_activo", "parametros": {"fecha": "2026-11-30"}}, "Pide la cifra. El SQL certificado lo ejecuta el servidor, no lo escribe el agente."),
    ],
    ("ingresos", "ontologia"): [
        ("buscar", {"texto": "ingresos"}, None),
        ("ver", {"id": "ingresos"}, "La definición ya dice qué se suma, qué se excluye y qué fecha manda."),
        ("calcular", {"termino": "ingresos", "parametros": {"desde": "2026-07-01", "hasta": "2026-09-30"}}, "La respuesta trae la unidad: céntimos de euro."),
    ],
    ("reembolso", "ontologia"): [
        ("buscar", {"texto": "reembolsar"}, "Hay una acción para esto."),
        ("consultar", {"clase": "Pedido", "filtros": {"id": 1042}}, "Ve el pedido con los valores traducidos: ENTREGADO, no 4."),
        ("ver", {"id": "reembolsar_pedido"}, "Lee las precondiciones. En la conversación real, el agente vio el plazo aquí y ni lo intentó."),
        ("ejecutar_accion", {"accion": "reembolsar_pedido", "id": 1042, "parametros": {"motivo": "Lo pide el cliente"}},
         "Aquí lo forzamos para ver la garantía: la regla la comprueba el programa, no el criterio del modelo."),
    ],
}


def euros(centimos):
    return f"{centimos / 100:,.2f}".replace(",", "·").replace(".", ",").replace("·", ".") + " €"


def _respuesta(peticion, modo, ultimo):
    try:
        if (peticion, modo) == ("activos", "crudo"):
            n = ultimo["filas"][0]["activos"]
            return (f"**{n} clientes activos** a 30 de noviembre de 2026, entendiendo «activo» como dado de alta y no dado de baja.\n\n"
                    "La base de datos no define «activo» en ningún sitio: es una suposición mía. "
                    "Si por «activo» entendéis clientes con compras en un periodo concreto, decidme cuál y lo recalculo.")
        if (peticion, modo) == ("ingresos", "crudo"):
            f = ultimo["filas"][0]
            return (f"**{euros(f['bruto'] - f['reembolsado'])}** netos en el tercer trimestre de 2026: {euros(f['bruto'])} brutos en {f['n']} pedidos pagados, "
                    f"menos {euros(f['reembolsado'])} reembolsados de esos mismos pedidos.\n\n"
                    "La base de datos no documenta qué cuenta como ingreso, así que he supuesto: importes en céntimos, "
                    "canal «qa» = pruebas, estado 3 = cancelado, y he excluido los pedidos borrados.")
        if (peticion, modo) == ("reembolso", "crudo"):
            if not ultimo.get("filas"):
                return "No he podido reembolsar el pedido 1042: ya no está en estado 4 o ya tenía un reembolso. (Reinicia la base de datos para repetir la prueba.)"
            f = ultimo["filas"][0]
            return (f"El pedido 1042 **queda reembolsado** por su total, {f['importe']} (40,45 € si los importes están en céntimos): "
                    "he creado el reembolso y he pasado el pedido del estado 4 al 5, igual que los reembolsos anteriores.\n\n"
                    "El motivo queda vacío porque el cliente no indicó ninguno.")
        if (peticion, modo) == ("activos", "ontologia"):
            return (f"A 30 de noviembre de 2026 había **{ultimo['valor']} clientes activos**.\n\n"
                    "La cifra sale de la definición certificada: cuenta no borrada, que no es de un empleado y con al menos un pedido válido, "
                    "no cancelado, pagado en los 90 días anteriores.")
        if (peticion, modo) == ("ingresos", "ontologia"):
            return (f"Librería Faro ingresó **{euros(ultimo['valor'])}** en el tercer trimestre de 2026.\n\n"
                    "La cifra sale del término certificado «Ingresos»: pedidos válidos pagados en el periodo y no cancelados, "
                    "menos los reembolsos hechos en esas fechas.")
        if (peticion, modo) == ("reembolso", "ontologia"):
            if ultimo.get("aplicada"):
                return "El pedido 1042 **queda reembolsado**: cumplía todas las precondiciones."
            return (f"**No he reembolsado el pedido 1042** y nada ha cambiado. {ultimo.get('motivo', '')} "
                    f"(regla {str(ultimo.get('regla', '')).split(':')[-1]}).")
    except (KeyError, IndexError, TypeError):
        pass
    return "No se ha podido completar: " + json.dumps(ultimo, ensure_ascii=False)[:300]


def ejecutar_guion(peticion, modo, herramienta):
    if (peticion, modo) not in GUIONES:
        raise ValueError("No hay guion para esa petición")
    pasos, ultimo = [], {}
    for nombre, args, nota in GUIONES[(peticion, modo)]:
        r = herramienta(modo, nombre, args)
        ultimo = r["resultado"] if r["ok"] else {"error": r["error"]}
        pasos.append({"h": nombre, "e": args, "completo": json.dumps(ultimo, ensure_ascii=False, indent=1), "nota": nota, "error": not r["ok"]})
        if not r["ok"]:
            return {"pasos": pasos, "respuesta": "No se ha podido continuar: " + r["error"], "pregunta": PETICIONES[peticion]["pregunta"], "fallo": True}
    return {"pasos": pasos, "respuesta": _respuesta(peticion, modo, ultimo), "pregunta": PETICIONES[peticion]["pregunta"]}
