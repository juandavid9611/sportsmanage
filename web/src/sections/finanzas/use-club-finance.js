import { useMemo } from 'react';

import { useWorkspace } from 'src/workspace/workspace-provider';

import { categoryName, financeCategories, isClubFinanceAdmin } from './club-finance';

// ----------------------------------------------------------------------
// Finanzas del club (ver club-finance.js): quién puede entrar y las categorías del club para el
// filtro "Categoría" y el campo categoría de los formularios. NO depende de la categoría en la que
// esté parado el usuario, salvo `selectedWorkspaceId`, que solo es el valor por defecto al crear.

export function useClubFinance() {
  const { workspaces, workspacesLoading, allWorkspaces, selectedWorkspace, previewRole } =
    useWorkspace();

  return useMemo(() => {
    const categories = financeCategories(allWorkspaces, workspaces);
    return {
      // Un admin que previsualiza la app como coach/jugador no ve Finanzas (igual que el resto del menú).
      isFinanceAdmin: !previewRole && isClubFinanceAdmin(workspaces),
      financeAccessLoading: !!workspacesLoading,
      categories,
      categoryNameOf: (workspaceId) => categoryName(categories, workspaceId),
      selectedWorkspaceId: selectedWorkspace?.id || '',
    };
  }, [workspaces, workspacesLoading, allWorkspaces, selectedWorkspace?.id, previewRole]);
}
