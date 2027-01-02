# Guía de uso de Slidesong

Slidesong convierte una canción y tus fotos de Immich en un vídeo en el que las fotos siguen a la letra. Le das la
canción y le dices de quién y de cuándo son las fotos; propone una foto para cada plano; tú la revisas y ajustas;
y hace el vídeo.

*English version: [user-guide.md](user-guide.md).*

## Inicio
- **Nuevo vídeo**: ponle un título y elige su tipo, *Fotos de Immich* o *Mis imágenes* (ver
  [Con tus propias imágenes](#con-tus-propias-imágenes)); no se puede cambiar después. Luego vienen la canción y las fotos.
- Cada tarjeta dice en qué paso está el proyecto y qué toca después («Subir el MP3», «Sugerir fotos», «Revisar el
  montaje», «Ver el vídeo»…). Las versiones de un proyecto salen justo detrás de él.
- **El PC de la GPU** (arriba a la derecha), si lo hay: *listo*, *ocupado* (lo nuevo espera a que termine) o
  *apagado* (los trabajos se hacen en el servidor, más despacio).
- **Aprendizaje**: lo que la app ha aprendido de tus correcciones (ver [Aprendizaje](#aprendizaje)).
- **Copia de seguridad**: descarga una copia de todo (ver [Copias de seguridad](#copias-de-seguridad)).
- El idioma (English / Español) se elige arriba.

Un proyecto tiene cuatro pasos, en las pestañas de arriba: **① Canción → ② Fotos → ③ Montaje → ④ Vídeo**. Puedes ir
y volver; la app abre cada proyecto donde tiene sentido.

## ① Canción
1. **Subir MP3** (también WAV, M4A, OGG y FLAC).
2. Pega la **letra**, una frase por línea. Las etiquetas de Suno como `[Chorus]` o `[Bridge – Intimate]` marcan las
   partes de la canción: la app las usa para el ritmo y las transiciones. Entre paréntesis, solo es una etiqueta el
   nombre de una parte, como `(Estribillo)` o `(Verso 2)`, también con la forma de cantarla, como
   `(Estribillo, suave)`; cualquier otra línea, como `(oh, oh, oh)` o `(Puente, río y camino)`, se canta. Las marcas de
   repetición en una línea aparte, como `(x2)` o `(bis)`, no se cuentan como letra. Si una etiqueta se toma por letra,
   ponla entre corchetes.
3. **Idioma**: el de la canción, detectado a partir de la letra; cámbialo si se equivoca.
4. **Analizar la canción**: busca el ritmo y el momento de cada frase (un par de minutos) y divide la canción en
   planos.

Después, **Sincronizada** enseña cada frase con su momento, cómo se entiende (traducción al inglés y qué foto la
ilustraría) y en qué planos cae. El icono de subtítulo junto a una frase la pone escrita en el vídeo (con
«Subtítulos: Elegidas» en ② Fotos). Si cambias la letra o el MP3, vuelve a analizar: las fotos que habías elegido
pasan a los planos nuevos del mismo momento.

Un momento marcado con **≈** no se ha oído con claridad en la canción: es una estimación. Si lo están la mitad o
más, no se ha podido sincronizar la letra: comprueba que es la que se canta, y el idioma, y vuelve a analizar.

## ② Fotos
Qué fotos puede usar la app y cómo se cuenta la historia. Luego, **Sugerir fotos**.

- **Quién sale**: las personas (de Immich) del vídeo. Sin nadie elegido, cuentan todas las fotos de esas fechas.
- **Cuándo**: las fechas (atajos: este verano, últimos 6 meses, todo un año).
- **Tema** (opcional): da prioridad a las fotos que encajen (*playa, navidad, cumpleaños…*).
- **Evitar** (opcional): las fotos que se parezcan a esto bajan mucho (*playa, piscina…*).
- **Álbum de Immich** (opcional): sus fotos tienen prioridad. Útil para preparar antes una bandeja de fotos en
  Immich.
- **Fotos sensibles** (sin camiseta, en bañador, en pañal, en el baño…, según las etiquetas de las fotos):
  *proponer y avisar*, *evitarlas* (solo si no hay nada mejor) o *no proponerlas nunca*.
- **Ritmo**: *pausado* (frases cortas comparten foto), *normal* (más o menos una foto por frase), *rápido* (dos por
  frase).
- **Orden de las fotos**: *por fecha, flexible* (una foto puede moverse unos días para encajar mejor; *Margen de
  fechas* dice cuántos, o *Otro…* para poner los que quieras), *estricto* o *libre*.
- **Movimiento de cámara**: *tranquilo*, *normal* o *dinámico*.
- **Vídeos**: sin vídeos, algunos (en torno al 8 % de los planos, 15 % como mucho) o bastantes (en torno al 20 %,
  35 % como mucho): trozos cortos de tus vídeos de Immich, sin sonido. La app los pone sobre todo en los estribillos y
  las partes con más fuerza, nunca dos seguidos ni en el primer o el último plano (los que fijas tú se quedan donde los
  pones), y solo donde un vídeo encaja casi tan bien como una foto. Como Immich casi nunca sabe quién sale en un vídeo,
  también entran los demás vídeos de los días en que hay fotos de tus personas (uno en el que Immich solo ha reconocido
  a otras personas casi nunca se sugiere).
- **Texto al empezar** sobre el primer plano, y **Subtítulos**: no, todas las frases o las que elijas.
- **Aprendizaje**: usar lo que la app ha aprendido de tus correcciones, o empezar desde cero en este proyecto.
  **Ajustes de este proyecto** afina cuánto cuenta cada cosa aquí.
- **Quitadas de este vídeo**: las fotos que sacaste con *No usar*; toca una para recuperarla.

La calidad de las fotos y el aviso de foto sensible necesitan el análisis de fotos del worker con GPU, que es
opcional. Sin él no se reconoce ninguna foto como sensible: revisa tú el montaje.

El panel de la derecha resume el vídeo (planos con foto, fijadas, vídeos, avisos) y las **fotos candidatas**:
cuántas hay y cuántas están analizadas con la GPU (calidad y etiquetas). Si cambias ajustes después de sugerir, te
lo recuerda: **Volver a sugerir** respeta las fotos que fijaste y puede cambiar las demás. Si el PC de la GPU está
ocupado, al sugerir se espera a que termine (10 minutos como mucho), para que las fotos se analicen antes. Si al
acabar quedan fotos sin analizar, dice cuántas.

Mientras dura un paso largo, una barra bajo el título enseña cómo va y permite cancelarlo.

### Con tus propias imágenes
Para un vídeo que no va de tus fotos de Immich (una canción para compartir por ahí, con la letra en pantalla), elige
**Mis imágenes** al crearlo. En ② Fotos, sube unas cuantas, arrástralas o pega la dirección de una imagen de internet;
con un par basta. Immich no se usa.

- El **ritmo** pasa a *Por partes*: una imagen por cada parte de la canción (según sus etiquetas `[Verse]`,
  `[Chorus]`…), dividida si es larga. Las imágenes se turnan en cuanto las añades y los **Subtítulos** se activan.
- En ③ Montaje, **Cambiar imagen** pone en un plano la que quieras (y la fija); cámara, transiciones y subtítulos
  funcionan como siempre. **Repartir de nuevo** las vuelve a turnar, respetando los planos fijados.
- Las imágenes se guardan con el proyecto (y en sus copias de seguridad). Antes de compartir un vídeo, comprueba que
  puedes usarlas.

## ③ Montaje
Todos los planos en tarjetas, agrupados por partes de la canción, con su frase. Pulsa un plano para abrirlo en el
editor (un panel lateral en el ordenador, la pantalla entera en el móvil).

- **Mostrar**: todos, *con aviso*, *fijados*, *vídeos*, *con subtítulo*. **Revisar avisos** te lleva por los planos
  que conviene mirar: una foto sensible, la misma foto (o una muy parecida) dos veces, un movimiento que pixelaría.
- **Tamaño**: tarjetas con letra, o solo fotos.
- La barra de arriba es la canción: pulsa una parte para ir a sus planos.
- La cabecera de cada parte dice de qué fecha a qué fecha van sus fotos y se queda a la vista al bajar; cada
  plano lleva la fecha de su foto.

**En el editor del plano**
- **Ver plano con música**: unos segundos de ese plano tal como quedará.
- **Cambiar foto**: el selector (abajo). **No usar**: quita la foto de este vídeo y pone otra.
- **Fijar** (📌): mantiene esta foto al volver a sugerir. Fijar también da sus avisos por revisados.
- **Intercambiar con otro plano**: luego pulsa el otro plano. **Pegar enlace de Immich**: pone la foto que copiaste
  en Immich.
- **Unir con la anterior**: este plano deja su foto y la del anterior dura hasta aquí, como un solo plano (🔗 en la
  tarjeta). Une tantos seguidos como quieras; **Separar** en cualquiera de ellos le devuelve su foto, y los que van
  unidos después siguen con él.
- **Duración**: − y + mueven el corte con el plano siguiente un tiempo de la música (el siguiente se alarga o se
  acorta lo mismo); un plano de vídeo no dura más que su vídeo (si el trozo elegido ya no cabe, empieza antes y te lo dice). **Partir en dos** lo corta en el tiempo más cercano a
  la mitad, y la segunda mitad lleva otra foto. Cambiar el ritmo vuelve a hacer los planos (y te avisa).
- **Por qué esta foto**: los motivos (la frase nombra un lugar o un mes, sonriendo, favorita, del álbum…) y sus
  avisos.
- **Misma ráfaga**: otras fotos del mismo momento; un toque para usar otra.
- **Cámara**: el encuadre (acercándose, alejándose, barrido, foto entera, foto de álbum, dos fotos de álbum, díptico
  con la siguiente o con otra foto) y **cuánto se mueve** (el verde es seguro; amarillo y rojo piden más resolución
  de la que tiene la foto). Las fotos de álbum llevan un texto a mano (mes y año por defecto; puedes escribir el
  tuyo).
- **Transición** al plano siguiente: automática (con su motivo) o la que elijas.
- **Ficha de la foto**: fecha, lugar, personas, lo que ve la IA y su calidad. En un vídeo, reprodúcelo y usa *Empezar
  aquí* para elegir el trozo que usa el plano.
- **Subtítulo en este plano** (con «Subtítulos: Elegidas»): escribe en el vídeo las frases del plano.
- **Más**: deshacer / rehacer y otras acciones.

**Cambiar foto (el selector)**
- Busca (*playa, nieve, tarta…*) o pega un enlace de Immich. La búsqueda encuentra también vídeos (si el proyecto
  los usa) y, con **Alguna** de las personas, los demás vídeos de los días en que hay fotos de tus personas. Los
  vídeos más cortos que el plano salen al final.
- **Fechas**: las de esta parte de la canción (de la primera a la última de sus otras fotos, con el margen que elijas antes y
  después), misma época, ± 2 semanas, ± 2 meses, cualquier fecha o el álbum del proyecto. **Personas**: quién tiene
  que salir; con varias, eliges si basta **Alguna** (lo normal) o tienen que salir **Todas**, en cada plano.
  **Ordenar por**: mejor para este plano, más bonitas, más cerca de la fecha, más recientes, más antiguas.
- Filtros: ocultar las ya usadas, ocultar las sensibles, solo favoritas, verticales u horizontales, fotos o vídeos.
- **Las que encajan** enseña las fotos que van con la frase; **Ver todas**, todas las de esas fechas y personas.
- Arriba, las fotos de la misma ráfaga.

Cualquier cambio se puede deshacer (Ctrl Z / Ctrl Mayús Z, o las flechas de arriba).

## ④ Vídeo
- **Vista previa rápida**: 360p, para revisar el montaje en un par de minutos.
- **Vídeo final**: 1080p, 2K o 4K a 60 fps. Los tiempos que indica son con el PC de la GPU; sin él tarda más. Si
  quedan planos con aviso, te lo dice antes.
- **Exportar para editar**: un zip para DaVinci Resolve, Premiere o Kdenlive (un clip por plano, las fotos, la
  canción, la línea de tiempo y las transiciones); dentro, un README explica cómo abrirlo.
- Los vídeos hechos salen en la lista: verlos, descargarlos o borrarlos. Si cambias el montaje después de un
  vídeo, te avisa de que ese vídeo ya no está al día.

## Proyectos: versiones y bloqueo
En el menú **⋯** del proyecto:
- **Crear una versión nueva…**: una copia de todo el montaje (canción, fotos, encuadres, textos, ajustes), sin sus
  vídeos, para probar otra cosa sin tocar el original.
- **Bloquear (terminado)…**: lo guarda tal cual: se puede ver y hacer vídeos, pero no cambiar. *Desbloquear…* pide
  confirmación.
- **Copia de seguridad…** de este proyecto, y **Borrar el proyecto** (las fotos de Immich nunca se tocan).

## Aprendizaje
Cada corrección (cambiar una foto, *No usar*, fijar) le enseña a la app qué te importa: sonrisas, nitidez, la letra,
las favoritas… La página **Aprendizaje** (desde Inicio) enseña:
- **Lo aprendido** y si se está usando: solo se aplica cuando acierta tus elecciones claramente mejor que los
  ajustes de fábrica. **Aprender de nuevo** / **Empezar de cero…**.
- **Cuánto cuenta cada cosa**: de *nada* a *mucho más*, para todos los proyectos. Cada proyecto puede reajustarlo en
  ② Fotos → *Ajustes de este proyecto*.
- **Tus correcciones**, para quitar las que fueron una prueba o un error, y **Proyectos**, para elegir cuáles
  enseñan a la app.

De qué va un vídeo (verano, nieve, playa) es cosa de cada proyecto: su tema, sus fechas y *Evitar*.

## Copias de seguridad
**Copia de seguridad** (Inicio, o el menú ⋯ de un proyecto) descarga un zip con los proyectos, su historial de
deshacer y sus canciones, lo aprendido y el análisis de las fotos; si quieres, también los vídeos hechos. Las fotos
siguen en Immich. Para restaurarla, mira el README.

## Atajos de teclado (montaje)
| Teclas | Acción |
|---|---|
| ← → · J K | Plano anterior / siguiente |
| Intro | Abrir el plano |
| Esc | Cerrar |
| C | Cambiar la foto |
| X | No usar esta foto |
| F | Fijar / soltar |
| P | Ver el plano con música |
| Ctrl Z / Ctrl Mayús Z | Deshacer / rehacer |
| ? | Ver los atajos |

## Consejos
- Elige solo a las personas de las que va el vídeo: las fotos en las que solo salen otros cuentan menos.
- Escribe la letra con las etiquetas de sección de Suno: las transiciones siguen la estructura de la canción.
- Las frases que nombran un mes, una estación, un lugar o a una persona atraen fotos que encajan.
- Haz una vista previa antes del vídeo final, y fija las fotos de las que estés seguro antes de volver a sugerir.
- Sin el PC de la GPU todo funciona salvo analizar fotos nuevas (calidad y etiquetas), y los vídeos tardan más.
