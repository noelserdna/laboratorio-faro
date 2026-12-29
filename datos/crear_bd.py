"""Crea datos/faro.db desde cero. Ejecútalo para reiniciar el laboratorio.

Los datos son inventados y siempre salen iguales (semilla fija). El
pedido 1121 se entrega 5 días antes de la fecha del laboratorio (ver
app/reloj.py), para que haya uno reembolsable.
"""
import random
import sqlite3
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import reloj  # noqa: E402

RUTA = Path(__file__).resolve().parent / "faro.db"

ESQUEMA = """
CREATE TABLE autores (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  ciudad_nacimiento TEXT,
  pais TEXT
);
CREATE TABLE editoriales (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  ciudad TEXT
);
CREATE TABLE libros (
  id INTEGER PRIMARY KEY,
  titulo TEXT NOT NULL,
  autor_id INTEGER REFERENCES autores(id),
  editorial_id INTEGER REFERENCES editoriales(id),
  formato TEXT NOT NULL,
  precio INTEGER NOT NULL
);
CREATE TABLE clientes (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL,
  email TEXT,
  tipo TEXT NOT NULL,
  alta_en TEXT NOT NULL,
  deleted_at TEXT
);
CREATE TABLE pedidos (
  id INTEGER PRIMARY KEY,
  cliente_id INTEGER NOT NULL REFERENCES clientes(id),
  estado INTEGER NOT NULL,
  canal TEXT NOT NULL,
  total INTEGER NOT NULL,
  creado_en TEXT NOT NULL,
  pagado_en TEXT,
  enviado_en TEXT,
  entregado_en TEXT,
  deleted_at TEXT
);
CREATE TABLE lineas_pedido (
  id INTEGER PRIMARY KEY,
  pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
  libro_id INTEGER NOT NULL REFERENCES libros(id),
  cantidad INTEGER NOT NULL,
  precio_unitario INTEGER NOT NULL
);
CREATE TABLE reembolsos (
  id INTEGER PRIMARY KEY,
  pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
  importe INTEGER NOT NULL,
  motivo TEXT,
  creado_en TEXT NOT NULL
);
"""

AUTORES = [
    (1, "Inés Calvo", "Valparaíso", "Chile"),
    (2, "Bruno Ferrán", "Girona", "España"),
    (3, "Lucía Arrieta", "Santiago", "Chile"),
    (4, "Mateo Ruano", "Oporto", "Portugal"),
]
EDITORIALES = [(1, "Editorial Marea", "Barcelona"), (2, "Ediciones Brújula", "Lisboa")]
LIBROS = [
    (1, "La sal del puerto", 1, 1, "papel", 1895),
    (2, "Mapa de niebla", 2, 1, "papel", 2150),
    (3, "Ruido blanco", 3, 2, "ebook", 899),
    (4, "Los faros apagados", 3, 1, "papel", 1790),
    (5, "Cuaderno de mareas", 1, 2, "ebook", 749),
    (6, "Atlas de lo pequeño", 4, 2, "papel", 2490),
    (7, "Sin firma", None, 1, "papel", 1200),
]
NOMBRES = [
    "Ana Pardo", "Luis Ibarra", "Marta Soler", "Jorge Vidal", "Elena Rivas", "Pablo Nieto",
    "Carmen Lago", "Diego Sanz", "Nuria Ferrer", "Óscar Mena", "Irene Bosch", "Raúl Cano",
    "Sara Peña", "Hugo Marín", "Lola Gil", "Iván Roca", "Clara Vega", "Tomás Oliva",
    "Julia Prat", "Marc Serra", "Alba Mora", "Sergio Luna", "Paula Rey", "Adrián Coll",
]
EMPRESAS = ["Colegio Mirador", "Café Lector S.L.", "Biblioteca de Arenal"]
EMPLEADOS = ["Equipo Faro · Berta", "Equipo Faro · Quim", "Equipo Faro · Noa"]

F = "%Y-%m-%d %H:%M:%S"
CREADO, PAGADO, ENVIADO, CANCELADO, ENTREGADO, REEMBOLSADO = range(6)


def crear():
    if RUTA.exists():
        RUTA.unlink()
    con = sqlite3.connect(str(RUTA))
    con.executescript(ESQUEMA)
    azar = random.Random(7)

    con.executemany("INSERT INTO autores VALUES (?,?,?,?)", AUTORES)
    con.executemany("INSERT INTO editoriales VALUES (?,?,?)", EDITORIALES)
    con.executemany("INSERT INTO libros VALUES (?,?,?,?,?,?)", LIBROS)

    clientes = []
    for i, nombre in enumerate(NOMBRES + EMPRESAS + EMPLEADOS, start=1):
        tipo = "particular" if nombre in NOMBRES else "empresa" if nombre in EMPRESAS else "empleado"
        alta = datetime(2026, 1, 10) + timedelta(days=azar.randint(0, 150))
        correo = "cliente%02d@libreriafaro.example" % i
        borrado = "2026-10-05 09:00:00" if i in (6, 19) else None
        clientes.append((i, nombre, correo, tipo, alta.strftime(F), borrado))
    con.executemany("INSERT INTO clientes VALUES (?,?,?,?,?,?)", clientes)
    empleados = [c[0] for c in clientes if c[3] == "empleado"]
    compradores = [c[0] for c in clientes]

    inicio = datetime(2026, 6, 20, 9, 0, 0)
    for pedido_id in range(1001, 1121):
        creado = inicio + timedelta(days=(pedido_id - 1001) * 1.35, minutes=azar.randint(0, 600))
        canal = azar.choice(["web", "web", "web", "app"])
        cliente = azar.choice(compradores)
        if pedido_id % 17 == 0:
            canal, cliente = "qa", azar.choice(empleados)

        lineas = []
        for libro in azar.sample(LIBROS, azar.randint(1, 3)):
            lineas.append((libro[0], azar.randint(1, 2), libro[5]))
        if canal == "qa":
            lineas = [(6, 40, 2490)]
        total = sum(cantidad * precio for _, cantidad, precio in lineas)

        suerte = azar.random()
        estado = ENTREGADO
        if suerte < 0.10:
            estado = CANCELADO
        elif suerte < 0.16:
            estado = REEMBOLSADO
        if creado > datetime(2026, 11, 20):
            estado = azar.choice([CREADO, PAGADO, ENVIADO, ENVIADO])
        pagado = creado + timedelta(hours=azar.randint(1, 30))
        enviado = pagado + timedelta(days=azar.randint(1, 3))
        entregado = enviado + timedelta(days=azar.randint(1, 5))
        if estado == CREADO or (estado == CANCELADO and azar.random() < 0.5):
            pagado = None
        if estado in (CREADO, PAGADO, CANCELADO):
            enviado = None
        if estado in (CREADO, PAGADO, ENVIADO, CANCELADO):
            entregado = None
        borrado = None
        if pedido_id % 29 == 0:
            borrado = (creado + timedelta(days=2)).strftime(F)

        if pedido_id == 1042:
            cliente, canal, estado, borrado = 3, "web", ENTREGADO, None
            lineas = [(1, 1, 1895), (2, 1, 2150)]
            total = 4045
            creado = datetime(2026, 10, 13, 18, 20, 0)
            pagado = datetime(2026, 10, 14, 8, 5, 0)
            enviado = datetime(2026, 10, 16, 11, 0, 0)
            entregado = datetime(2026, 10, 20, 13, 30, 0)

        def texto(momento):
            return momento.strftime(F) if momento else None

        con.execute(
            "INSERT INTO pedidos VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pedido_id, cliente, estado, canal, total, texto(creado), texto(pagado),
             texto(enviado), texto(entregado), borrado),
        )
        con.executemany(
            "INSERT INTO lineas_pedido (pedido_id, libro_id, cantidad, precio_unitario) VALUES (?,?,?,?)",
            [(pedido_id, libro, cantidad, precio) for libro, cantidad, precio in lineas],
        )
        if estado == REEMBOLSADO:
            con.execute(
                "INSERT INTO reembolsos (pedido_id, importe, motivo, creado_en) VALUES (?,?,?,?)",
                (pedido_id, total, azar.choice(["Llegó dañado", "No era lo esperado", "Pedido duplicado"]),
                 texto(entregado + timedelta(days=azar.randint(2, 25)))),
            )

    hoy = datetime.combine(reloj.hoy(), time(12))
    con.execute(
        "INSERT INTO pedidos VALUES (1121, 9, ?, 'app', 2490, ?, ?, ?, ?, NULL)",
        (ENTREGADO, (hoy - timedelta(days=10)).strftime(F), (hoy - timedelta(days=9)).strftime(F),
         (hoy - timedelta(days=7)).strftime(F), (hoy - timedelta(days=5)).strftime(F)),
    )
    con.execute(
        "INSERT INTO lineas_pedido (pedido_id, libro_id, cantidad, precio_unitario) VALUES (1121, 6, 1, 2490)"
    )
    con.commit()
    con.close()


if __name__ == "__main__":
    crear()
    con = sqlite3.connect(str(RUTA))
    print("Base de datos creada en", RUTA)
    for tabla in ("clientes", "libros", "pedidos", "lineas_pedido", "reembolsos"):
        print("  %-14s %4d filas" % (tabla, con.execute("SELECT COUNT(*) FROM %s" % tabla).fetchone()[0]))
