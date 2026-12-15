Vas a redactar el borrador de una ontología de negocio para Librería Faro, una
librería online. Tienes tres evidencias, que van al final de este mensaje:

- ESQUEMA: lo que se ve mirando la base de datos SQLite (tablas, columnas,
  valores) y las preguntas que los datos no contestan por sí solos.
- CODIGO: lo que se extrae del backend (enumerados, constantes, transiciones,
  consultas SQL y reglas que cada función puede rechazar).
- REQUISITOS: el glosario y las reglas de negocio numeradas (RN-01…).

Une las tres en un único documento JSON con esta forma exacta:

```json
{
  "nombre": "Librería Faro",
  "clases": [
    {
      "id": "Pedido",
      "descripcion": "Una frase.",
      "subclase_de": null,
      "tabla": "pedidos",
      "clave": "id",
      "condicion": null,
      "propiedades": [
        {"id": "total", "columna": "total", "tipo": "dinero", "unidad": "céntimos de euro",
         "valores": null, "descripcion": "Una frase.", "fuentes": ["requisitos:RN-01", "esquema:pedidos.total"]}
      ],
      "fuentes": ["esquema:pedidos", "requisitos:glosario:Pedido"]
    }
  ],
  "relaciones": [
    {"id": "realizadoPor", "dominio": "Pedido", "rango": "Cliente", "columna": "pedidos.cliente_id",
     "descripcion": "Una frase.", "fuentes": ["esquema:pedidos.cliente_id"]}
  ],
  "terminos": [
    {"id": "ingresos", "nombre": "Ingresos", "sinonimos": ["facturación"],
     "definicion": "Texto para una persona.",
     "parametros": [{"nombre": "desde", "descripcion": "Primer día, AAAA-MM-DD", "ejemplo": "2026-07-01"}],
     "sql": "SELECT ... AS valor", "unidad": "céntimos de euro",
     "fuentes": ["requisitos:RN-04", "codigo:SQL_INGRESOS"], "certificado": false}
  ],
  "acciones": [
    {"id": "reembolsar_pedido", "clase": "Pedido", "descripcion": "Una frase.",
     "parametros": [{"nombre": "motivo", "descripcion": "Por qué se reembolsa", "obligatorio": false}],
     "precondiciones": [
       {"id": "esta_entregado", "sql": "SELECT estado = 4 FROM pedidos WHERE id = :id",
        "mensaje": "Qué decirle a quien lo intenta si no se cumple.", "fuente": "requisitos:RN-06"}
     ],
     "efectos": ["UPDATE pedidos SET estado = 5 WHERE id = :id"],
     "fuentes": ["requisitos:RN-06", "codigo:reembolsar"], "certificado": false}
  ],
  "conflictos": [
    {"id": "C-1", "tema": "De qué va.", "segun_requisitos": "Qué dicen, con su RN.",
     "segun_codigo": "Qué hace, con el nombre de la función o constante.",
     "propuesta": "Qué recomiendas y por qué.", "decision": null}
  ],
  "preguntas_abiertas": ["Lo que ninguna de las tres evidencias contesta."]
}
```

Normas:

1. Clases. Una por cada concepto del negocio, con nombre en singular y en
   PascalCase. Usa `subclase_de` y `condicion` (una condición SQL sobre las
   columnas de la tabla) cuando un concepto sea un subconjunto de otro: un
   ebook es un libro con cierto formato, un pedido válido es un pedido que
   cumple RN-03. Una subclase hereda la tabla, la clave y las propiedades de
   su clase madre: déjale `propiedades` vacío salvo que añada alguna.
2. Propiedades. `tipo` es uno de: texto, entero, dinero, fecha, enumerado.
   En las de tipo dinero indica la unidad. En las enumeradas, `valores` es un
   objeto que traduce cada valor guardado a su nombre de negocio, por ejemplo
   {"0": "CREADO"}. No incluyas las columnas que son claves ajenas: esas van en
   `relaciones`.
3. Términos. Uno por cada concepto del glosario que se calcula (una cifra).
   Su `id` es el término del glosario en minúsculas y con guiones bajos. El
   `sql` es una única sentencia SELECT de SQLite que devuelve una fila con una
   columna llamada `valor` y usa parámetros con nombre (`:desde`). Si el
   backend ya tiene una consulta para ese concepto y coincide con el
   requisito, úsala tal cual, cambiando solo el alias de la columna.
4. Acciones. Una por cada operación del backend que cambia datos. Su `id` es
   verbo_clase en minúsculas. Cada precondición es un SELECT que devuelve una
   fila con una columna: 1 si se cumple, 0 si no. Dispones de los parámetros
   `:id` (la clave del objeto), `:hoy` (AAAA-MM-DD), `:ahora`
   (AAAA-MM-DD HH:MM:SS) y los que declares en `parametros`. Incluye siempre
   una primera precondición que compruebe que el objeto existe. Los `efectos`
   son las sentencias que se ejecutan, en orden y en una sola transacción, si
   se cumplen todas las precondiciones.
5. Cuando los requisitos y el código digan cosas distintas, no elijas en
   silencio: escribe la versión de los requisitos en la ontología y apunta el
   caso en `conflictos`, con `decision` en null. Decide una persona.
6. Fuentes. Cada pieza cita de dónde sale, con estos prefijos:
   `requisitos:RN-04`, `requisitos:glosario:Ingresos`, `codigo:SQL_INGRESOS`,
   `codigo:Estado`, `esquema:pedidos.total`. No cites nada que no esté en las
   evidencias.
7. Todo va con `certificado` en false: es un borrador.
8. No inventes tablas, columnas, reglas ni cifras. Lo que no puedas sacar de
   las evidencias va a `preguntas_abiertas`.

Responde solo con el JSON, sin texto antes ni después y sin bloque de código.
