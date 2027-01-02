# Descuentos Chile · memoria del proyecto

Reglas y decisiones acordadas con el dueño del proyecto. Respétalas al hacer cambios; si una
petición nueva contradice algo de aquí, pregunta y luego actualiza este archivo.
El README explica cómo usar el proyecto; este archivo explica **por qué** está hecho así.

## Qué es

- **Web** (https://descuentos-chile-xi.vercel.app, en Vercel, sitio estático de `web/`): panel con los
  descuentos del mes de todas las tarjetas (crédito, débito y prepago), agrupados por institución,
  con zoom y filtros (día, rubro, % de descuento, tipo de tarjeta, institución, región → comuna,
  tarjetas). En celular: rubro y región obligatorios, día opcional y tabla tipo afiche.
- **Instagram @descuentosalmes** (cuenta de creador): carruseles mensuales por rubro y especiales a pedido.
- Todo el texto visible está en español de Chile.

## Dónde corre cada parte

| Parte | Dónde | Cuándo |
|---|---|---|
| 11 bancos + restaurantes BICE (`scraper.run --excluir santander,bancoestado`) | GitHub Actions `actualizar.yml` | lunes y jueves 10:17 UTC y día 1 |
| Santander, BancoEstado y BICE fuera de restaurantes (`scraper.bice_sitio`) | Computador Windows del dueño (`scripts/actualizar-local.ps1`, tarea diaria 9:00; actualiza solo el día 1, o el primer día que se encienda si ese mes aún no se actualizó; `-Forzar` para actualizar a mano) | bloquean a los servidores en la nube; necesitan navegador visible (`NAVEGADOR_VISIBLE=1`) |
| Web | Vercel, se publica sola con cada commit en `main` | — |
| Instagram | GitHub Actions `instagram.yml` → webhook de **Make.com** → Instagram | todos los días desde las 7:00 de Chile; varias ejecuciones horarias (GitHub atrasa las programadas hasta 2-3 h) y publica la primera que corra entre 6:55 y 14:59; las demás no repiten |

- **Hora exacta**: escenario de Make "Publicar Instagram 7:00" (Every day 07:00, America/Santiago) con un
  módulo HTTP que llama a la API de GitHub `workflow_dispatch` de `instagram.yml` con `{"publicar":"true"}`
  (token fino de GitHub solo para descuentos-chile, Actions: Read and write, guardado en Make). Las
  ejecuciones manuales parten al tiempo; las horarias de GitHub quedan de respaldo y no repiten.
- Make: escenario Webhook → Iterator → Array aggregator → Instagram for Business "Create a carousel post"
  (página de Facebook "Descuentos al mes"). Si Instagram rechaza, Make **desactiva el escenario**: revisar
  Make → History.
- Secretos en GitHub: `MAKE_WEBHOOK_URL` (en uso), `IG_TOKEN` y `GH_PAT` (alternativa con API propia, sin
  configurar: Meta for Developers no enviaba el SMS). **Nunca** escribir claves ni el webhook en archivos.
- El día 1 GitHub a veces atrasa la actualización programada: si falta, lanzarla a mano (`actualizar.yml`).
- **Reintento diario de BancoEstado** (pedido del dueño, ene-2027): retira el mes anterior y demora en cargar el nuevo. Si
  tras la actualización del mes tiene menos de 40 vigentes (`MINIMO_VIGENTES` en `scraper/pendientes.py`), la tarea de las
  9:00 vuelve a leer solo ese banco cada día hasta que esté completo.
- El día 1 hay una segunda actualización por la tarde (19:37 UTC): algunos bancos cargan el mes nuevo tarde
  (Cencosud dic-2026: en la primera lectura solo tenía 11 de 40). Antes de publicar el día 2, revisar que
  ningún banco tenga muchos menos descuentos que el mes anterior.

## Reglas de datos (`scraper/`)

- **No inventar datos.** Si el banco no informa días, tope o vigencia, queda vacío ("ver condiciones").
- Se excluyen ofertas que **solo** son cuotas sin interés o tasas preferenciales (`es_solo_cuotas`).
- **Rubro**: el del banco si lo informa; si no, se deduce por palabras completas, primero del nombre del
  comercio y el título (la descripción solo como respaldo y sin palabras genéricas). El nombre del comercio
  gana sobre categorías amplias del banco (Vestuario/Otros). Ver `_rubro_final` en `common.py`.
- **Salud y farmacias es solo salud** (desde ene-2027, `RUBROS_NUEVOS_DESDE` y `_rubro_salud` en `common.py`):
  farmacias, clínicas, dentistas, ópticas, kinesiología y exámenes. Los bancos meten ahí "bienestar/belleza/deportes":
  esos van a los rubros **Belleza y bienestar** (peluquería, barbería, spa, estética, cosmética, perfumes) y **Deporte**
  (gimnasios, pádel, yoga, clubes, bicicletas); mascotas, plantas y joyas a Vestuario y hogar; el **gas** (Gasco,
  Lipigas, Abastible) también a Vestuario y hogar. Ante la duda, queda en Salud.
- **Cafeterías y heladerías** es un rubro aparte de Restaurantes (`es_cafeteria`): café, coffee, heladería,
  gelato, Starbucks, Juan Valdez, Dunkin'…; los que se presentan como restaurant/bistró/bar/cocina siguen en Restaurantes.
- **Combustible**: descuento "por litro" en bencinera es Combustible aunque el banco lo ponga en otro rubro;
  mantenciones y arriendo de autos no lo son. En Instagram se muestra `$100/L`.
- **Días**: los que el banco escribe en el título de la oferta mandan sobre sus etiquetas o campos internos
  (Santander y Banco de Chile a veces los tienen desactualizados: "La Pescá" decía jueves y la etiqueta lunes).
- **Tarjetas de farmacias** (desde ene-2027, pedido del dueño): cuentan como una institución más y salen en
  Salud y farmacias (y en el rubro que corresponda). Tarjeta Spin de Cruz Verde (`scraper/bancos/spin.py`): se lee
  de `tarjetaspin.cl/beneficios/`, una ficha por beneficio (el sitio se renovó en dic-2026 y la API antigua `cms.` quedó
  cerrada). Es lento: leer de a una página. No envía el certificado intermedio; está en `scraper/certs/` (vence jun-2029).
  SBPay de Salcobrand pendiente: sbpay.cl bloquea la nube (Cloudflare).
- **Ubicación**: región y comuna se deducen de direcciones (`scraper/geo.py`); sin ubicación = todo Chile u online.
- **BICE**: su sitio bloquea la nube. Restaurantes vía tarjetiando.cl (se guarda el link oficial de BICE);
  el resto, desde el computador local (`data/bice_sitio.json`) o a mano en `data/manuales.json` (con fuente
  y `vigencia_hasta`; vencen solos).
- Si un banco falla se conservan sus datos anteriores y la web avisa. Cuando un sitio cambia (ej. Ripley
  dic-2026: secciones por `route`), arreglar su módulo en `scraper/bancos/`.
- Para probar un banco sin tocar los datos publicados: `python -m scraper.run <banco> --salida <archivo>`.

## Reglas de Instagram (`instagram/`)

- **Calendario** (`calendario.json`, 7:00 Chile): día 2 Restaurantes RM + Cafeterías y heladerías RM,
  3 Combustible todo Chile, 4 Salud y farmacias RM + Belleza y bienestar RM, 5 Entretención RM + Deporte RM
  (Belleza y Deporte desde ene-2027), 6 Viajes + Delivery + Vestuario RM,
  7 Restaurantes Regiones. Supermercados existe pero está inactivo (pocos descuentos y engañosos).
  `ajuste_dias` corre un mes completo (diciembre 2026 = −1 día, pedido por el dueño solo para ese mes).
- **Portada** de todo carrusel de descuentos: encabezado `DESCUENTOS CON TARJETA - MES AÑO` (mes de los datos).
  No aplica a Cumpleaños.
- **Color y temática por mes** (`TEMAS_MES`, `DECORACION_MES` en `generar.py`), dibujos sobrios de línea
  blanca en zonas libres sin tapar información: ene celeste vacaciones (playa **a color**, pedido del dueño: palmera verde, quitasol rojo y blanco, gaviotas
  realistas, sol amarillo, olas turquesa y arena dorada al pie; `_deco_enero`), feb coral San Valentín, mar naranjo
  clases, abr café otoño, may fucsia Día de la Madre, jun gris lluvias, jul verde pino invierno, ago verde
  azulado Mes del Niño, sep azul patrio Fiestas Patrias, oct negro/naranjo Halloween, nov morado jacarandá
  primavera, **dic rojo Navidad**. Cafeterías tiene además ilustración de taza y helado.
- Selección por banco: los de mayor %; **entre empates se alternan los días** (lun→dom) y cada cadena
  aparece una vez (sin repetir sucursales). Antes, con muchos 50%, solo salían lunes y martes.
- Diseño agrupado **por banco y tipo de tarjeta** (`--por-tarjeta`): franjas "Crédito y débito",
  "Solo crédito", "Solo Black · Infinite…". Bancos sin cortar entre columnas.
- **Máximo 10 imágenes** por publicación automática (límite de la API). Si se necesitan más, dividir en partes.
- **Descripción** ≤ 2.200 caracteres: resumen, mejor descuento de cada banco, links de beneficios de cada
  banco, aviso y hashtags. **Nunca** incluir el link de la web.
- **Hashtags** (`hashtags()` en `generar.py`): **máximo 5** (límite de Instagram desde dic-2025). Los genéricos
  (#descuentos, #chile, #ofertas) están saturados y no traen alcance; el alcance viene de guardados, compartidos y
  reels. Orden: marca `#descuentosalmes`, rubro (con ciudad si aplica, ej. #restaurantessantiago), la cadena
  conocida del post (#cinepolis, #starbuckschile; `CADENAS_CONOCIDAS`) y los bancos con más descuentos
  (#bancoestado, #santanderchile; `HASHTAG_BANCO`). Cumpleaños y Black Friday siguen la misma regla.
- **Delivery** lleva una imagen extra con los **códigos de descuento** por app (PedidosYa, Rappi, Justo, Uber Eats…).
  El scraper guarda los códigos (`codigos`) antes de recortar la descripción (BancoEstado los pone al final). Si la
  oferta de la app pide código y no se pudo leer, sale igual con "Ver código en el sitio del banco" (nunca inventar códigos).
- **Regiones** (`--region REG`): restaurantes por comuna fuera de la RM, de norte a sur, solo locales
  (≤ 4 comunas), los mejores de cada comuna.
- Un banco sin datos del mes en curso **no aparece** (no publicar descuentos de un mes anterior).
- Tampoco salen los descuentos **vencidos** a la fecha de publicación (`vigencia_hasta`; desde ene-2027): el día 1
  BancoEstado aún mostraba 109 de 115 con vigencia al 31-dic. Los que no informan vigencia se mantienen.
- Registro en `publicados.json` para no repetir; para republicar usar "Publicar aunque ya se haya publicado".
- Lanzar a mano: Actions → Publicar en Instagram → Run workflow (rubro con nombre libre, región opcional).

## Publicaciones a pedido (no van en el calendario)

- **Cumpleaños** (`instagram/cumpleanos.py`, datos `data/cumpleanos.json`): diseño propio colorido
  (degradado rosado-naranja-amarillo, portada "cupón de regalo"), encabezado "Solo por cumplir años".
  Revisar los beneficios con búsqueda web antes de cada publicación (cambian seguido). Rubro `Cumpleaños`.
- **Black Friday** (`instagram/blackfriday.py`, datos `data/blackfriday-2026.json`): solo ofertas con
  **descuento real ≥ 15%** contra el precio habitual previo (historial de SoloTodo) y en su mínimo; descartar
  errores de precio. Vuelos: % informado por la aerolínea, indicado como no verificado. Estilo negro/amarillo.
  Publicado en 2 partes (rubro `Black Friday`, región `1` o `2`). Repetir la verificación en cada evento.

- **Cajas de compensación** (`scraper/cajas.py` → `data/cajas.json`; `instagram/cajas.py`): beneficios para afiliados
  (no son con tarjeta; no van a la web). Encabezado "Descuentos para afiliados - MES AÑO", una imagen por categoría con
  un recuadro por caja (5 mejores). Las 4 cajas se leen desde la nube; La Araucana desde
  beneficios.laaraucana.cl (su API `/pbn/bff/content/ecosystem`), porque www.laaraucana.cl bloquea la nube. De Caja 18 y Los Héroes solo se muestran los de todo Chile o la RM; sin beneficios de pensionados.
  Color propio: degradado con los colores de las 4 cajas (azul, azul marino, verde azulado, naranjo), con los dibujos
  del mes encima; portada con los logos oficiales (`instagram/logos/`). Publicar con rubro `Cajas`.

## Mapa por comuna (`web/mapa.html`, publicado el 29-dic-2026 en /mapa.html)

- Mapa de la región con el número de descuentos por comuna; al tocar una comuna se abre el mapa de calles con un pin
  por local (pedido del dueño) y la lista abajo. Los pines que se tapan se juntan en un círculo con la cantidad. Filtros: día
  (parte en hoy), rubro (parte en Restaurantes) e institución. Usa los mismos datos de la web.
- Solo cuenta en cada comuna los descuentos que el banco ubica ahí; los de toda la región o todo Chile/online van
  aparte, bajo la lista. No se inventan ubicaciones. "Mi ubicación" se calcula en el celular y no se envía a ningún lado.
- Fuera de Google (`noindex`) y sin link desde la web. No se bloquea a quien no viene de Instagram: se puede saltar y
  deja fuera a seguidores. El link iría solo en la biografía o por mensaje, nunca en las descripciones.
- Al pie va un aviso (pedido del dueño): solo tienen pin los descuentos con dirección exacta, comuna y región, o cuyo
  local se identificó; los demás están en la lista.
- Los nombres de comunas son HTML con fondo propio, no texto SVG: el celular del dueño (Android, modo oscuro forzado por
  el navegador) recolorea la página y el texto SVG quedaba blanco sobre blanco. Probar cambios visuales también con
  Chromium `--blink-settings=forceDarkModeEnabled=true`.
- **"Comenta MAPA"** (dic-2026): dos automatizaciones de Meta Business Suite (Mensajes → Automatizaciones; gratis), "Respuesta a
  comentario - mapa" y "Palabras clave personalizadas - Mapa", envían el link a quien comente o escriba "mapa". No comprueban
  si sigue la cuenta, solo lo piden (ManyChat lo hace, pero de pago). Las descripciones de los carruseles piden seguir la
  cuenta y comentar MAPA (`LLAMADO_MAPA` en `instagram/generar.py`, menos Delivery), sin el link. Si se apagan, quitar esa frase.
- Límites comunales: `web/data/comunas.json`, generado una vez con `scripts/generar-comunas.py`.
- Calles: MapLibre (`web/vendor/`) + OpenFreeMap (gratis, sin clave). Si no carga, los pines se ven sobre el borde.
- **Pines** (`scraper/locales.py` → `web/data/locales.json`): cada banco guarda las direcciones en `locales`; se buscan en
  el extracto de Chile de OpenStreetMap, no en Nominatim (corta las búsquedas masivas). El pin debe caer en la comuna
  informada. La dirección manda sobre las coordenadas del Banco de Chile (más de la mitad caen en otra comuna). Lo
  aproximado lleva borde punteado; lo que no se encuentra va en "Sin ubicación exacta". Dic-2026: 64% con pin; BCI e
  Itaú son los más bajos porque solo informan la comuna. `data/ubicaciones.json` recuerda lo ya buscado.

## Forma de trabajar

- Mostrar una muestra de las imágenes antes de publicar algo nuevo; publicar solo cuando el dueño lo pida.
- Probar con fechas simuladas: `python -m instagram.programar --hoy AAAA-MM-DD` (sin token, solo genera).
- Commits en español, en `main`; el repositorio es público.
- El dueño debe encender su computador el día 1 de cada mes (Santander y BancoEstado).
