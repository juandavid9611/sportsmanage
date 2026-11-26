// Inventario de la tienda del club. El formulario de producto ya no pide cantidad (Daniel, 2026-11-25): los
// productos nuevos se crean con un inventario "sin límite" y la tienda no muestra cuántos quedan. La API sigue
// descontando el inventario en cada orden, así que un producto viejo con inventario real lo conserva.

export const UNLIMITED_STOCK = 100000;

// ¿Se muestra "Disponible: N"? Solo cuando el inventario es real (no el "sin límite").
export function showsStock(available) {
  return Number(available) < UNLIMITED_STOCK;
}
