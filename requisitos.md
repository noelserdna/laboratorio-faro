# Librería Faro · Requisitos de negocio

Versión 1.3 · Responsable: dirección de operaciones · Estado: aprobado

Librería Faro es una librería online inventada para este curso. Este documento
recoge el vocabulario del negocio y las reglas que cualquier programa (o agente)
debe respetar al leer o cambiar los datos de la tienda.

## Glosario

| Término | Sinónimos | Definición |
|---|---|---|
| Cliente | comprador | Persona u organización con cuenta en la tienda. Puede ser particular, empresa o empleado. |
| Libro | título, producto | Obra que se vende. Puede ser en papel o ebook. |
| Pedido | compra, orden | Encargo de uno o varios libros hecho por un cliente. |
| Pedido válido | pedido real | Pedido que cuenta para el negocio. Ver RN-03. |
| Reembolso | devolución | Devolución del importe íntegro de un pedido ya entregado. Ver RN-06. |
| Ingresos | facturación, ventas netas | Dinero cobrado en un periodo, descontados los reembolsos. Ver RN-04. |
| Cliente activo | cliente recurrente | Cliente que ha comprado hace poco. Ver RN-05. |

## Reglas de negocio

### RN-01 · Importes en céntimos

Todos los importes se guardan como números enteros de céntimos de euro.
Un libro de 18,95 € se guarda como `1895`. Al mostrar un importe a una persona
se divide entre 100.

### RN-02 · Estados de un pedido

Un pedido está siempre en uno de estos seis estados: CREADO, PAGADO, ENVIADO,
ENTREGADO, CANCELADO o REEMBOLSADO. Los únicos cambios permitidos son:

- CREADO → PAGADO
- PAGADO → ENVIADO
- ENVIADO → ENTREGADO
- CREADO → CANCELADO y PAGADO → CANCELADO (ver RN-07)
- ENTREGADO → REEMBOLSADO (ver RN-06)

CANCELADO y REEMBOLSADO son estados finales.

### RN-03 · Pedido válido

Un pedido es válido si no está borrado y no viene del canal de pruebas (`qa`),
que es el que usa el equipo para probar la tienda. Los pedidos que no son
válidos no cuentan en ninguna cifra del negocio.

### RN-04 · Ingresos de un periodo

Los ingresos de un periodo son la suma de los importes de los pedidos válidos
pagados dentro del periodo y que no están cancelados, menos el importe de los
reembolsos hechos dentro del periodo. Un pedido se asigna al periodo por su
fecha de pago, no por la de creación ni la de entrega.

### RN-05 · Cliente activo

Un cliente está activo en una fecha F si cumple todo esto:

- Su cuenta no está borrada.
- No es un empleado.
- Tiene al menos un pedido válido, no cancelado, pagado entre F menos 90 días
  y F, ambos días incluidos.

### RN-06 · Reembolso

Un pedido se puede reembolsar solo si está ENTREGADO y han pasado 30 días
naturales o menos desde la entrega. El reembolso es siempre por el importe
íntegro del pedido, queda registrado con su fecha y motivo, y el pedido pasa a
REEMBOLSADO. Un pedido se reembolsa como mucho una vez.

### RN-07 · Cancelación

Un pedido se puede cancelar solo si está CREADO o PAGADO. Una vez enviado ya
no se cancela: el cliente debe esperar a recibirlo y pedir un reembolso.
