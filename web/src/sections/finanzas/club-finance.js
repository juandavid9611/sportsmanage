// Finanzas del CLUB (decisión de Daniel, 2026-11-18): cuentas, egresos y presupuesto son del club,
// no de cada categoría. Las ve y maneja cualquiera que sea admin de AL MENOS UNA categoría del club,
// y se ven igual sin importar en qué categoría esté parado. Cada egreso / ítem guarda la categoría
// (`workspace_id`) donde se creó: sirve de etiqueta y de filtro opcional ("Todas" por defecto).
//
// Reglas puras (sin React) para probarlas con `node --test`.

export const ALL_CATEGORIES = 'all';

// workspaces = las categorías del usuario en la cuenta activa (GET /workspaces, cada una con su `role`).
export function isClubFinanceAdmin(workspaces) {
  return (workspaces || []).some((workspace) => workspace?.role === 'admin');
}

// Categorías para los selectores, ordenadas por nombre. `allWorkspaces` (todas las de la cuenta) si
// ya cargó; si no, las del usuario.
export function financeCategories(allWorkspaces, workspaces) {
  const source = allWorkspaces?.length ? allWorkspaces : workspaces || [];
  return [...source]
    .filter((workspace) => workspace?.id)
    .sort((a, b) => (a.name || '').localeCompare(b.name || '', 'es', { sensitivity: 'base' }));
}

export function categoryName(categories, workspaceId) {
  if (!workspaceId) return '';
  return (categories || []).find((category) => category.id === workspaceId)?.name || '';
}

// Filas de una categoría ('all' o vacío = todas). `key` = campo de la categoría en la fila
// (`workspace_id` en finanzas, `group` en los cobros).
export function filterByCategory(rows, categoryId, key = 'workspace_id') {
  if (!categoryId || categoryId === ALL_CATEGORIES) return rows || [];
  return (rows || []).filter((row) => row?.[key] === categoryId);
}

// Categoría por defecto del formulario: la de la fila al editar; si no, la actual (si es del club);
// si no, la primera disponible.
export function defaultCategoryId({ current, selectedId, categories }) {
  if (current) return current;
  const ids = (categories || []).map((category) => category.id);
  if (selectedId && (!ids.length || ids.includes(selectedId))) return selectedId;
  return ids[0] || '';
}

// Reemplaza en `selection` ({itemId: quantity}) solo los ítems de `itemIds` por lo que traiga
// `incoming`; el resto de categorías queda igual. ("Copiar mes anterior" con un filtro puesto.)
export function replaceSelectionFor(selection, incoming, itemIds) {
  const ids = new Set(itemIds || []);
  const next = {};
  Object.entries(selection || {}).forEach(([itemId, quantity]) => {
    if (!ids.has(itemId)) next[itemId] = quantity;
  });
  Object.entries(incoming || {}).forEach(([itemId, quantity]) => {
    if (ids.has(itemId)) next[itemId] = quantity;
  });
  return next;
}

// Cuerpo del PUT /budget-quantities con SOLO las líneas que cambiaron frente a lo guardado (0 = quitar
// del mes). El presupuesto es de todo el club: mandar también lo que no se tocó podría pisar lo que
// otro admin guardó entretanto en otra categoría. Solo ítems activos (igual que selectionToPayload).
export function changedQuantityLines(selection, savedSelection, items) {
  return (items || [])
    .filter((item) => item.is_active)
    .filter(
      (item) => (Number(selection?.[item.id]) || 0) !== (Number(savedSelection?.[item.id]) || 0)
    )
    .map((item) => ({ item_id: item.id, quantity: Number(selection?.[item.id]) || 0 }));
}
