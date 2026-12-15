"""Reglas de negocio de Librería Faro.

Este módulo es el único sitio del software donde viven las reglas. La base de
datos no sabe nada de ellas: guarda números y fechas. Quien entra a la base de
datos sin pasar por aquí, se las salta.
"""
from datetime import date, datetime
from enum import IntEnum


class Estado(IntEnum):
    CREADO = 0
    PAGADO = 1
    ENVIADO = 2
    CANCELADO = 3
    ENTREGADO = 4
    REEMBOLSADO = 5


TRANSICIONES = {
    Estado.CREADO: [Estado.PAGADO, Estado.CANCELADO],
    Estado.PAGADO: [Estado.ENVIADO, Estado.CANCELADO],
    Estado.ENVIADO: [Estado.ENTREGADO, Estado.CANCELADO],
    Estado.ENTREGADO: [Estado.REEMBOLSADO],
    Estado.CANCELADO: [],
    Estado.REEMBOLSADO: [],
}

CENTIMOS_POR_EURO = 100
CANAL_PRUEBAS = "qa"
TIPO_EMPLEADO = "empleado"
DIAS_REEMBOLSO = 30
DIAS_CLIENTE_ACTIVO = 90

SQL_INGRESOS = """
SELECT
  COALESCE((SELECT SUM(p.total)
            FROM pedidos p
            WHERE p.deleted_at IS NULL AND p.canal <> 'qa'
              AND p.estado <> 3
              AND p.pagado_en IS NOT NULL
              AND date(p.pagado_en) BETWEEN :desde AND :hasta), 0)
  -
  COALESCE((SELECT SUM(r.importe)
            FROM reembolsos r JOIN pedidos p ON p.id = r.pedido_id
            WHERE p.deleted_at IS NULL AND p.canal <> 'qa'
              AND date(r.creado_en) BETWEEN :desde AND :hasta), 0)
  AS ingresos
"""

SQL_CLIENTES_ACTIVOS = """
SELECT COUNT(DISTINCT c.id) AS clientes_activos
FROM clientes c JOIN pedidos p ON p.cliente_id = c.id
WHERE c.deleted_at IS NULL AND c.tipo <> 'empleado'
  AND p.deleted_at IS NULL AND p.canal <> 'qa'
  AND p.estado <> 3
  AND p.pagado_en IS NOT NULL
  AND date(p.pagado_en) BETWEEN date(:fecha, '-90 days') AND :fecha
"""


class ReglaIncumplida(Exception):
    """Una acción choca con una regla de negocio."""

    def __init__(self, regla, mensaje):
        super().__init__(mensaje)
        self.regla = regla
        self.mensaje = mensaje


def ingresos(con, desde, hasta):
    """Ingresos en céntimos entre dos fechas AAAA-MM-DD, ambas incluidas."""
    return con.execute(SQL_INGRESOS, {"desde": desde, "hasta": hasta}).fetchone()[0]


def clientes_activos(con, fecha):
    """Número de clientes activos en la fecha AAAA-MM-DD."""
    return con.execute(SQL_CLIENTES_ACTIVOS, {"fecha": fecha}).fetchone()[0]


def _pedido(con, pedido_id):
    fila = con.execute(
        "SELECT id, estado, total, entregado_en FROM pedidos "
        "WHERE id = ? AND deleted_at IS NULL",
        (pedido_id,),
    ).fetchone()
    if fila is None:
        raise ReglaIncumplida("RN-03", "El pedido %s no existe" % pedido_id)
    return fila


def reembolsar(con, pedido_id, motivo="", hoy=None):
    hoy = hoy or date.today()
    _, estado, total, entregado_en = _pedido(con, pedido_id)
    if estado != Estado.ENTREGADO:
        raise ReglaIncumplida(
            "RN-06",
            "Solo se reembolsa un pedido ENTREGADO; este está %s" % Estado(estado).name,
        )
    dias = (hoy - datetime.strptime(entregado_en[:10], "%Y-%m-%d").date()).days
    if dias > DIAS_REEMBOLSO:
        raise ReglaIncumplida(
            "RN-06",
            "Han pasado %d días desde la entrega; el plazo es de %d" % (dias, DIAS_REEMBOLSO),
        )
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with con:
        con.execute(
            "INSERT INTO reembolsos (pedido_id, importe, motivo, creado_en) VALUES (?, ?, ?, ?)",
            (pedido_id, total, motivo, ahora),
        )
        con.execute(
            "UPDATE pedidos SET estado = ? WHERE id = ?", (int(Estado.REEMBOLSADO), pedido_id)
        )
    return {"pedido": pedido_id, "estado": "REEMBOLSADO", "importe": total}


def cancelar(con, pedido_id):
    _, estado, _, _ = _pedido(con, pedido_id)
    if Estado.CANCELADO not in TRANSICIONES[Estado(estado)]:
        raise ReglaIncumplida(
            "RN-07", "Un pedido %s no se puede cancelar" % Estado(estado).name
        )
    with con:
        con.execute(
            "UPDATE pedidos SET estado = ? WHERE id = ?", (int(Estado.CANCELADO), pedido_id)
        )
    return {"pedido": pedido_id, "estado": "CANCELADO"}


def integridad(con):
    """Busca datos que ninguna pantalla de la tienda podría haber creado."""
    problemas = []

    def anotar(sql, texto):
        for fila in con.execute(sql):
            problemas.append({"pedido": fila[0], "problema": texto % tuple(fila[1:])})

    anotar(
        "SELECT id, estado FROM pedidos WHERE estado NOT IN (0,1,2,3,4,5)",
        "Estado %s desconocido",
    )
    anotar(
        "SELECT p.id FROM pedidos p WHERE p.estado = 5 "
        "AND NOT EXISTS (SELECT 1 FROM reembolsos r WHERE r.pedido_id = p.id)",
        "Está REEMBOLSADO y no hay ningún reembolso registrado",
    )
    anotar(
        "SELECT p.id FROM pedidos p JOIN reembolsos r ON r.pedido_id = p.id WHERE p.estado <> 5",
        "Tiene un reembolso registrado y el pedido no está REEMBOLSADO",
    )
    anotar(
        "SELECT p.id, CAST(julianday(date(r.creado_en)) - julianday(date(p.entregado_en)) AS INTEGER) "
        "FROM pedidos p JOIN reembolsos r ON r.pedido_id = p.id "
        "WHERE p.entregado_en IS NOT NULL "
        "AND julianday(date(r.creado_en)) - julianday(date(p.entregado_en)) > 30",
        "Reembolsado %s días después de la entrega (el plazo es de 30)",
    )
    anotar(
        "SELECT p.id FROM pedidos p JOIN reembolsos r ON r.pedido_id = p.id WHERE p.entregado_en IS NULL",
        "Tiene un reembolso y nunca se entregó",
    )
    anotar(
        "SELECT p.id, r.importe, p.total FROM pedidos p JOIN reembolsos r ON r.pedido_id = p.id "
        "WHERE r.importe <> p.total",
        "Reembolso de %s céntimos sobre un pedido de %s",
    )
    anotar(
        "SELECT pedido_id, COUNT(*) FROM reembolsos GROUP BY pedido_id HAVING COUNT(*) > 1",
        "Tiene %s reembolsos",
    )
    anotar(
        "SELECT id FROM pedidos WHERE estado IN (1,2,4,5) AND pagado_en IS NULL",
        "Consta como cobrado y no tiene fecha de pago",
    )
    anotar(
        "SELECT id FROM pedidos WHERE estado IN (4,5) AND entregado_en IS NULL",
        "Consta como entregado y no tiene fecha de entrega",
    )
    return problemas
