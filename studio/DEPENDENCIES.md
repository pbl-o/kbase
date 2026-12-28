# Dependencias de ejecución
<!-- @37 CA11 -->
Requieren mantención y parches, y pueden quedar sin soporte: se revisan de forma constante.

| Paquete | Versión | Uso | Última revisión | Resultado |
| --- | --- | --- | --- | --- |
| defusedxml | 0.7.1 | protege la lectura de XML | 2026-12-17 | sin fallas conocidas |
| et-xmlfile | 2.0.0 | indirecta: la exige openpyxl | 2026-12-17 | sin fallas conocidas |
| openpyxl | 3.1.5 | lee archivos .xlsx | 2026-12-17 | sin fallas conocidas |

## Soporte y riesgo (al 2026-12-17)
- openpyxl: riesgo alto. Última versión estable del 2024-06-28; su responsable escribió en 2024 que no hay equipo y que lo mantiene en su tiempo libre. Falla anterior: CVE-2017-5992 (XXE), corregida en 2.4.2. Se publica sin procedencia verificable.
- defusedxml: riesgo medio. Última versión estable del 2021-03-08 y un responsable; existe 0.8.0rc2. Último commit del 2023-10-25.
- et-xmlfile: riesgo medio. Versión del 2024-10-25 y un responsable. Se publica sin procedencia verificable.

`uv.lock` fija el hash de cada paquete: detecta un archivo cambiado después, no uno malicioso desde el origen.

## Revisión
Una vez al mes, en cada spec del studio, antes de la entrega al repo privado y de inmediato ante un aviso de seguridad.
1. Versiones nuevas en PyPI y avisos de seguridad en GitHub Advisories y Snyk.
2. Actividad del proyecto: versiones, respuestas del responsable, anuncios de cierre.
3. Si hay parche: `uv lock --upgrade-package <paquete>`, todos los tests y actualizar esta tabla. El motor usa dos puntos de openpyxl fuera de su API documentada, `ws._cells` y `openpyxl.xml.functions.fromstring`: si falla un test de contrato, revisarlos primero.
4. Si no hay cambios: actualizar la fecha y el resultado.

## Si una queda sin soporte o con una falla sin parche
1. Con una falla que afecte la lectura, dejar de aceptar archivos hasta resolverla.
2. Reemplazar `wiki_studio/xlsx_engine.py` por otro módulo con la misma función `extract`, y pasar `tests/test_37_xlsx_contract.py` sin cambiarlo. `tests/test_37_xlsx_engine.py` describe límites de openpyxl: se rehace con el motor nuevo.
3. Actualizar `ALLOWED_BY_FILE` en `tests/test_36_boundaries.py`, `pyproject.toml`, `uv.lock` y la tabla de este documento.
4. Alternativas: un motor propio con la biblioteca estándar, o `python-calamine`, que no entrega fórmulas y por eso no pasaría todos los tests.
