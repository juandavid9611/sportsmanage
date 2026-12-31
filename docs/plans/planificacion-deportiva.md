# Plan: Planificación Deportiva en SportsManage

Auditado sobre `origin/develop` (9519c00, 30 dic 2026). Solo leí código: no corrí la app ni las pruebas. Al aprobarlo, este texto pasa a `docs/plans/planificacion-deportiva.md` en un worktree nuevo.

## 1. Decisiones que necesito de ti
1. **Coordinador: permiso asignable por categoría, no un rol nuevo.** Cada persona tiene un solo rol por categoría, y uno nuevo le cerraría pantallas que piden "jugador" o "entrenador". Conserva su rol y se le suma "revisa planificación".
2. **Jugadores: ven la sesión en cuanto se aprueba** (decisión de Daniel, 30 dic 2026). El club puede ocultarlas en Ajustes. Nunca ven borradores ni comentarios de revisión.
3. **Entrega semanal: domingo 8:00 p. m.**, hora del club, editable.
4. **Entrenar sin aprobación: sí**, con aviso.
5. **Macrociclo aprobado como requisito: no.**
6. **Diagramas: tabla propia, no S3.** El código indica que los archivos del bucket actual se leen públicamente con el enlace, y un diagrama puede llevar nombres de menores. La tabla además guarda sesión y diagrama en una sola operación. El costo de ambas sería bajo a este volumen; el límite es 400 KB por diagrama.
   - Simulación con 40 fichas y 10 pasos: 65 KB; con trazos a mano, 162 KB (45 KB comprimido).
7. **Sesiones de otro autor:** propongo que solo el autor edite y que el admin pueda reasignarlas si un entrenador se va.

## 2. Lo que confirmé en el código
- Se puede borrar una sesión aprobada, y cualquier entrenador de la categoría puede editar, borrar o enviar la de otro.
- La API entrega a un jugador borradores y comentarios; solo la pantalla los oculta.
- Un admin puede aprobar su propia sesión. No hay avisos al enviar ni al revisar.
- El lienzo de la pizarra no bloquea el desplazamiento táctil: la página puede moverse al dibujar.
- **Nuevo:** el permiso por categoría no revisa si la membresía está desactivada. Alguien activo en otra categoría conservaría el acceso. Va en un PR aparte porque afecta toda la app.
- **Nuevo:** volver a crear una membresía la sobrescribe completa; hay que cuidar que no borre el permiso de coordinador.
- **Nuevo:** guardar una sesión rehace sus ejercicios solo con los campos conocidos. Una pestaña vieja borraría los campos nuevos si no lo evitamos.

## 3. Donde tu documento choca con el código o consigo mismo
- **Etiquetas MD:** con partidos cada 7 días, "la distancia menor" da MD+3 el tercer día, pero tu tabla espera MD-4. Propongo usar MD+ solo en los días 1 y 2, y MD-n después. Tu ejemplo de 4 días sigue igual.
- **Lista resumida:** las reglas de la API prohíben quitar campos de una respuesta existente. Agrego `view=summary` para la web nueva; el filtro para jugadores sí se aplica siempre.
- **`parallel-worktrees.md`** es histórico: basta un `git worktree` normal.
- **Zona horaria:** el calendario usa Bogotá fija, aunque el club tiene zona propia. Planificación usará la del club; no cambio el calendario.
- **`team_owner`** hoy crea y revisa sesiones, pero el diseño lo reserva para torneos. Lo conservo y no le doy permisos nuevos.

## 4. Datos
- `SeasonPlan`: temporada, modelo de juego, objetivos, períodos y mesociclos, cada uno con su estado.
- `Microcycle`: fechas, tipo, objetivo, partido, días y carga. Se consulta por plan y por categoría + fecha.
- `TrainingTask`: biblioteca personal, del club y plantillas. Usar una tarea crea una copia.
- `PlanReview`: historial de entregas, decisiones y comentarios con respuesta y "resuelto".
- `TrainingDiagram`: un diagrama por registro, comprimido, con `schemaVersion`. Los actuales se siguen leyendo donde están, sin migración masiva.
- `TrainingSession`: solo campos opcionales nuevos (microciclo, evento, partes, carga, evaluación, versión) y un índice por categoría + fecha.
- MD no se guarda: se calcula desde los partidos de `Event`. Al entregar queda una copia para avisar si el partido cambia.
- Plazo, visibilidad y excepción de autoaprobación van en la configuración del club.

## 5. API y permisos
- Rutas nuevas: `/season-plans`, `/microcycles`, `/training-tasks`, `/plan-reviews`, `/training-diagrams`. Solo clubes, con validación de cuenta y categoría.
- Acciones: `submit`, `review` y `new-version`. Entregar la semana cambia microciclo y sesiones juntos; un doble clic no duplica nada.
- Al pedir ajustes, solo las sesiones señaladas vuelven al entrenador. Una sesión de un paquete no se envía suelta.
- Al guardar se compara la versión: si otro cambió el plan responde 409 y la web conserva lo escrito.
- Capacidad `planning:review` por categoría. Con pruebas de que no abre finanzas, tienda ni usuarios.

## 6. Pantallas
- Inicio ("tu próximo paso"), Temporada, Mesociclo, Semana, Sesión, Biblioteca, Bandeja del coordinador y Modo cancha.
- En celular, la semana es una lista de días y mover una tarea también funciona con botones, no solo arrastrando.

## 7. Fases y PRs (cada uno pequeño, hacia `develop`)
**Fase 1. Base segura**
- 1a. Autoría, borrado, filtro de jugadores, autoaprobación y lista resumida.
- 1b. Membresías desactivadas (aparte).
- 1c. Permiso de coordinador y su asignación por el admin.
- 1d. Tabla de diagramas, `schemaVersion` y lector de formatos viejos con ejemplos fijos.

**Fase 2. Semana y entrega**
- 2a. Tablas `Microcycle` y `PlanReview`, índice de sesiones y cálculo de MD.
- 2b. Tablero semanal, plantillas de 2 a 5 sesiones, copiar semana y sesión vinculada al evento.
- 2c. Entrega, revisión parcial, comentarios y bandeja.
- 2d. Avisos en la app y recordatorios. 2e. PDF de semana y sesión.

**Fase 3. Pizarra y biblioteca**
- 3a. Separar la pizarra en módulos con pruebas, sin cambiar su comportamiento, y medir rendimiento.
- 3b. Campos, divisiones, material y formaciones. 3c. Flechas curvas, capas y táctil.
- 3d. Biblioteca y 20 tareas originales "por validar", que revisas antes de publicar.

**Fase 4. Temporada:** 4a. datos y entrega; 4b. asistente y línea de tiempo; 4c. PDF.

**Fase 5:** 5a. animación; 5b. video; 5c. carga real y tablero; 5d. modo cancha.

## 8. Riesgos
- **Recordatorios:** el cron de pagos no sirve para el domingo por la noche. Propongo una tarea aparte cada hora que revise el plazo de cada club y no repita avisos.
- **Correo:** requiere plantillas en Courier. Empiezo con avisos dentro de la app.
- **Video MP4:** depende del navegador. Mediabunny (MPL-2.0) se puede usar respetando su licencia; si no hay soporte, ofrezco PNG o PDF por pasos. Pruebo compatibilidad antes de comprometerlo.
- **Pizarra SVG:** solo propongo `react-konva` si la medición con 40 elementos y 10 pasos falla en tablet.
- **Infraestructura:** las tablas se despliegan primero, y los PR de `api/` e `infra/` necesitan la aprobación de Juanda.

## 9. Cómo se comprueba cada fase
- `make api-test`, `make infra-synth`, `npm run test`, `npm run lint` y `npm run build`, más revisión en escritorio, tablet y celular.
- Casos de tu sección 7: MD, carga con desviación 0, permisos, otro club, otra categoría, doble envío, conflicto de versión y diagramas viejos.
- Al cerrar cada fase: guía corta para probar como entrenador y como coordinador en la demo local.

**Primer paso al aprobar:** worktree nuevo, este plan en `docs/plans/` y el PR 1a.
