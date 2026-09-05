# Plan T1 — archivos que tendría cada tenant en la vida real

Idea: no basta con `productos.xlsx + ventas.xlsx` — una empresa real acumula
muchos formatos distintos. Este plan lista **qué archivos adicionales**
generar por cada tenant, para que el laboratorio se parezca a lo que
recibiríamos de un cliente real. Se aprueba antes de generar nada.

## tenant_001 — Sonia Pardo (Variedades Sonia, Bogotá)

Hoy no tiene carpeta. Va a tener:

| Archivo | Formato | Cómo se genera |
|---|---|---|
| `cuaderno_ventas_semana.jpg` (2 fotos) | JPG | Placeholder generado (imagen con texto simulando página de cuaderno) |
| `factura_proveedor_cargadores_2026-08-15.pdf` | PDF | `fpdf2`, formato distinto por proveedor |
| `factura_proveedor_organizadores_2026-07-20.pdf` | PDF | idem |
| `extracto_bancolombia_agosto.pdf` | PDF | `fpdf2` estructura extracto bancario |
| `whatsapp_proveedor_carlos.txt` | TXT | formato `[DD/MM/YY, HH:MM] Nombre: mensaje` |
| `foto_vitrina.jpg` | JPG | placeholder |
| `recibo_arriendo_septiembre.pdf` | PDF | `fpdf2` |

## tenant_002 — Ana María Restrepo (Detalles Ana, Laureles)

Hoy: `productos.xlsx + ventas.xlsx`. Se agregan:

| Archivo | Formato |
|---|---|
| 4 facturas de compra a proveedores (velas, tazas, bolsos, decoración) | PDF, 2 formatos distintos |
| `extracto_bancolombia_agosto.pdf` | PDF |
| `nomina_agosto.xlsx` (Yesenia + Marcela) | XLSX |
| `whatsapp_proveedor_velas.txt` | TXT |
| `correo_cotizacion_navidad.eml` | EML |
| `foto_vitrina_octubre.jpg` + `foto_vitrina_navidad.jpg` | JPG placeholders |

## tenant_003 — Carlos Mendoza (Transportes El Dorado)

Hoy: `inventario.csv + pedidos.csv`. Se agregan:

| Archivo | Formato |
|---|---|
| 3 guías de despacho (Servientrega, TCC, Envía) | PDF |
| 2 actas de recepción de mercancía | PDF |
| `rutas_semanales.xlsx` | XLSX |
| `correo_queja_cliente.eml` | EML |
| `factura_combustible_estacion_texaco.pdf` | PDF |
| `foto_bodega_norte.jpg` + `foto_camion_cargando.jpg` | JPG |

## tenant_004 — Diana Bella (Spa Bella Vida, Poblado)

Hoy: `clientes.csv + ventas.xlsx + notas_agenda.txt`. Se agregan:

| Archivo | Formato |
|---|---|
| 3 fotos de trabajos (corte antes/después, uñas, tinte) | JPG |
| `nomina_agosto.xlsx` (4 empleadas) | XLSX |
| 2 facturas de insumos (shampoo/tinte + ceras) | PDF |
| `whatsapp_proveedor_insumos.txt` | TXT |
| `lista_precios_servicios.pdf` | PDF |
| `extracto_bancolombia_agosto.pdf` | PDF |

## tenant_005 — Andrés Ospina (Comercializadora San José, Barranquilla)

Hoy: `inventario.xlsx + ERP_export.csv + 8 facturas de proveedores PDF`. Se agregan:

| Archivo | Formato |
|---|---|
| `orden_compra_supermercado_olimpica.pdf` | PDF |
| `lista_precios_mayoristas.pdf` | PDF |
| `nomina_agosto.xlsx` (8 empleados) | XLSX |
| `correo_interno_gerencia.eml` | EML |
| `foto_bodega_d1.jpg` + `foto_camion_ruta.jpg` | JPG |
| `acta_reunion_mensual.pdf` | PDF |
| `extracto_bancario_bogota.pdf` | PDF |

## Formatos que este plan cubre

CSV, XLSX, PDF (facturas / extractos / actas), TXT (chats WhatsApp), EML (correos), JPG (fotos reales — placeholders con texto simulando la escena). **7 formatos distintos** — cubre las principales rutas de ingesta que la arquitectura tiene que aprender a leer.

## Lo que NO cubre este plan (explícito)

- **Audios de WhatsApp** (voz de cliente pidiendo cosa): no incluidos, requiere infraestructura de transcripción aparte
- **Videos**: no aplican para PYMEs de este tipo
- **Formularios Google/Typeform**: no incluidos, los clientes de estos tamaños no los usan
- **CRMs propios**: no aplican, ningún tenant de este tamaño tiene uno
