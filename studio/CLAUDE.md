# CLAUDE.md — Wiki studio
<!-- @36 CA3 -->
- Unidad encapsulada: no importa ni lee nada de fuera de esta carpeta. Sus tests deben pasar con la carpeta copiada sola.
- El código no depende del tema de la wiki. Los ejemplos y los tests usan solo contenido ficticio.
- Los tests nunca usan la red ni proveedores reales.
- Los roles y sus capacidades viven solo en `wiki_studio/roles.py`. La autorización se decide en el servidor; ningún rol viene del cliente.
- Toda llamada a un modelo pasa por el gateway propio del studio. Mientras no exista, no se llama a ningún modelo.
- Ninguna dependencia nueva sin un plan aprobado por una persona. Sin secretos en git, logs ni mensajes.
- Identificadores en inglés; textos al usuario en español de Chile.
- Las dependencias de ejecución requieren mantención y pueden quedar sin soporte: revisarlas según `DEPENDENCIES.md` una vez al mes, en cada spec y ante un aviso de seguridad. <!-- @37 CA11 -->
