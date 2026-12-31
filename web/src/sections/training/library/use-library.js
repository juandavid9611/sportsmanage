import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

import { isTrainingReviewer } from 'src/utils/training-session-access';

import { CONFIG } from 'src/config-global';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTask, useGetTaskLibrary } from 'src/actions/training-tasks';

import { useAuthContext } from 'src/auth/hooks';

import { templateTasks } from './template-tasks';

// ----------------------------------------------------------------------

export function useTemplates() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage || i18n.language;
  return useMemo(() => templateTasks(language, CONFIG.pendingTrainingTemplates), [language]);
}

// Everything the person can use, each task with its `favorite`, and who they are for the permissions.
export function useLibrary() {
  const { user } = useAuthContext();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  const templates = useTemplates();
  const { tasks, favorites, libraryLoading, libraryError } = useGetTaskLibrary(workspaceId);

  return useMemo(
    () => ({
      tasks: [...tasks, ...templates].map((task) => ({ ...task, favorite: favorites.includes(task.id) })),
      who: { userId: user?.id, reviewer: isTrainingReviewer(workspaceRole) },
      role: workspaceRole,
      workspaceId,
      libraryLoading,
      libraryError,
    }),
    [favorites, libraryError, libraryLoading, tasks, templates, user?.id, workspaceId, workspaceRole]
  );
}

// One task with its drawing, wherever it comes from.
export function useTask(id) {
  const { selectedWorkspace } = useWorkspace();
  const template = useTemplates().find((item) => item.id === id);
  const { task, taskLoading, taskError } = useGetTask(selectedWorkspace?.id, template ? null : id);
  return { task: template || task, taskLoading, taskError };
}
