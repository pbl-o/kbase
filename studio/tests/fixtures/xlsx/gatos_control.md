# Archivo de Control de Datos Felinos

Este documento sirve para validar la correcta lectura y extracción de información desde las planillas ficticias `gatos_razas.xlsx`, `gatos_cuidados.xlsx` y `gatos_preguntas.xlsx`.

## 1. 15 Datos Verificables

1. **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `A2`
   * **Valor esperado:** `Siamés`
2. **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `D3`
   * **Valor esperado:** `6.0 - 9.5` (Peso adulto en kg del Maine Coon)
3. **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `B6`
   * **Valor esperado:** `Seal, blue, chocolate, lilac (patrones colorpoint, mitted, bicolor)` (Colores usuales del Ragdoll)
4. **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `A15`
   * **Valor esperado:** `Sagrado de Birmania`
5. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Alimentación` | **Celda:** `D5`
   * **Valor esperado:** `120` (Gramos diarios para Maine Coon)
6. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Alimentación` | **Celda:** `C10`
   * **Valor esperado:** `4` (Porciones al día para Sphynx)
7. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Alimentación` | **Celda:** `D18`
   * **Valor esperado:** Fórmula `=SUM(D4:D17)` (Total diario estimado en gramos: `980`)
8. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Salud` | **Celda:** `B5`
   * **Valor esperado:** `Vacuna triple felina` (Procedimiento para Siamés)
9. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Salud` | **Celda:** `C5`
   * **Valor esperado:** Fecha `2026-03-15` (formateada como `15-03-2026`)
10. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Salud` | **Celda:** `D6`
    * **Valor esperado:** `2` (Dosis o cantidad de desparasitación interna para Maine Coon)
11. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Notas` | **Celda:** `A6`
    * **Valor esperado:** `Nunca administrar paracetamol ni ibuprofeno humano a los felinos.`
12. **Archivo:** `gatos_cuidados.xlsx` | **Hoja:** `Notas` | **Celda:** `B12`
    * **Valor esperado:** `Revisar las uñas cada quince días para evitar que se encarnen.`
13. **Archivo:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda:** `A2` (combinada `A2:A5`)
    * **Valor esperado:** `Características de Razas`
14. **Archivo:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda:** `B2`
    * **Valor esperado:** `¿Cuál es el peso adulto habitual de un gato Maine Coon?`
15. **Archivo:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda:** `C10`
    * **Valor esperado:** `Recibió la vacuna triple felina el 15 de marzo de 2026.`

---

## 2. Celdas Vacías Intencionales (`gatos_razas.xlsx`)

* **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `D8`
  * **Detalle:** Celda vacía correspondiente a la columna `Peso adulto (kg)` para la raza `Azul Ruso`.
* **Archivo:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celda:** `B11`
  * **Detalle:** Celda vacía correspondiente a la columna `Colores usuales` para la raza `Scottish Fold`.

*(Nota adicional de estructura: en `gatos_cuidados.xlsx`, las hojas `Alimentación` y `Salud` también contienen filas completamente vacías intercaladas entre los registros: filas `8` y `13` en `Alimentación`, y filas `9` y `14` en `Salud`).*

---

## 3. Preguntas Sin Respuesta (`gatos_preguntas.xlsx`)

1. **Archivo:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda de pregunta:** `B5` | **Celda vacía de respuesta:** `C5`
   * **Pregunta:** `¿Qué rasgo físico distingue al Scottish Fold?`
2. **Archivo:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda de pregunta:** `B9` | **Celda vacía de respuesta:** `C9`
   * **Pregunta:** `¿Cuál es la ración diaria recomendada para un gato Burmés?`

---

## 4. Contradicción Detectada

* **Ubicación de la afirmación contradictoria:** `gatos_preguntas.xlsx` | **Hoja:** `Preguntas Frecuentes` | **Celda:** `C3` (respuesta a la pregunta `B3`: *"¿Qué tamaño alcanza el gato Persa en su etapa adulta?"*)
  * **Texto en `gatos_preguntas.xlsx` (`C3`):** `"El gato Persa es de tamaño gigante y supera fácilmente los 12 kg en la adultez."`
* **Dato real en la planilla base:** `gatos_razas.xlsx` | **Hoja:** `Razas de Gatos` | **Celdas:** `C4` y `D4` (fila de la raza `Persa`)
  * **Valores en `gatos_razas.xlsx`:** Tamaño `Mediano` (`C4`) y Peso adulto `3.5 - 5.5` kg (`D4`).
