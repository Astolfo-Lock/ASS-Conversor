# Conversor A.S.S. v24

El conversor incluye la base v24 de A.S.S. para Left 4 Dead 2. Los paquetes y el catálogo siguen usando VPK, VGUI y VScript.

## Usar el conversor

1. Con Python 3.10 o posterior, instala las dependencias mediante `python -m pip install -r requirements.txt`.
2. Abre `Crear_spray_A.S.S.cmd` y elige un video. Si FFmpeg ya está en el PATH o en la carpeta del proyecto, el programa lo detecta. Puedes indicar su ubicación en **Rutas** o aceptar la descarga al exportar.
3. En **Vista previa**, elige **Inicio** y **Fin** en segundos, o usa **Marcar inicio** y **Marcar fin** a partir de la posición de reproducción. El ajuste **Final del video** toma el final de la fuente. La reproducción del conversor se detiene al llegar al fin del tramo.
4. Mueve la barra de reproducción al fotograma deseado y pulsa **Usar fotograma actual**. Puedes escribir el tiempo manualmente. La portada se toma de los fotogramas exportados y conserva el ajuste visual que elegiste. Con **Primer fotograma**, la portada sale del inicio del tramo.
5. Marca **Exportar sin audio** para crear un VPK sin WAV ni caché de sonido. Si eliges audio externo, se recorta en el mismo intervalo de tiempo que el video y se rellena con silencio hasta completar el tramo si termina antes.
6. Elige un modo de campaña y pulsa **Crear VPK**. Los archivos se guardan en **Sprays exportados** dentro de esta carpeta. La estimación en MiB se actualiza al cambiar el tramo, la resolución, los FPS, el modo o el audio.


## Compresión de animaciones

**Comprimir VTF** se activa por defecto para animaciones con un lado mayor de 256 o 512 px. Usa DXT1 en texturas opacas y DXT5 si hay transparencia. Desmarca la casilla para exportar en RGBA8888. La estimación utiliza el peso de DXT1 y puede quedar por debajo del tamaño real si hay transparencia.

La compresión conserva la resolución, los FPS, el WAV y el tamaño en campaña. Las miniaturas de Biblioteca y F7 se generan como texturas RGBA8888. En una prueba con el mismo tramo y audio de «angeles» (10,5 s a 512 px y 30 FPS), el VPK pasó de 343,87 MB a 42,80 MB con DXT1, un ahorro del 87,55 %.
## Modos en campaña

- **Una vez y quitar el spray** reproduce el tramo y lo retira al terminar.
- **Una vez y dejar el último fotograma** reproduce el tramo y deja la imagen final visible.
- **Repetir en bucle** vuelve a iniciar el tramo y su audio en cada vuelta.

Cada jugador puede reemplazar su spray al colocar otro. La base limpia los sprays al cambiar de mapa, al reiniciar la ronda o cuando sale su dueño.

## Probar en Left 4 Dead 2

**Crear e instalar** y **Rutas → Actualizar Biblioteca** usan la base experimental del conversor. Con el juego cerrado, estas acciones reemplazan la base local de A.S.S. y su CFG de inicio por la base incluida. **Crear VPK** solo exporta el spray a esta carpeta.

La base v24 admite paquetes A.S.S. anteriores. El VPK base de esta carpeta trae el catálogo vacío. Puedes instalar paquetes compatibles y ejecutar **Actualizar Biblioteca** para incorporarlos.

La v24 evita que seleccionar una tarjeta de spray abra también el espacio que queda debajo. **Volver** en el catálogo y en **Configurar teclas** regresa a la rueda. Desde la pantalla principal de la Biblioteca, pulsa **Esc** para volver al menú de L4D2. En campaña, la rueda A.S.S. usa miniaturas o números y los espacios vacíos quedan en silencio.
