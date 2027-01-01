import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState, useEffect, forwardRef, useCallback, useImperativeHandle } from 'react';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';

import { uuidv4 } from 'src/utils/uuidv4';

import { trailsOf } from './board/animation';
import { pitchLayout } from './board/pitches';
import { BoardToolbar } from './board/toolbar';
import { WIDE, Palette } from './board/palette';
import { boardToPng } from './board/export-image';
import { BoardSummary } from './board/board-summary';
import { FormationPicker } from './board/formation-picker';
import { MeasuredPitch, PitchBackground } from './board/pitch';
import { PITCH, EMPTY_ARRAY, PLAYER_TYPES } from './board/config';
import { ViewMenu, ArrangeMenu, ZoomButtons } from './board/menus';
import { undo, redo, record, EMPTY_HISTORY } from './board/history';
import { WHOLE, panBy, zoomBy, viewBoxOf, pointFromEvent } from './board/view';
import { ZoneShape, ArrowShape, TokenShape, DrawingShape } from './board/shapes';
import { clamp, handlesOf, stopShort, toViewBox, pathFromPoints, deleteBadgePoint } from './board/geometry';
import { Trails, Handles, Marquee, ZoneDraft, ArrowDraft, DeleteBadge, PolygonDraft } from './board/overlays';
import {
  LAYERS,
  snapTo,
  isEmpty,
  layersOf,
  unlockAll,
  createZone,
  resizeZone,
  withGroups,
  straighten,
  updateArrow,
  createArrow,
  createToken,
  resizeToken,
  rotateToken,
  updateToken,
  countLocked,
  copyElements,
  nearestToken,
  reshapeArrow,
  resolveLinks,
  alignElements,
  createPolygon,
  closesPolygon,
  patchElements,
  pasteElements,
  shiftElements,
  applyFormation,
  elementsInside,
  removeElements,
  reorderElement,
  DEFAULT_ZONE_LOOK,
  duplicateElements,
  distributeElements,
} from './board/model';

// ----------------------------------------------------------------------
// One drawing: what is on it lives in `value` ({ pitch, pitchMode, ...layers }), changes answer only its layers, and
// this component only keeps what the person is doing right now.
// The rest is in board/: model (what can be done to a drawing), geometry, view, history, shapes, overlays and toolbar.

// How the drawing is being looked at: never stored with it.
export const DEFAULT_SETTINGS = { snap: false, hidden: EMPTY_ARRAY, view: WHOLE };

// What was copied, to paste it in another step or another exercise.
let clipboard = null;

// The last look given to a zone, for the next ones: also in another step or another exercise.
let lastZoneLook = DEFAULT_ZONE_LOOK;

const PIECES = ['players', 'equipment', 'zones'];
const LINES = ['arrows'];

const NUDGE = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };

const isTyping = (target) =>
  ['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName) ||
  target?.isContentEditable ||
  !!target?.closest?.('[role="combobox"], [role="menu"], [role="listbox"], [role="dialog"]');

const drawsLines = (tool) => tool.startsWith('arrow_') || tool.startsWith('zone_') || tool === 'freehand';

export const TacticalBoard = forwardRef(
  (
    {
      value,
      // The step before, to see where each piece comes from.
      previous,
      onChange,
      onCollapse,
      onSettings,
      pitchControl,
      readOnly = false,
      expanded = false,
      summary = true,
      fileName = 'diagrama',
      settings = DEFAULT_SETTINGS,
    },
    ref
  ) => {
    const { t } = useTranslation();
    const svgRef = useRef(null);
    const toolbarRef = useRef(null);
    // Several boards can be open: the keyboard belongs to the last one touched.
    const activeRef = useRef(false);
    const pointersRef = useRef(new Map());
    const movedRef = useRef(false);
    const [tool, setTool] = useState('select');
    const [selection, setSelection] = useState(EMPTY_ARRAY);
    const [history, setHistory] = useState(EMPTY_HISTORY);
    // The pointer is down: { kind: 'move' | 'handle' | 'marquee' | 'zone' | 'freehand' | 'arrow' | 'tap' | 'pan' |
    // 'pinch', start, at, origin (the layers when it started), ... }
    const [gesture, setGesture] = useState(null);
    // Drawn tap by tap, with a preview up to the pointer.
    const [arrowStart, setArrowStart] = useState(null);
    const [polygonDraft, setPolygonDraft] = useState(null);
    const [preview, setPreview] = useState(null);
    // Without a keyboard there is no Shift: each tap adds to what was already chosen.
    const [multiple, setMultiple] = useState(false);
    const [zoneLook, setZoneLook] = useState(lastZoneLook);
    const [freehandColor, setFreehandColor] = useState('#212121');

    const { view, snap, hidden } = settings;
    const canMoveView = !!onSettings && (!readOnly || expanded);
    const pitchMode = value ? value.pitchMode : 'half';
    // Kept while the pitch does not change, so dragging a piece does not draw the field or the other pieces again.
    const pitchKey = JSON.stringify(value?.pitch || null);
    const pitch = useMemo(() => JSON.parse(pitchKey), [pitchKey]);
    const layout = useMemo(() => pitch && pitchLayout(pitch), [pitch]);
    const dims = layout?.dims || PITCH[pitchMode] || PITCH.half;
    const layers = layersOf(value);
    const { tokens, zones } = layers;
    const visible = Object.fromEntries(LAYERS.map((key) => [key, hidden.includes(key) ? EMPTY_ARRAY : layers[key]]));
    const everything = LAYERS.flatMap((key) => visible[key]);
    const single = selection.length === 1 ? everything.find((item) => item.id === selection[0]) : null;
    const selected = (kind) => (single && layers[kind].includes(single) ? single : undefined);
    // Only when nothing else is selected: their look changes for all at once.
    const inSelection = zones.filter((zone) => selection.includes(zone.id));
    const chosenZones = inSelection.length === selection.length ? inSelection : EMPTY_ARRAY;
    // One metre of the pitch, in percent.
    const meter = snap
      ? { x: 100 / (dims.width * dims.metersPerUnit), y: 100 / (dims.height * dims.metersPerUnit) }
      : undefined;

    const remember = (drawing = layers) => setHistory((prev) => record(prev, drawing));

    const change = (patch) => {
      if (!patch) return;
      remember();
      onChange?.({ ...layers, ...patch });
    };

    // A drag remembers the drawing once, when it starts to move; everything else is one step per change.
    const drag = (patch) => {
      if (!patch) return;
      if (!movedRef.current) remember(gesture.origin);
      movedRef.current = true;
      onChange?.({ ...layers, ...patch });
    };

    const setView = (next) => onSettings?.((prev) => ({ ...prev, view: next(prev.view) }));

    const pointAt = (evt) => pointFromEvent(svgRef.current.getBoundingClientRect(), evt, view);
    const snapped = (point) => ({ x: snapTo(point.x, meter?.x), y: snapTo(point.y, meter?.y) });
    // How many units of the board are `pixels` of the screen.
    const unitsOf = (pixels) => (pixels * dims.width) / view.zoom / svgRef.current.getBoundingClientRect().width;

    // An arrow or a free zone that starts on a piece uses its centre.
    const anchorAt = (point) => {
      const people = tool === 'arrow_link';
      const near = nearestToken(
        people ? visible.tokens.filter((item) => PLAYER_TYPES.includes(item.type)) : visible.tokens,
        point,
        dims,
        Math.max(16, unitsOf(people ? 22 : 12))
      );
      return near ? { x: near.x, y: near.y, tokenId: near.id } : snapped(point);
    };

    // ----------------------------------------------------------------------

    const cancelDrafts = () => {
      movedRef.current = false;
      setGesture(null);
      setArrowStart(null);
      setPolygonDraft(null);
      setPreview(null);
    };

    const paste = (copied) => {
      const copy = copied && pasteElements(layers, copied, uuidv4);
      if (!copy) return;
      change(copy.patch);
      setSelection(copy.ids);
    };

    const actions = {
      remove: () => {
        if (!selection.length) return;
        change(removeElements(layers, selection));
        setSelection(EMPTY_ARRAY);
      },
      selectAll: () => {
        setTool('select');
        setSelection(
          withGroups(
            visible,
            everything.map((item) => item.id)
          )
        );
      },
      duplicate: () => {
        const copy = duplicateElements(layers, selection, uuidv4);
        if (!copy) return;
        change(copy.patch);
        setSelection(copy.ids);
      },
      copy: () => {
        if (selection.length) clipboard = copyElements(layers, selection);
      },
      paste: () => paste(clipboard),
      group: () => change(patchElements(layers, selection, { groupId: uuidv4() })),
      ungroup: () => change(patchElements(layers, selection, { groupId: null })),
      lock: () => {
        change(patchElements(layers, selection, { locked: true }));
        setSelection(EMPTY_ARRAY);
      },
      unlock: () => change(unlockAll(layers)),
      align: (edge) => change(alignElements(layers, selection, edge)),
      distribute: (axis) => change(distributeElements(layers, selection, axis)),
      reorder: (toFront) => change(reorderElement(layers, selection[0], toFront)),
      travel: (step) => {
        const result = step(history, layers);
        if (!result) return;
        setHistory(result.history);
        setSelection(EMPTY_ARRAY);
        onChange?.(result.drawing);
      },
    };

    const clearBoard = () => {
      if (isEmpty(layers) || !window.confirm(t('label_confirm_clear_board'))) return;
      change({ tokens: [], arrows: [], zones: [], drawings: [] });
      setSelection(EMPTY_ARRAY);
    };

    const handleZoneLook = (patch) => {
      lastZoneLook = { ...(chosenZones.length ? { color: chosenZones[0].color, style: chosenZones[0].style || 'solid' } : zoneLook), ...patch };
      setZoneLook(lastZoneLook);
      if (chosenZones.length) change(patchElements(layers, selection, patch));
    };

    const handleFormation = (formation) => {
      change(applyFormation(layers, { ...formation, vertical: layout?.vertical }, uuidv4));
      setSelection(EMPTY_ARRAY);
    };

    const handleToolChange = (_, next) => {
      if (!next) return;
      setTool(next);
      setMultiple(false);
      cancelDrafts();
      setSelection(EMPTY_ARRAY);
    };

    const getPngDataUrl = useCallback(() => boardToPng(svgRef.current, dims), [dims]);

    const handleExportImage = async () => {
      const link = document.createElement('a');
      link.href = await getPngDataUrl();
      link.download = `${fileName}.png`;
      link.click();
    };

    useImperativeHandle(ref, () => ({ getPngDataUrl }), [getPngDataUrl]);

    // ----------------------------------------------------------------------

    const handleKeyDown = (evt) => {
      if (!activeRef.current || evt.defaultPrevented || isTyping(evt.target)) return;
      const run = (action) => {
        evt.preventDefault();
        action();
      };
      if (evt.key === 'Escape') {
        if (gesture || arrowStart || polygonDraft) cancelDrafts();
        else if (selection.length) setSelection(EMPTY_ARRAY);
        else if (tool !== 'select') setTool('select');
        else if (expanded) onCollapse?.();
        return;
      }
      if (readOnly) return;
      if (evt.metaKey || evt.ctrlKey) {
        const key = evt.key.toLowerCase();
        if (key === 'z') run(() => actions.travel(evt.shiftKey ? redo : undo));
        else if (key === 'y') run(() => actions.travel(redo));
        else if (key === 'a') run(actions.selectAll);
        else if (key === 'v' && clipboard) run(actions.paste);
        else if (key === 'c' && selection.length) run(actions.copy);
        else if (key === 'd' && selection.length) run(actions.duplicate);
        else if (key === 'g' && selection.length > 1) run(actions.group);
        return;
      }
      if (evt.key === 'Delete' || evt.key === 'Backspace') {
        // In the middle of a free zone, it takes back the last vertex instead.
        if (polygonDraft) run(() => setPolygonDraft(polygonDraft.length > 1 ? polygonDraft.slice(0, -1) : null));
        else if (selection.length) run(actions.remove);
      } else if (NUDGE[evt.key] && selection.length) {
        const [dx, dy] = NUDGE[evt.key];
        const step = meter || { x: 1, y: 1 };
        run(() => change(shiftElements(layers, selection, dx * step.x, dy * step.y)));
      }
    };

    useEffect(() => {
      if (readOnly && !expanded) return undefined;
      // The board itself says it is the one being used right after this (see onPointerDownCapture).
      const release = () => {
        activeRef.current = false;
      };
      window.addEventListener('pointerdown', release, true);
      window.addEventListener('keydown', handleKeyDown);
      return () => {
        window.removeEventListener('pointerdown', release, true);
        window.removeEventListener('keydown', handleKeyDown);
      };
    });

    useEffect(() => {
      if (expanded) activeRef.current = true;
    }, [expanded]);

    // Pinching a trackpad, or the wheel with Ctrl. React's own wheel listener cannot stop the page from zooming.
    useEffect(() => {
      const svg = svgRef.current;
      if (!canMoveView || !svg) return undefined;
      const handleWheel = (evt) => {
        if (!evt.ctrlKey && !evt.metaKey) return;
        evt.preventDefault();
        const rect = svg.getBoundingClientRect();
        const at = { x: (evt.clientX - rect.left) / rect.width, y: (evt.clientY - rect.top) / rect.height };
        onSettings((prev) => ({ ...prev, view: zoomBy(prev.view, Math.exp(-clamp(evt.deltaY, -50, 50) / 100), at) }));
      };
      svg.addEventListener('wheel', handleWheel, { passive: false });
      return () => svg.removeEventListener('wheel', handleWheel);
    }, [canMoveView, onSettings]);

    // ----------------------------------------------------------------------

    // What is under the pointer: { handle } of the selected element or { id }. A finger covers about 44 pixels, so it
    // takes the closest handle or piece instead of asking for precision.
    const targetOf = (evt, point) => {
      const handle = evt.target.closest?.('[data-handle]')?.dataset.handle;
      if (handle) return { handle };
      if (evt.pointerType === 'touch' && !drawsLines(tool)) {
        const finger = toViewBox(point, dims);
        const reach = unitsOf(22);
        const distance = ({ x, y }) => Math.hypot(x - finger.x, y - finger.y);
        const closest =
          single && tool === 'select' && handlesOf(single, dims).sort((a, b) => distance(a) - distance(b))[0];
        const token = nearestToken(visible.tokens, point, dims, reach);
        const tokenDistance = token ? distance(toViewBox(token, dims)) : reach;
        if (closest && distance(closest) < tokenDistance) return { handle: closest.handle };
        if (token) return { id: token.id };
      }
      return { id: evt.target.closest?.('[data-id]')?.dataset.id };
    };

    const startPinch = () => {
      // The first finger may have moved something: it goes back.
      if (movedRef.current && (gesture?.kind === 'move' || gesture?.kind === 'handle')) {
        onChange?.(gesture.origin);
        setHistory((prev) => ({ ...prev, past: prev.past.slice(0, -1) }));
      }
      movedRef.current = false;
      setGesture({ kind: 'pinch' });
    };

    const handlePointerDown = (evt) => {
      if ((readOnly && !canMoveView) || evt.button > 0) return;
      pointersRef.current.set(evt.pointerId, { x: evt.clientX, y: evt.clientY });
      evt.currentTarget.setPointerCapture(evt.pointerId);
      if (pointersRef.current.size > 1) {
        if (canMoveView) startPinch();
        return;
      }
      movedRef.current = false;
      const point = pointAt(evt);
      const base = { start: point, at: point, origin: layers };
      if (readOnly) {
        setGesture({ ...base, kind: 'pan' });
        return;
      }
      if (tool.startsWith('arrow_')) {
        const anchor = anchorAt(point);
        setGesture({ ...base, kind: 'arrow', from: arrowStart || anchor });
        return;
      }
      if (tool === 'zone_rect' || tool === 'zone_circle') {
        const start = snapped(point);
        setGesture({ ...base, kind: 'zone', subtype: tool.replace('zone_', ''), start, at: start });
        return;
      }
      if (tool === 'freehand') {
        setGesture({ ...base, kind: 'freehand', points: [point] });
        return;
      }
      if (tool === 'zone_polygon') {
        setGesture({ ...base, kind: 'tap' });
        return;
      }

      const adding = evt.shiftKey || multiple;
      const { handle, id } = targetOf(evt, point);
      if (handle === 'delete') {
        actions.remove();
      } else if (handle) {
        setGesture({ ...base, kind: 'handle', handle, id: single.id });
      } else if (id) {
        const ids = withGroups(visible, [id]);
        const chosen = selection.includes(id);
        const next = adding && !chosen ? [...new Set([...selection, ...ids])] : (chosen && selection) || ids;
        setSelection(next);
        // One already chosen can still be the start of a drag of them all: it is only taken out if it does not move.
        setGesture({ ...base, kind: 'move', ids: next, out: adding && chosen ? ids : EMPTY_ARRAY });
      } else {
        setGesture({ ...base, kind: tool === 'select' ? 'marquee' : 'tap', keep: adding ? selection : EMPTY_ARRAY });
      }
    };

    const movePinch = (evt) => {
      const rect = svgRef.current.getBoundingClientRect();
      const measure = () => {
        const [a, b] = [...pointersRef.current.values()];
        return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, distance: Math.hypot(a.x - b.x, a.y - b.y) || 1 };
      };
      const before = measure();
      pointersRef.current.set(evt.pointerId, { x: evt.clientX, y: evt.clientY });
      const after = measure();
      const at = { x: (before.x - rect.left) / rect.width, y: (before.y - rect.top) / rect.height };
      setView((prev) =>
        panBy(
          zoomBy(prev, after.distance / before.distance, at),
          (after.x - before.x) / rect.width,
          (after.y - before.y) / rect.height
        )
      );
    };

    const handlePointerMove = (evt) => {
      const pointers = pointersRef.current;
      if (gesture?.kind === 'pinch') {
        if (pointers.size > 1 && pointers.has(evt.pointerId)) movePinch(evt);
        return;
      }
      if (gesture?.kind === 'pan') {
        const last = pointers.get(evt.pointerId);
        if (!last) return;
        const rect = svgRef.current.getBoundingClientRect();
        pointers.set(evt.pointerId, { x: evt.clientX, y: evt.clientY });
        setView((prev) => panBy(prev, (evt.clientX - last.x) / rect.width, (evt.clientY - last.y) / rect.height));
        return;
      }
      if (readOnly || !(gesture || arrowStart || polygonDraft)) return;
      const point = pointAt(evt);
      if (!gesture) {
        setPreview(point);
        return;
      }
      // A finger always trembles a little: that is still a tap.
      const down = pointers.get(evt.pointerId);
      const reach = evt.pointerType === 'touch' ? 8 : 3;
      if (!movedRef.current && down && Math.hypot(evt.clientX - down.x, evt.clientY - down.y) < reach) return;

      const { kind, id, start, origin } = gesture;
      if (kind === 'move') {
        drag(shiftElements(origin, gesture.ids, point.x - start.x, point.y - start.y, meter));
      } else if (kind === 'handle') {
        const zone = zones.some((item) => item.id === id);
        if (gesture.handle === 'resize') {
          drag(zone ? resizeZone(layers, id, snapped(point)) : resizeToken(layers, id, point, dims));
        } else if (gesture.handle === 'rotate') drag(rotateToken(layers, id, point, dims));
        else drag(reshapeArrow(layers, id, gesture.handle, gesture.handle === 'middle' ? point : anchorAt(point)));
      } else {
        movedRef.current = true;
        if (kind === 'freehand') setGesture((prev) => prev && { ...prev, points: [...prev.points, point] });
        else setGesture((prev) => prev && { ...prev, at: kind === 'zone' ? snapped(point) : point });
        if (kind === 'arrow') setPreview(point);
      }
    };

    const finishArrow = (point, moved) => {
      const { from } = gesture;
      const to = anchorAt(point);
      const type = tool.replace('arrow_', '');
      if (type === 'link' && (!from.tokenId || !to.tokenId)) {
        setArrowStart(null);
      } else if (moved || arrowStart) {
        const same = type === 'link' ? from.tokenId === to.tokenId : from.x === to.x && from.y === to.y;
        if (!same)
          change({
            arrows: [
              ...layers.arrows,
              createArrow(
                type,
                from,
                to.tokenId && type !== 'link' && type !== 'measure' ? stopShort(from, to, dims) : to,
                uuidv4()
              ),
            ],
          });
        setArrowStart(null);
      } else {
        setArrowStart(from);
      }
      setPreview(null);
    };

    const finishPolygonPoint = (point) => {
      if (polygonDraft && closesPolygon(polygonDraft, point)) {
        change({ zones: [...zones, createPolygon(polygonDraft, uuidv4(), zoneLook)] });
        setPolygonDraft(null);
        setPreview(null);
        return;
      }
      const { x, y } = anchorAt(point);
      setPolygonDraft([...(polygonDraft || []), { x, y }]);
    };

    const placeToken = (point) => {
      const token = createToken(layers, tool, snapped(point), uuidv4());
      change({ tokens: [...tokens, token] });
      // A text is written right after placing it.
      if (tool === 'text') setTool('select');
      setSelection(tool === 'text' ? [token.id] : EMPTY_ARRAY);
    };

    const handlePointerUp = (evt) => {
      const pointers = pointersRef.current;
      pointers.delete(evt.pointerId);
      const moved = movedRef.current;
      movedRef.current = false;
      if (!gesture) return;
      if (gesture.kind === 'pinch') {
        if (!pointers.size) setGesture(null);
        return;
      }
      setGesture(null);
      if (evt.type === 'pointercancel') return;
      const point = pointAt(evt);
      // Where it was released, and not the last move drawn: a quick drag may end before that one is on screen.
      const { kind, start, keep } = gesture;
      if (kind === 'move' && !moved && gesture.out.length) {
        setSelection(selection.filter((item) => !gesture.out.includes(item)));
      } else if (kind === 'marquee') {
        const inside = moved ? withGroups(visible, elementsInside(visible, start, point)) : EMPTY_ARRAY;
        setSelection([...new Set([...keep, ...inside])]);
      } else if (kind === 'zone' && moved) {
        change({ zones: [...zones, createZone(gesture.subtype, start, snapped(point), uuidv4(), zoneLook)] });
      } else if (kind === 'freehand' && gesture.points.length > 1) {
        change({ drawings: [...layers.drawings, { id: uuidv4(), points: gesture.points, color: freehandColor }] });
      } else if (kind === 'arrow') finishArrow(point, moved);
      else if (kind === 'tap') {
        if (tool === 'zone_polygon') finishPolygonPoint(point);
        else placeToken(point);
      }
    };

    // ----------------------------------------------------------------------

    const editing = !readOnly && tool === 'select';
    // Only what the current tool can take listens to the pointer; the rest lets it through to the pitch.
    const listens = (item, always = false) => ({
      pointerEvents: !readOnly && !item.locked && (editing || always) ? 'auto' : 'none',
    });
    const isSelected = (item) => selection.includes(item.id);
    const cursor = readOnly ? 'default' : 'crosshair';

    // While something is being dragged the toolbar stays as it was: drawing it again on each move is what costs most.
    if (!readOnly && !movedRef.current) {
      toolbarRef.current = {
        pieces: (
          <Palette
            tool={tool}
            onChoose={handleToolChange}
            categories={PIECES}
            extra={{ players: <FormationPicker format={pitch?.format} onChoose={handleFormation} /> }}
          />
        ),
        lines: <Palette tool={tool} onChoose={handleToolChange} categories={LINES} />,
        bar: (
          <BoardToolbar
            tool={tool}
            onToolChange={handleToolChange}
            pitchControl={pitchControl}
            menus={
              <>
                <ArrangeMenu
                  actions={actions}
                  count={selection.length}
                  grouped={everything.some((item) => isSelected(item) && item.groupId)}
                  locked={countLocked(layers)}
                />
                <ViewMenu settings={settings} onChange={(patch) => onSettings?.((prev) => ({ ...prev, ...patch }))} />
                <ZoomButtons
                  zoom={view.zoom}
                  onZoom={(factor) => setView((prev) => zoomBy(prev, factor))}
                  onWhole={() => setView(() => WHOLE)}
                />
              </>
            }
            multiple={multiple}
            onMultiple={setMultiple}
            onSelectAll={actions.selectAll}
            onDuplicate={actions.duplicate}
            canUndo={!!history.past.length}
            onUndo={() => actions.travel(undo)}
            canRedo={!!history.future.length}
            onRedo={() => actions.travel(redo)}
            selectedCount={selection.length}
            onDelete={actions.remove}
            onClear={clearBoard}
            onExportImage={handleExportImage}
            selectedToken={selected('tokens')}
            onTokenChange={(patch) => change(updateToken(layers, single.id, patch))}
            selectedArrow={selected('arrows')}
            onArrowChange={(patch) => change(updateArrow(layers, single.id, patch))}
            onStraighten={() => change(straighten(layers, single.id))}
            zoneLook={tool.startsWith('zone_') ? zoneLook : chosenZones[0]}
            onZoneLook={handleZoneLook}
            freehandColor={freehandColor}
            onFreehandColorChange={setFreehandColor}
          />
        ),
      };
    }

    return (
      <Stack
        spacing={1.5}
        sx={{ containerType: 'inline-size' }}
        onPointerDownCapture={() => {
          activeRef.current = true;
        }}
      >
        {!readOnly && toolbarRef.current.bar}

        <Box
          sx={{
            gap: 1.5,
            display: 'flex',
            flexDirection: 'column',
            [WIDE]: { gap: 2, flexDirection: 'row', justifyContent: 'center' },
          }}
        >
          {!readOnly && toolbarRef.current.pieces}
          <Box
            sx={{
              width: 1,
              // In full screen it grows as much as the height left by the toolbar allows.
              maxWidth: expanded
                ? `calc((100dvh - ${readOnly ? 190 : 310}px) * ${dims.width / dims.height})`
                : dims.width,
              aspectRatio: `${dims.width} / ${dims.height}`,
              borderRadius: 1,
              overflow: 'hidden',
              ...(expanded && { minHeight: 0, alignSelf: 'center' }),
              [WIDE]: { order: 1, minWidth: 0, alignSelf: 'flex-start' },
            }}
          >
            <svg
              ref={svgRef}
              viewBox={viewBoxOf(view, dims)}
              width={dims.width}
              height={dims.height}
              style={{
                width: '100%',
                height: '100%',
                display: 'block',
                cursor,
                userSelect: 'none',
                touchAction: readOnly && !expanded ? 'auto' : 'none',
              }}
              onPointerDown={handlePointerDown}
              onPointerMove={handlePointerMove}
              onPointerUp={handlePointerUp}
              onPointerCancel={handlePointerUp}
            >
              <defs>
                <pattern
                  id="zone-hatch"
                  width={6}
                  height={6}
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(45)"
                >
                  <line x1={0} y1={0} x2={0} y2={6} stroke="currentColor" strokeWidth={2} />
                </pattern>
              </defs>

              {pitch ? <MeasuredPitch pitch={pitch} /> : <PitchBackground mode={pitchMode} />}
              <rect x={0} y={0} width={dims.width} height={dims.height} fill="transparent" />

              {visible.zones.map((zone) => (
                <g key={zone.id} data-id={zone.id} opacity={zone.fade} style={listens(zone)}>
                  <ZoneShape zone={zone} dims={dims} selected={isSelected(zone)} />
                </g>
              ))}

              {gesture?.kind === 'zone' && (
                <ZoneDraft subtype={gesture.subtype} start={gesture.start} end={gesture.at} dims={dims} />
              )}
              {polygonDraft && <PolygonDraft points={polygonDraft} preview={preview} dims={dims} />}

              {resolveLinks({ arrows: visible.arrows, tokens }).map((arrow) => (
                <g key={arrow.id} data-id={arrow.id} opacity={arrow.fade} style={listens(arrow)}>
                  <ArrowShape arrow={arrow} dims={dims} selected={isSelected(arrow)} />
                </g>
              ))}

              {visible.drawings.map((drawing) => (
                <g key={drawing.id} data-id={drawing.id} opacity={drawing.fade} style={listens(drawing)}>
                  <DrawingShape drawing={drawing} dims={dims} selected={isSelected(drawing)} />
                </g>
              ))}

              {gesture?.kind === 'freehand' && gesture.points.length > 1 && (
                <path
                  d={pathFromPoints(gesture.points, dims)}
                  fill="none"
                  stroke={freehandColor}
                  strokeWidth={2.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  opacity={0.7}
                />
              )}

              {(gesture?.from || arrowStart) && preview && (
                <ArrowDraft start={gesture?.from || arrowStart} end={preview} dims={dims} />
              )}

              {previous && <Trails trails={trailsOf(previous, visible.tokens, dims)} dims={dims} />}

              {visible.tokens.map((token) => {
                const center = toViewBox(token, dims);
                return (
                  <g
                    key={token.id}
                    data-id={token.id}
                    opacity={token.fade}
                    style={{ cursor: readOnly ? 'default' : 'pointer', ...listens(token, !drawsLines(tool)) }}
                  >
                    <g
                      transform={`translate(${center.x} ${center.y}) rotate(${token.rotation || 0}) scale(${token.scale || 1}) translate(${-center.x} ${-center.y})`}
                    >
                      <TokenShape token={token} dims={dims} selected={isSelected(token)} />
                    </g>
                  </g>
                );
              })}

              {gesture?.kind === 'marquee' && <Marquee start={gesture.start} end={gesture.at} dims={dims} />}
              {editing && single && (
                <>
                  <Handles item={single} dims={dims} />
                  <DeleteBadge
                    point={deleteBadgePoint(resolveLinks({ arrows: [single], tokens })[0], dims)}
                    label={t('label_delete_selected')}
                  />
                </>
              )}
            </svg>
          </Box>
          {!readOnly && toolbarRef.current.lines}
        </Box>

        {layout && summary && <BoardSummary layout={layout} tokens={tokens} zone={selected('zones')} />}
      </Stack>
    );
  }
);

TacticalBoard.displayName = 'TacticalBoard';
