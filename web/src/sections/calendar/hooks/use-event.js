import dayjs from 'dayjs';
import { useMemo } from 'react';

// ----------------------------------------------------------------------

export function useEvent(events, selectedWorkspace, selectEventId, selectedRange, openForm) {
  const currentEvent = events.find((event) => event.id === selectEventId);

  const defaultValues = useMemo(
    () => ({
      id: '',
      title: '',
      location: '',
      description: '',
      // No pick: the event shows the colour of its category.
      color: '',
      allDay: false,
      start: selectedRange ? selectedRange.start : dayjs(new Date()).format(),
      end: selectedRange ? selectedRange.end : dayjs(new Date()).format(),
      category: '',
      competitionId: '',
      opponent: '',
      group: selectedWorkspace,
    }),
    [selectedRange, selectedWorkspace]
  );

  if (!openForm) {
    return { undefined };
  }

  if (currentEvent) {
    // The form edits the picked colour, not the shown one (a category colour is not a pick).
    // Absent optional fields stay valid form values (a competition match may have no end).
    return {
      ...defaultValues,
      ...currentEvent,
      location: currentEvent.location ?? '',
      description: currentEvent.description ?? '',
      end: currentEvent.end ?? currentEvent.start,
      color: currentEvent.pickedColor || '',
    };
  }

  return defaultValues;
}
