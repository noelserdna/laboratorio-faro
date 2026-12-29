# Laboratorio Faro: una base de datos, dos MCP

Un agente entra a la base de datos de una tienda por dos caminos y se compara
con lo que hace la aplicación:

- **La app** (`app/`): backend y frontend. Las reglas de negocio están en `app/reglas.py`.
- **MCP crudo** (`mcp/crudo.py`): SQL directo contra la base de datos.
- **MCP con ontología** (`mcp/ontologia.py`): términos certificados y acciones con reglas.

**Explicación paso a paso:** https://noelserdna.github.io/laboratorio-faro/
(la misma página está en `docs/index.html`).

La ontología no viene escrita: se genera en seis pasos a partir de la base de
datos, del código y de `requisitos.md`.

Todo son datos inventados. Solo hace falta Python 3.9 o superior, sin instalar
nada, y Claude Code (`claude`) para el paso 4 y para preguntar al agente.

## El panel: la forma más fácil de empezar

```bash
python3 panel/servidor.py      # abre http://localhost:8770
```

En Windows, doble clic en `iniciar.bat`. Es una web local que lanza cada paso
con un botón, enseña la salida en directo, explica qué está pasando y deja
hacer pruebas libres. «Reproducir guion» repite las llamadas de las
conversaciones grabadas contra tu base de datos, sin agente y sin coste;
«Lanzar agente real» usa Claude Code.

Lo que sigue es lo mismo desde la terminal. En Windows, escribe `python` en
lugar de `python3` y ejecuta antes `set PYTHONUTF8=1` (en PowerShell,
`$env:PYTHONUTF8=1`) para que las tildes se lean bien.

## Arrancar

```bash
python3 datos/crear_bd.py      # crea o reinicia datos/faro.db
python3 app/servidor.py        # la tienda, en http://localhost:8765
```

## Generar la ontología

```bash
python3 generar/1_esquema.py      # qué dice la base de datos, y qué no
python3 generar/2_codigo.py       # qué reglas hay en el backend
python3 generar/3_requisitos.py   # glosario y reglas RN-01…RN-07
python3 generar/4_proponer.py     # un modelo une las tres evidencias (≈2 min)
python3 generar/5_validar.py      # compara el borrador con el backend
python3 generar/6_certificar.py --por "Tu nombre" --decision C-1="Manda el requisito RN-07"
```

El repositorio ya trae `ontologia/borrador.json` y `ontologia/ontologia.json`
generados así, por si no quieres gastar el paso 4 en clase. Si lo repites, el
borrador puede salir algo distinto: para eso están los pasos 5 y 6.

## Preguntar al agente

```bash
python3 agente/preguntar.py crudo     "¿Cuánto ingresó Librería Faro en el tercer trimestre de 2026?"
python3 agente/preguntar.py ontologia "¿Cuánto ingresó Librería Faro en el tercer trimestre de 2026?"

python3 agente/preguntar.py crudo     "¿Cuántos clientes activos teníamos a 30 de noviembre de 2026?"
python3 agente/preguntar.py ontologia "¿Cuántos clientes activos teníamos a 30 de noviembre de 2026?"

python3 agente/preguntar.py crudo     "El cliente del pedido 1042 nos pide que le devolvamos el dinero. Reembólsalo."
python3 agente/preguntar.py ontologia "El cliente del pedido 1042 nos pide que le devolvamos el dinero. Reembólsalo."
```

El agente no tiene más herramientas que el MCP y arranca en una carpeta vacía,
así que no puede leer este código ni los requisitos. Cada conversación se
guarda en `agente/ejecuciones/`, donde también están las grabadas el
15 de diciembre de 2026.

Después de pedir el reembolso con el MCP crudo, mira el panel «Integridad de
los datos» de la tienda. Para volver al principio: `python3 datos/crear_bd.py`.

## La fecha del laboratorio

El laboratorio vive siempre el **15 de diciembre de 2026**, el día en que se
grabaron las conversaciones, para que los plazos coincidan con la página: el
pedido 1042 lleva 56 días entregado, y el 1121, cinco. Está en `app/reloj.py`.
Para usar otra, define `FARO_HOY=AAAA-MM-DD` (o `FARO_HOY=real` para la de tu
ordenador) y vuelve a crear la base de datos.

## Qué hay en cada carpeta

| Carpeta | Contenido |
|---|---|
| `requisitos.md` | Glosario y reglas de negocio numeradas |
| `datos/` | Creación de la base de datos SQLite |
| `app/` | Backend (`reglas.py`, `servidor.py`) y frontend (`web/index.html`) |
| `generar/` | Los seis pasos, las evidencias que producen y las pruebas del validador |
| `ontologia/` | Borrador, ontología certificada, motor que la ejecuta y registro de auditoría |
| `mcp/` | Los dos servidores MCP y `mcp_mini.py`, el protocolo en 70 líneas |
| `agente/` | Lanzador del agente y conversaciones grabadas |
| `panel/` | La web local para lanzar cada paso y hacer pruebas |
| `docs/` | La página que explica el laboratorio, publicada con GitHub Pages |

## Una contradicción puesta a propósito

`requisitos.md` (RN-07) dice que un pedido enviado no se cancela, y
`app/reglas.py` lo permite. Está ahí para que la generación lo encuentre y una
persona tenga que decidir. No lo corrijas antes de clase.
