import { localDay } from 'src/utils/training-week';
import { seasonAt } from 'src/utils/training-season';

import { useGetSeasons } from 'src/actions/season-plans';

// The youngest categories (the season says so) work without loads.
export function useSimpleStage(workspaceId, coachId, date) {
  const { seasons } = useGetSeasons(workspaceId);
  return seasonAt(seasons, coachId, localDay(date || Date.now()))?.stage === 'initiation';
}
