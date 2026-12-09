Copia de los crates `parser` y `csgoproto` de demoparser (https://github.com/LaihoE/demoparser, etiqueta
v0.42.2, la misma versión que el paquete de Python demoparser2 que usaba la app), con licencia MIT
(LICENSE-demoparser.txt).

Cambios respecto al original, solo para compilar sin red ni herramientas extra:
- quitados `csgoproto/build.rs` y `parser/build.rs`: regeneraban `protobuf.rs` y `maps.rs` clonando el
  repositorio GameTracking-CS2 y con `protoc`; esos archivos ya vienen generados en `src/`;
- quitados `csgoproto/src/main.rs` (el generador), los Cargo.lock y la demo de prueba de 58 MB.
