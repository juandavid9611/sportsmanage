import { toast } from 'sonner';
import { useTranslation } from 'react-i18next';
import { useMemo, useState, useCallback } from 'react';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Avatar from '@mui/material/Avatar';
import Button from '@mui/material/Button';
import Divider from '@mui/material/Divider';
import Tooltip from '@mui/material/Tooltip';
import { alpha } from '@mui/material/styles';
import Checkbox from '@mui/material/Checkbox';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { useRouter } from 'src/routes/hooks';

import { toParticipationPatch } from 'src/utils/club-event-view';
import { canEditStats, isForbiddenError } from 'src/utils/stat-permissions';

import { patchParticipation } from 'src/actions/club-events';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetEngagementRoster, useGetEngagementTournaments } from 'src/actions/engagement';

import { Iconify } from 'src/components/iconify';

import { IncrementerButton } from './components/incrementer-button';

// ----------------------------------------------------------------------------
// The attendance card lists users only (a guest never has an attendance
// record). A coach can only call up a player with no account yet through
// "Torneos del Club" (src/actions/engagement.js), when this event is a match
// of a club competition (its `competitionId` and call-ups). This surfaces
// those guest call-ups here too, with the same goals/assists/incidents
// controls the attendance card has (each one writes ONE field of the guest's
// participation, `guest#<roster entry id>`), so this screen stops
// under-reporting who was actually convocado — the roster and the call-up
// themselves still get edited over there.

const STATUS_LABEL_KEY = { starter: 'label_starter', sub: 'label_substitute' };

// Matches the API's own 0-99 range on the generous side, and the increment
// button never needs to go further for a single match.
const MAX_STAT_VALUE = 20;

// Stable reference: a fresh `[]` each render would rebuild the roster (and the
// guestCalled memo below) on every render.
const NO_USERS = [];

// `clubEvent`: the details view model (toClubEventView).
export function ClubEventGuestCallUps({ clubEvent }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { selectedWorkspace, workspaceRole } = useWorkspace();
  const workspaceId = selectedWorkspace?.id;
  // Mirrors the API's own restriction (admin/coach only) — a player who
  // reaches this page would otherwise see live stat controls that 403.
  const canEdit = canEditStats(workspaceRole);

  const eventId = clubEvent?.id;
  const competitionId = clubEvent?.competitionId || null;
  const callUps = clubEvent?.callUps;

  const { tournaments } = useGetEngagementTournaments(competitionId ? workspaceId : null);

  // No real players needed to join here — only guest entries are shown.
  const { roster } = useGetEngagementRoster(competitionId, NO_USERS, workspaceId);
  const tournament = tournaments.find((item) => item.id === competitionId);

  const [localEntries, setLocalEntries] = useState({});
  const [savingIds, setSavingIds] = useState({});

  const guestCalled = useMemo(() => {
    if (!callUps?.length) return [];
    const entriesById = new Map(callUps.map((entry) => [entry.roster_entry_id, entry]));
    return roster
      .filter((player) => player.isGuest)
      .map((player) => ({ player, entry: entriesById.get(player.id) }))
      .filter(({ entry }) => entry?.called_up);
  }, [roster, callUps]);

  // Clears a single field's local override, letting the row fall back to
  // whatever the server/SWR cache has for it — used both to drop a stale
  // optimistic value after a successful save (so another admin's edit shows
  // up on revalidation) and to undo it after a failed one.
  const clearLocalField = useCallback((playerId, field) => {
    setLocalEntries((prev) => {
      const playerOverrides = { ...prev[playerId] };
      delete playerOverrides[field];
      return { ...prev, [playerId]: playerOverrides };
    });
  }, []);

  const handleStatChange = useCallback(
    async (player, entry, field, newValue) => {
      if (!canEdit) return;
      setLocalEntries((prev) => ({
        ...prev,
        [player.id]: { ...prev[player.id], [field]: newValue },
      }));
      setSavingIds((prev) => ({ ...prev, [player.id]: true }));
      try {
        await patchParticipation(
          eventId,
          entry.personId,
          toParticipationPatch(field, newValue),
          workspaceId
        );
        // The patch already revalidated the event cache, so the real value
        // is on its way in — drop the optimistic override instead of
        // leaving it to shadow a change someone else makes afterwards.
        clearLocalField(player.id, field);
      } catch (error) {
        toast.error(
          t(isForbiddenError(error) ? 'label_stats_admin_coach_only' : 'label_error_updating_player')
        );
        console.error(error);
        clearLocalField(player.id, field);
      } finally {
        setSavingIds((prev) => {
          const next = { ...prev };
          delete next[player.id];
          return next;
        });
      }
    },
    [canEdit, eventId, workspaceId, t, clearLocalField]
  );

  if (!competitionId || guestCalled.length === 0) return null;

  return (
    <Card sx={{ mt: 3 }}>
      <Stack
        direction="row"
        alignItems="center"
        justifyContent="space-between"
        gap={1.5}
        sx={{ px: 2.5, py: 2, bgcolor: (theme) => alpha(theme.palette.grey[500], 0.04), flexWrap: 'wrap' }}
      >
        <Stack direction="row" alignItems="center" spacing={1.5}>
          <Iconify icon="mdi:account-question" width={20} sx={{ color: 'warning.main' }} />
          <Box>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>
              {t('label_guest_call_ups_title')}
            </Typography>
            <Typography variant="caption" sx={{ color: 'text.secondary' }}>
              {t('label_guest_call_ups_subtitle', { tournament: tournament?.name || t('label_club_tournaments') })}
            </Typography>
          </Box>
        </Stack>

        <Button
          size="small"
          variant="soft"
          endIcon={<Iconify icon="eva:arrow-ios-forward-fill" width={16} />}
          onClick={() => router.push(paths.dashboard.clubTournaments)}
        >
          {t('label_view_in_club_tournaments')}
        </Button>
      </Stack>

      <Divider />

      <Stack divider={<Divider sx={{ mx: 2.5 }} />}>
        {guestCalled.map(({ player, entry }) => (
          <GuestCallUpRow
            key={player.id}
            player={player}
            entry={{ ...entry, ...localEntries[player.id] }}
            canEdit={canEdit}
            saving={!!savingIds[player.id]}
            onChange={(field, value) => handleStatChange(player, entry, field, value)}
          />
        ))}
      </Stack>
    </Card>
  );
}

// ── GuestCallUpRow ────────────────────────────────────────────────────

function GuestCallUpRow({ player, entry, canEdit, saving, onChange }) {
  const { t } = useTranslation();
  const disabled = !canEdit || saving;

  return (
    <Stack
      direction={{ xs: 'column', sm: 'row' }}
      alignItems={{ xs: 'flex-start', sm: 'center' }}
      spacing={2}
      sx={{ px: 2.5, py: 1.5, flexWrap: 'wrap' }}
    >
      <Box sx={{ position: 'relative' }}>
        <Avatar sx={{ width: 36, height: 36, fontSize: '0.85rem', fontWeight: 700 }}>
          {player.name?.charAt(0)}
        </Avatar>
        {entry.mvp && (
          <Box
            sx={{
              position: 'absolute',
              bottom: -2,
              right: -2,
              width: 14,
              height: 14,
              borderRadius: '50%',
              bgcolor: 'warning.main',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              border: '2px solid',
              borderColor: 'background.paper',
            }}
          >
            <Iconify icon="solar:star-bold" width={7} sx={{ color: 'common.white' }} />
          </Box>
        )}
      </Box>

      <Stack sx={{ minWidth: 0, flexGrow: 1 }}>
        <Typography variant="body2" noWrap sx={{ fontWeight: 700 }}>
          {player.name}
        </Typography>
        <Chip
          label={t('label_no_account')}
          size="small"
          color="warning"
          variant="soft"
          sx={{ height: 18, fontSize: '0.6rem', fontWeight: 700, alignSelf: 'flex-start', mt: 0.25 }}
        />
      </Stack>

      {canEdit && (
        <>
          {/* Goals + assists incrementers */}
          <Stack spacing={0.5}>
            <Stack direction="row" alignItems="center" spacing={0.5}>
              <Iconify icon="mdi:soccer" width={11} sx={{ color: 'primary.main', flexShrink: 0 }} />
              <IncrementerButton
                name="goals"
                quantity={entry.goals || 0}
                disabledDecrease={disabled || (entry.goals || 0) <= 0}
                disabledIncrease={disabled || (entry.goals || 0) >= MAX_STAT_VALUE}
                onIncrease={() => onChange('goals', (entry.goals || 0) + 1)}
                onDecrease={() => onChange('goals', (entry.goals || 0) - 1)}
              />
            </Stack>
            <Stack direction="row" alignItems="center" spacing={0.5}>
              <Iconify icon="mdi:shoe-cleat" width={11} sx={{ color: 'warning.main', flexShrink: 0 }} />
              <IncrementerButton
                name="assists"
                quantity={entry.assists || 0}
                disabledDecrease={disabled || (entry.assists || 0) <= 0}
                disabledIncrease={disabled || (entry.assists || 0) >= MAX_STAT_VALUE}
                onIncrease={() => onChange('assists', (entry.assists || 0) + 1)}
                onDecrease={() => onChange('assists', (entry.assists || 0) - 1)}
              />
            </Stack>
          </Stack>

          {/* Incidents */}
          <Stack direction="row" alignItems="center" spacing={0.25}>
            <Tooltip title={t('label_mvp')}>
              <Checkbox
                size="small"
                color="warning"
                checked={!!entry.mvp}
                disabled={disabled}
                icon={<Iconify icon="solar:star-outline" width={16} />}
                checkedIcon={<Iconify icon="solar:star-bold" width={16} />}
                onClick={() => onChange('mvp', !entry.mvp)}
                sx={{ p: 0.5 }}
              />
            </Tooltip>
            <Tooltip title={t('label_late_arrival')}>
              <Checkbox
                size="small"
                color="info"
                checked={!!entry.late}
                disabled={disabled}
                icon={<Iconify icon="mdi:clock-alert-outline" width={16} />}
                checkedIcon={<Iconify icon="mdi:clock-alert" width={16} />}
                onClick={() => onChange('late', !entry.late)}
                sx={{ p: 0.5 }}
              />
            </Tooltip>
            <Tooltip title={t('label_yellow_card_singular')}>
              <Checkbox
                size="small"
                color="warning"
                checked={!!entry.yellowCard}
                disabled={disabled}
                icon={<Iconify icon="mdi:card-outline" width={16} />}
                checkedIcon={<Iconify icon="mdi:card" width={16} />}
                onClick={() => onChange('yellowCard', !entry.yellowCard)}
                sx={{ p: 0.5 }}
              />
            </Tooltip>
            <Tooltip title={t('label_red_card_singular')}>
              <Checkbox
                size="small"
                color="error"
                checked={!!entry.redCard}
                disabled={disabled}
                icon={<Iconify icon="mdi:card-remove-outline" width={16} />}
                checkedIcon={<Iconify icon="mdi:card-remove" width={16} />}
                onClick={() => onChange('redCard', !entry.redCard)}
                sx={{ p: 0.5 }}
              />
            </Tooltip>
          </Stack>
        </>
      )}

      {entry.lineup_status && (
        <Chip
          label={t(STATUS_LABEL_KEY[entry.lineup_status] || entry.lineup_status)}
          size="small"
          variant="outlined"
          sx={{ fontWeight: 700 }}
        />
      )}

      {entry.minutes > 0 && (
        <Typography variant="caption" sx={{ color: 'text.secondary', minWidth: 48, textAlign: 'right' }}>
          {entry.minutes}&apos;
        </Typography>
      )}
    </Stack>
  );
}
