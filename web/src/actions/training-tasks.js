import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------

const ENDPOINT = endpoints.trainingTasks;

const url = (path, workspaceId) => `${ENDPOINT}${path}?workspace_id=${workspaceId}`;

const revalidate = () => mutate((key) => typeof key === 'string' && key.startsWith(ENDPOINT));

// ----------------------------------------------------------------------

// My tasks and the ones the club published, without their drawings, and the ids of my favourites.
export function useGetTaskLibrary(workspaceId) {
  const { data, isLoading, error } = useSWR(workspaceId ? url('', workspaceId) : null, fetcher);
  return useMemo(
    () => ({
      tasks: data?.tasks || [],
      favorites: data?.favorites || [],
      libraryLoading: isLoading,
      libraryError: error,
    }),
    [data, error, isLoading]
  );
}

export function useGetTask(workspaceId, id) {
  const { data, isLoading, error } = useSWR(workspaceId && id ? url(`/${id}`, workspaceId) : null, fetcher);
  return useMemo(() => ({ task: data || null, taskLoading: isLoading, taskError: error }), [data, error, isLoading]);
}

export const fetchTask = (id, workspaceId) => fetcher(url(`/${id}`, workspaceId));

// ----------------------------------------------------------------------

export async function createTask(body, workspaceId) {
  const res = await axios.post(url('', workspaceId), body);
  await revalidate();
  return res.data;
}

export async function updateTask(id, body, workspaceId) {
  const res = await axios.put(url(`/${id}`, workspaceId), body);
  await revalidate();
  return res.data;
}

export async function deleteTask(id, workspaceId) {
  await axios.delete(url(`/${id}`, workspaceId));
  await mutate(url('', workspaceId));
}

// `share`: 'private' | 'proposed' | 'club'
export async function shareTask(id, share, workspaceId) {
  const res = await axios.put(url(`/${id}/share`, workspaceId), { share });
  // A task that goes back to its coach is no longer readable: the answer is only its id, and the page leaves.
  if (res.data.name) await mutate(url(`/${id}`, workspaceId), res.data, { revalidate: false });
  await mutate(url('', workspaceId));
  return res.data;
}

export async function setFavoriteTask(id, favorite, workspaceId) {
  await mutate(
    url('', workspaceId),
    async (library) => {
      await axios.put(url(`/${id}/favorite`, workspaceId), { favorite });
      return { ...library, favorites: withFavorite(library, id, favorite) };
    },
    {
      optimisticData: (library) => ({ ...library, favorites: withFavorite(library, id, favorite) }),
      rollbackOnError: true,
      revalidate: false,
    }
  );
}

const withFavorite = (library, id, favorite) => {
  const others = (library?.favorites || []).filter((item) => item !== id);
  return favorite ? [...others, id] : others;
};
