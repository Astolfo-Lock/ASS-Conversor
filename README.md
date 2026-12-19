# Conversor A.S.S. v31.1 bilingüe

[English documentation](README.en.md) | [Descargar la última versión](https://github.com/Astolfo-Lock/ASS-Conversor/releases/latest)

Convierte videos en paquetes de sprays para Left 4 Dead 2. Los paquetes se usan con el sistema base A.S.S. de Workshop.

## Usar el conversor

1. Instala Python 3.10 o posterior si todavía no lo tienes. Extrae el ZIP del conversor en una carpeta donde puedas escribir.
2. Abre `Crear_spray_A.S.S.cmd`. La primera vez crea `.venv` dentro de la carpeta del conversor y descarga allí PyQt6 y Pillow automáticamente. En los siguientes inicios reutiliza esas dependencias. Elige un video. Si FFmpeg ya está en el PATH o en la carpeta del proyecto, el programa lo detecta. Puedes indicar su ubicación en **Rutas** o aceptar la descarga al exportar.
3. En **Vista previa**, elige **Inicio** y **Fin** en segundos, o usa **Marcar inicio** y **Marcar fin** a partir de la posición de reproducción. El ajuste **Final del video** toma el final de la fuente. La reproducción del conversor se detiene al llegar al fin del tramo.
4. Mueve la barra de reproducción al fotograma deseado y pulsa **Usar fotograma actual**. Puedes escribir el tiempo manualmente. La portada se toma de los fotogramas exportados y conserva el ajuste visual que elegiste. Con **Primer fotograma**, la portada sale del inicio del tramo.
5. Marca **Exportar sin audio** para crear un VPK sin WAV ni caché de sonido. Si eliges audio externo, se recorta en el mismo intervalo de tiempo que el video y se rellena con silencio hasta completar el tramo si termina antes.
6. Elige un modo de campaña y pulsa **Crear VPK**. Los archivos se guardan en **Sprays exportados** dentro de esta carpeta. La estimación en MiB se actualiza al cambiar el tramo, la resolución, los FPS, el modo o el audio.


## Compresión de animaciones

**Comprimir VTF** se activa por defecto para animaciones con un lado mayor de 256 o 512 px. Usa DXT1 en texturas opacas y DXT5 si hay transparencia. Desmarca la casilla para exportar en RGBA8888. La estimación utiliza el peso de DXT1 y puede quedar por debajo del tamaño real si hay transparencia.

La compresión conserva la resolución, los FPS, el WAV y el tamaño en campaña. La miniatura de **Sprays guardados** se genera como textura RGBA8888. En una prueba con el mismo tramo y audio de «angeles» (10,5 s a 512 px y 30 FPS), el VPK pasó de 343,87 MB a 42,80 MB con DXT1, un ahorro del 87,55 %.
## Modos en campaña

- **Una vez y quitar el spray** reproduce el tramo y lo retira al terminar.
- **Una vez y dejar el último fotograma** reproduce el tramo y deja la imagen final visible.
- **Repetir en bucle** vuelve a iniciar el tramo y su audio en cada vuelta.

Cada jugador puede reemplazar su spray al colocar otro. La base limpia los sprays al cambiar de mapa, al reiniciar la ronda o cuando sale su dueño.

## Instalar y usar los sprays

**Crear VPK** guarda el spray en **Sprays exportados**. **Crear e instalar** además copia ese mismo VPK a `left4dead2/addons` con el juego cerrado. También puedes instalar el VPK a mano o suscribirte a un paquete de sprays compatible en Workshop.

Con el sistema base A.S.S. v25 o posterior activo, abre una campaña local y escribe `!astolfomenu` en el chat. La lista se arma con los paquetes activos cuando carga el mapa. Si hay varias páginas, usa `!astolfomenu 2` para abrir la segunda.

- `!astolfoelegir 3` selecciona el spray número 3.
- `!astolfoasignar 2 3` guarda el spray número 3 en el espacio 2 de tu rueda. `!astolfoasignar 2 0` devuelve ese espacio a la asignación automática.
- `!astolfospray` coloca el spray seleccionado sobre la superficie a la que apuntas.
- En **Opciones → Teclado/ratón → Editar teclas/botones**, la sección **Biblioteca A.S.S.** permite asignar teclas a la rueda numerada y a colocar sprays.

Con la base bilingüe v31 o posterior, espera a que Steam termine de cargar las suscripciones antes de abrir una campaña local. La biblioteca y los controles se inicializan automáticamente al entrar a la campaña. Vuelve a **Biblioteca A.S.S.** en el menú principal, pulsa un número de la rueda y elige un spray para ese espacio. Al regresar de la lista, el espacio muestra la miniatura elegida. La asignación se guarda cuando vuelves a una campaña local. Los paquetes antiguos sin miniatura VGUI muestran una marca de selección en la rueda y su nombre en la lista. La biblioteca admite hasta 48 sprays, en páginas de cuatro.

Pulsa **Modo de reproducción** en la tarjeta de cualquier spray para elegir una vez, bucle o conservar el último fotograma. La preferencia se aplica y se guarda por spray y jugador al regresar a campaña. También puedes configurarla directamente en campaña con `!astolfomodo 1 bucle`, `!astolfomodo 1 una` o `!astolfomodo 1 final`, usando el número de `!astolfomenu`. El conversor v31 incluye siempre el último fotograma y permite sugerir un modo predeterminado.

Usa `!reloadsprays` para actualizar manualmente el catálogo. Si deseas los controles predeterminados, `!reloadsprays teclas` asigna F6 para colocar el spray y F7 para abrir la rueda, y guarda esos bindings en el `config.cfg` normal del juego. La configuración manual desde las opciones también funciona. La base actual no requiere instalar `astolfo_preview_init.cfg` ni añadirlo a autoexec.

Si quitas un spray asignado a la rueda, su espacio se asigna automáticamente mientras ese paquete esté ausente.

El conversor exporta solamente el VPK del spray. La base A.S.S. se instala por separado desde Workshop. Si usaste el conversor anterior y conservas `left4dead2/addons/astolfosprayssystem.vpk`, desactiva esa copia local en **Complementos** para usar la base de Workshop.

## Idioma del conversor

Cambia entre Español e English con el selector superior del conversor. El programa recuerda tu elección.

## Idioma del mod en L4D2

El mod bilingüe detecta el idioma del cliente al cargar una campaña. Puedes elegir manualmente con `!asslang es`, `!asslang en` o volver a la detección automática con `!asslang auto`. Regresa a la biblioteca para ver los cambios.

Con la base v32, abre **Biblioteca A.S.S. > Textos del spray** para mostrar u ocultar los avisos al seleccionar y colocar sprays. Ejecuta `!reloadsprays teclas` una vez para actualizar los atajos de versiones anteriores.
