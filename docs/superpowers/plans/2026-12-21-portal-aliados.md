# Portal de aliados (comerciales y de salud): diagnóstico y plan por fases

## 1. Diagnóstico (monorepo `sportsmanage`, `origin/develop`; jmanage-web está desactualizado)
- Stack: `api/` FastAPI 3.12 en Lambda + DynamoDB (una tabla por entidad, `account_id_index`), `web/` React 18 + Vite + Minimal UI v6 (Vercel), `infra/` CDK. Cambios en api/infra los revisa Juanda (CODEOWNERS).
- Auth: Cognito (un User Pool, Amplify en el web). El JWT solo identifica (`sub`); los roles salen en cada request de la tabla Memberships (`USER#sub` / `ACCOUNT#a#WORKSPACE#w`), nunca de los claims.
- Roles: jerarquía `admin > coach > user` (`auth.py`); `PermissionChecker` (cuenta) y `WorkspacePermissionChecker`. El código nuevo verifica capabilities (`core/capabilities.py`, hoy solo `finance:manage`).
- Precedente clave: `team_owner` es un rol externo de tier 0 que solo pasa donde se le nombra, se invita con un `InvitationKind` propio y en el web tiene su propia navegación (`layout.jsx`: `activeRole === 'team_owner'`).
- Tienda: Product (price, price_sale, available, publish, category, imágenes por S3 presign, combos 2027 con número de camiseta) y Order (estados pending→processing→completed/cancelled, `history` de eventos, stock reservado, notificación `order_status_changed`). Cada pedido crea un PaymentRequest (cobro). Todo está acotado por `account_id`.
- Notificaciones: `notification_orchestator` (in-app DDB + email Courier + push OneSignal). Perfiles: Users (teléfono, EPS, RH, contacto de emergencia).
- No existe nada de consentimiento ni de log de auditoría: se crea de cero.

## 2. Modelo de datos propuesto
- `Partner` (nivel plataforma): id, nombre, tipo `comercial|salud`, logo, estado. Es multi-club.
- `PartnerLink`: partner_id + account_id + estado. El admin de cada club activa o desactiva su vínculo: así "decide qué clubes ve".
- Usuario aliado: usuario de Cognito con una Membership por club con rol `aliado_comercial` o `aliado_salud` y `partner_id`. Debe ser un email distinto al de los usuarios del club.
- Productos de aliado: se reutilizan la tabla, el esquema, las reglas y el formulario de Product, con dueño `partner#<id>` en vez del club. Pausar = `publish: draft`.
- Pedidos de aliado: se reutiliza Order con `kind: partner_request`, `partner_id` (GSI nuevo) y `payment_mode: coordinado` (no se crea cobro; queda listo para una pasarela). Estados: recibido=pending, en preparación=processing, listo/entregado=completed, cancelado=cancelled.
- Salud (tablas nuevas, con PITR y RETAIN): `RehabCase` (remisión + proceso), `RehabSession` (asistió/faltó/canceló), `HealthConsent` (versión, fecha, revocación) y `HealthAccessLog` (append-only: quién vio o editó, cuándo y qué).

## 3. Roles y permisos
- Los roles nuevos (tier 0, como `team_owner`) no pasan ningún guard existente de admin/coach/user. Se cubre con un test que recorre todas las rutas.
- Capabilities nuevas: `partner:shop` (sus productos y pedidos), `partner:health` (solo los casos remitidos a su partner y con consentimiento vigente), `health:read` (club: admin y, según tu decisión, coaches de la categoría).
- El aliado comercial nunca llega a endpoints `/health/*` y el de salud nunca llega a `/partner-shop/*`.

## 4. Fases (un PR por fase hacia `develop`, infra primero)
- F1. Roles y auth: Partner, PartnerLink, `PartnerKind` de invitación (reusa InvitationService y su email); login en `/aliados/login` con la misma pantalla de Amplify (recuperación de contraseña incluida); admin en `/dashboard/aliados` (crear/invitar, activar/desactivar, clubes); navegación propia por rol.
- F2. Tienda de aliados: el aliado gestiona en `/aliados/productos` y `/aliados/pedidos` (+ cambio de estado); los jugadores usan `/dashboard/beneficios` (filtro por empresa, pedir) y "Mis pedidos"; el admin ve `/dashboard/aliados/pedidos`; notificación al jugador cuando cambia el estado. Al pedir, el jugador autoriza compartir su nombre, equipo y contacto con el aliado.
- F3. Fisioterapia + consentimiento: "Remitir a Motion Lab" desde el perfil del jugador; el jugador acepta en `/dashboard/mi-rehabilitacion/consentimiento` y luego ve su proceso; la fisio usa `/aliados/remitidos` y `/aliados/remitidos/:id` (una sola pantalla móvil: datos, sesiones con un toque, estado y notas). Se registra cada lectura y cada escritura.
- F4. Tableros y alertas: resumen del aliado (pedidos del mes, top productos, total), tablero del club `/dashboard/fisioterapia` (estado, % de sesiones, faltas, regreso), alerta inmediata por falta y alerta por X días sin actualizar (job diario en `scheduled_handler`).
- Transversal: textos en es-CO, diseño mobile-first, script de seeds (`api/migrations/seed_partners.py`: 4 aliados y jugadores ficticios, solo dev, dry-run por defecto) y tests de permisos en `api/tests/partners/`.

## 5. Decisiones que necesito de ti
- ¿Mismo User Pool de Cognito con login separado (recomendado) o un pool aparte?
- ¿Qué roles del club ven los procesos de salud: solo admin, o también el coach de la categoría del jugador?
- Para menores de 18 años, la Ley 1581 exige la autorización del representante legal: ¿el consentimiento lo da el acudiente? (hoy no guardamos fecha de nacimiento).
- ¿El texto legal del consentimiento lo redactan ustedes/abogado? Yo lo dejo versionado con un borrador.
- ¿Valor por defecto de X días sin actualización (propongo 7)?

## 6. Supuestos tomados al empezar (2026-12-21), a confirmar
Las decisiones de la sección 5 no se respondieron; se siguió con estos valores, fáciles de cambiar:
- Mismo User Pool de Cognito, login separado en `/aliados/login`.
- Procesos de salud: solo el admin del club los ve (lo más estricto); abrirlo a coaches es una capability más.
- Menores de 18: el consentimiento guardará quién lo otorga (jugador o acudiente, con nombre y documento).
- Texto legal del consentimiento: borrador versionado, a validar por el club o su abogado.
- Alerta por falta de actualización: 7 días.

## 7. Estado
- F1 (roles + auth + gestión desde el admin): PR#6.
- F2, F3, F4: pendientes.
