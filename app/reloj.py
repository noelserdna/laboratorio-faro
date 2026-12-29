"""La fecha del laboratorio.

El laboratorio vive siempre el 15 de diciembre de 2026, el día en que se
grabaron las conversaciones: así los plazos y las cifras coinciden con la
página, se dé la clase cuando se dé. Se cambia con la variable de entorno
FARO_HOY: una fecha AAAA-MM-DD, o «real» para usar la del ordenador.
"""
import os
from datetime import date, datetime


def hoy():
    valor = os.environ.get("FARO_HOY") or "2026-12-15"
    return date.today() if valor == "real" else date.fromisoformat(valor)


def ahora():
    """Fecha del laboratorio con la hora del ordenador, como la guarda la base de datos."""
    return "%s %s" % (hoy().isoformat(), datetime.now().strftime("%H:%M:%S"))
