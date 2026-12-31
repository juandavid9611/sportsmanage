import { useTranslation } from 'react-i18next';
import { useRef, useMemo, useState, useEffect, forwardRef, useCallback, useImperativeHandle } from 'react';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';

import { uuidv4 } from 'src/utils/uuidv4';

import { pitchLayout } from './board/pitches';
import { BoardToolbar } from './board/toolbar';
import { boardToPng } from './board/export-image';
import { BoardSummary } from './board/board-summary';
import { MeasuredPitch, PitchBackground } from './board/pitch';
import { PITCH, ARROW_TYPES, EMPTY_ARRAY } from './board/config';
import { undo, redo, record, EMPTY_HISTORY } from './board/history';
import { ZoneShape, ArrowShape, TokenShape, DrawingShape } from './board/shapes';
import { toViewBox, pathFromPoints, pointFromEvent, zoneHandlePoint, deleteBadgePoint } from './board/geometry';
import {
  Marquee,
  ZoneDraft,
  ArrowDraft,
  DeleteBadge,
  PolygonDraft,
  ResizeHandle,
  TokenHandles,
} from './board/overlays';
import {
  isEmpty,
  layersOf,
  moveGroup,
  createZone,
  resizeZone,
  updateZone,
  createArrow,
  createToken,
  moveElement,
  resizeToken,
  rotateToken,
  updateToken,
  tokensInside,
  createPolygon,
  closesPolygon,
  applyFormation,
  removeElements,
  reorderElement,
  duplicateElements,
} from './board/model';

// ----------------------------------------------------------------------
// One drawing: what is on it lives in `value` ({ pitch, pitchMode, ...layers }), changes answer only its layers, and this component only keeps what the person is doing right now.
// The rest is in board/: model (what can be done to a drawing), geometry, history, shapes, overlays and toolbar.

export const TacticalBoard = forwardRef(({ value, onChange, pitchControl, readOnly = false, fileName = 'diagrama' }, ref) => {
  const { t } = useTranslation();
  const svgRef = useRef(null);
  const [tool, setTool] = useState('select');
  const [selectedId, setSelectedId] = useState(null);
  const [multiSelectedIds, setMultiSelectedIds] = useState(EMPTY_ARRAY);
  const [history, setHistory] = useState(EMPTY_HISTORY);
  // The pointer is down: { kind: 'move' | 'group' | 'resize-zone' | 'resize-token' | 'rotate-token' | 'marquee' |
  // 'zone' | 'freehand', ... }
  const [gesture, setGesture] = useState(null);
  // Drawn click by click, with a preview up to the pointer.
  const [arrowStart, setArrowStart] = useState(null);
  const [polygonDraft, setPolygonDraft] = useState(null);
  const [preview, setPreview] = useState(null);
  const [freehandColor, setFreehandColor] = useState('#212121');

  const pitchMode = value ? value.pitchMode : 'half';
  // Kept while the pitch does not change, so dragging a piece does not draw the field or the other pieces again.
  const pitchKey = JSON.stringify(value?.pitch || null);
  const pitch = useMemo(() => JSON.parse(pitchKey), [pitchKey]);
  const layout = useMemo(() => pitch && pitchLayout(pitch), [pitch]);
  const dims = layout?.dims || PITCH[pitchMode] || PITCH.half;
  const layers = layersOf(value);
  const { tokens, arrows, zones, drawings } = layers;
  const selection = multiSelectedIds.length ? multiSelectedIds : [selectedId].filter(Boolean);

  const select = (id, ids = EMPTY_ARRAY) => {
    setSelectedId(id);
    setMultiSelectedIds(ids);
  };

  const remember = () => setHistory((prev) => record(prev, layers));

  // A drag remembers the drawing once, when it starts; everything else is one step per change.
  const change = (patch, { dragging = false } = {}) => {
    if (!patch) return;
    if (!dragging) remember();
    onChange?.({ ...layers, ...patch });
  };

  const pointAt = (evt) => pointFromEvent(svgRef.current.getBoundingClientRect(), evt);

  const startDrag = (next) => {
    remember();
    setGesture(next);
  };

  // ----------------------------------------------------------------------

  const deleteSelected = () => {
    if (!selection.length) return;
    change(removeElements(layers, selection));
    select(null);
  };

  const duplicateSelected = () => {
    const copy = duplicateElements(layers, selection, uuidv4);
    if (!copy) return;
    change(copy.patch);
    if (multiSelectedIds.length) setMultiSelectedIds(copy.ids);
    else setSelectedId(copy.ids[0]);
  };

  const travel = (step) => {
    const result = step(history, layers);
    if (!result) return;
    setHistory(result.history);
    select(null);
    onChange?.(result.drawing);
  };

  const clearBoard = () => {
    if (isEmpty(layers) || !window.confirm(t('label_confirm_clear_board'))) return;
    change({ tokens: [], arrows: [], zones: [], drawings: [] });
    select(null);
  };

  const handleFormation = (formation) => {
    change(applyFormation(layers, { ...formation, vertical: layout?.vertical }, uuidv4));
    select(null);
  };

  const handleToolChange = (_, next) => {
    if (!next) return;
    setTool(next);
    setGesture(null);
    setArrowStart(null);
    setPolygonDraft(null);
    setPreview(null);
    setMultiSelectedIds(EMPTY_ARRAY);
  };

  const getPngDataUrl = useCallback(() => boardToPng(svgRef.current, dims), [dims]);

  const handleExportImage = async () => {
    const link = document.createElement('a');
    link.href = await getPngDataUrl();
    link.download = `${fileName}.png`;
    link.click();
  };

  useImperativeHandle(ref, () => ({ getPngDataUrl }), [getPngDataUrl]);

  // Delete/Backspace removes whatever is selected, unless the person is typing somewhere else on the page.
  useEffect(() => {
    if (readOnly) return undefined;
    function handleKeyDown(evt) {
      if (evt.key !== 'Delete' && evt.key !== 'Backspace') return;
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(evt.target?.tagName) || evt.target?.isContentEditable) return;
      if (evt.target?.closest?.('[role="combobox"]')) return;
      // In the middle of a free zone, it takes back the last vertex instead.
      if (polygonDraft) {
        evt.preventDefault();
        setPolygonDraft(polygonDraft.length > 1 ? polygonDraft.slice(0, -1) : null);
        return;
      }
      if (!selection.length) return;
      evt.preventDefault();
      deleteSelected();
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  });

  // ----------------------------------------------------------------------

  const registerArrowPoint = (point) => {
    if (!arrowStart) {
      setArrowStart(point);
      return;
    }
    change({ arrows: [...arrows, createArrow(tool.replace('arrow_', ''), arrowStart, point, uuidv4())] });
    setArrowStart(null);
    setPreview(null);
  };

  const registerPolygonPoint = (point) => {
    if (polygonDraft && closesPolygon(polygonDraft, point)) {
      change({ zones: [...zones, createPolygon(polygonDraft, uuidv4())] });
      setPolygonDraft(null);
      return;
    }
    setPolygonDraft([...(polygonDraft || []), point]);
  };

  const handleBackgroundPointerDown = (evt) => {
    if (readOnly) return;
    const point = pointAt(evt);
    if (tool === 'zone_rect' || tool === 'zone_circle') {
      setGesture({ kind: 'zone', subtype: tool.replace('zone_', ''), start: point, end: point });
    } else if (tool === 'freehand') {
      setGesture({ kind: 'freehand', points: [point] });
    } else if (tool === 'select') {
      setGesture({ kind: 'marquee', start: point, end: point });
    }
  };

  const handleBackgroundClick = (evt) => {
    if (readOnly || tool === 'zone_rect' || tool === 'zone_circle' || tool === 'freehand') return;
    const point = pointAt(evt);
    if (tool === 'zone_polygon') registerPolygonPoint(point);
    else if (tool.startsWith('arrow_')) registerArrowPoint(point);
    else {
      if (tool !== 'select') change({ tokens: [...tokens, createToken(layers, tool, point, uuidv4())] });
      select(null);
    }
  };

  // Pieces are grabbed with "select" and while placing more pieces. The drawing tools need that same click for
  // themselves: an arrow starts or ends on the piece, a free zone puts a vertex on it (handleTokenClick).
  const handleTokenPointerDown = (token, evt) => {
    if (readOnly) return;
    evt.stopPropagation();
    if (tool.startsWith('arrow_') || tool.startsWith('zone_') || tool === 'freehand') return;
    if (multiSelectedIds.length > 1 && multiSelectedIds.includes(token.id)) {
      const group = tokens.filter((item) => multiSelectedIds.includes(item.id));
      const positions = Object.fromEntries(group.map((item) => [item.id, { x: item.x, y: item.y }]));
      startDrag({ kind: 'group', start: pointAt(evt), positions });
      return;
    }
    select(token.id);
    startDrag({ kind: 'move', id: token.id });
  };

  const handleTokenClick = (token, evt) => {
    if (readOnly) return;
    evt.stopPropagation();
    const point = { x: token.x, y: token.y };
    if (tool.startsWith('arrow_')) registerArrowPoint(point);
    else if (tool === 'zone_polygon') registerPolygonPoint(point);
  };

  const handleZonePointerDown = (zone, evt) => {
    if (readOnly) return;
    evt.stopPropagation();
    if (tool !== 'select') return;
    select(zone.id);
    startDrag({ kind: 'move', id: zone.id });
  };

  const handleLinePointerDown = (line, evt) => {
    if (readOnly || tool !== 'select') return;
    evt.stopPropagation();
    setSelectedId(line.id);
  };

  const startHandle = (kind, id) => (evt) => {
    evt.stopPropagation();
    setSelectedId(id);
    startDrag({ kind, id });
  };

  const handlePointerMove = (evt) => {
    if (readOnly || !(gesture || arrowStart || polygonDraft)) return;
    const point = pointAt(evt);
    const drag = (patch) => change(patch, { dragging: true });
    switch (gesture?.kind) {
      case 'move':
        drag(moveElement(layers, gesture.id, point));
        break;
      case 'group':
        drag(moveGroup(layers, gesture.positions, point.x - gesture.start.x, point.y - gesture.start.y));
        break;
      case 'resize-zone':
        drag(resizeZone(layers, gesture.id, point));
        break;
      case 'resize-token':
        drag(resizeToken(layers, gesture.id, point, dims));
        break;
      case 'rotate-token':
        drag(rotateToken(layers, gesture.id, point, dims));
        break;
      case 'marquee':
      case 'zone':
        setGesture({ ...gesture, end: point });
        break;
      case 'freehand':
        setGesture((prev) => ({ ...prev, points: [...prev.points, point] }));
        break;
      default:
        setPreview(point);
    }
  };

  const handlePointerUp = () => {
    if (!gesture) return;
    if (gesture.kind === 'marquee') select(null, tokensInside(layers, gesture.start, gesture.end));
    if (gesture.kind === 'zone') {
      change({ zones: [...zones, createZone(gesture.subtype, gesture.start, gesture.end, uuidv4())] });
    }
    if (gesture.kind === 'freehand' && gesture.points.length > 1) {
      change({ drawings: [...drawings, { id: uuidv4(), points: gesture.points, color: freehandColor }] });
    }
    setGesture(null);
  };

  // ----------------------------------------------------------------------

  const showHandles = !readOnly && tool === 'select';
  const deleteBadge =
    !readOnly && !tool.startsWith('arrow_') && selectedId && !multiSelectedIds.length
      ? deleteBadgePoint(selectedId, tokens, zones, arrows, drawings, dims)
      : null;

  return (
    <Stack spacing={1.5}>
      {!readOnly && (
        <BoardToolbar
          tool={tool}
          onToolChange={handleToolChange}
          pitchControl={pitchControl}
          formationFormat={pitch?.format}
          canUndo={!!history.past.length}
          onUndo={() => travel(undo)}
          canRedo={!!history.future.length}
          onRedo={() => travel(redo)}
          hasSelection={!!selection.length}
          canReorder={!!selectedId}
          selectedCount={multiSelectedIds.length}
          onDuplicate={duplicateSelected}
          onReorder={(toFront) => change(reorderElement(layers, selectedId, toFront))}
          onDelete={deleteSelected}
          onClear={clearBoard}
          onExportImage={handleExportImage}
          onFormation={handleFormation}
          selectedToken={tokens.find((token) => token.id === selectedId)}
          onTokenChange={(patch) => change(updateToken(layers, selectedId, patch))}
          selectedZone={zones.find((zone) => zone.id === selectedId)}
          onZoneChange={(patch) => change(updateZone(layers, selectedId, patch))}
          freehandColor={freehandColor}
          onFreehandColorChange={setFreehandColor}
        />
      )}

      <Box
        sx={{
          width: 1,
          maxWidth: dims.width,
          aspectRatio: `${dims.width} / ${dims.height}`,
          borderRadius: 1,
          overflow: 'hidden',
        }}
      >
        <svg
          ref={svgRef}
          viewBox={`0 0 ${dims.width} ${dims.height}`}
          width={dims.width}
          height={dims.height}
          style={{ width: '100%', height: '100%', display: 'block', cursor: readOnly ? 'default' : 'crosshair' }}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerLeave={handlePointerUp}
        >
          <defs>
            {ARROW_TYPES.map((item) => (
              <marker
                key={item.type}
                id={`arrowhead-${item.type}`}
                markerWidth={8}
                markerHeight={8}
                refX={6}
                refY={4}
                orient="auto"
              >
                <path d="M0,0 L8,4 L0,8 Z" fill={item.color} />
              </marker>
            ))}
            <pattern id="zone-hatch" width={6} height={6} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <line x1={0} y1={0} x2={0} y2={6} stroke="currentColor" strokeWidth={2} />
            </pattern>
          </defs>

          {pitch ? <MeasuredPitch pitch={pitch} /> : <PitchBackground mode={pitchMode} />}
          <rect
            x={0}
            y={0}
            width={dims.width}
            height={dims.height}
            fill="transparent"
            onPointerDown={handleBackgroundPointerDown}
            onClick={handleBackgroundClick}
          />

          {/* A filled zone would swallow the clicks of the other tools: it only listens while "select" is active. */}
          {zones.map((zone) => (
            <g
              key={zone.id}
              onPointerDown={(evt) => handleZonePointerDown(zone, evt)}
              style={{ pointerEvents: showHandles ? 'auto' : 'none' }}
            >
              <ZoneShape zone={zone} dims={dims} selected={zone.id === selectedId} />
              {showHandles && zone.id === selectedId && zone.type !== 'zone_polygon' && (
                <ResizeHandle point={zoneHandlePoint(zone, dims)} onPointerDown={startHandle('resize-zone', zone.id)} />
              )}
            </g>
          ))}

          {gesture?.kind === 'zone' && <ZoneDraft {...gesture} dims={dims} />}
          {polygonDraft && <PolygonDraft points={polygonDraft} preview={preview} dims={dims} />}

          {arrows.map((arrow) => (
            <g key={arrow.id} onPointerDown={(evt) => handleLinePointerDown(arrow, evt)}>
              <ArrowShape arrow={arrow} dims={dims} selected={arrow.id === selectedId} />
            </g>
          ))}

          {drawings.map((drawing) => (
            <g key={drawing.id} onPointerDown={(evt) => handleLinePointerDown(drawing, evt)}>
              <DrawingShape drawing={drawing} dims={dims} selected={drawing.id === selectedId} />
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

          {arrowStart && preview && <ArrowDraft start={arrowStart} end={preview} dims={dims} />}

          {tokens.map((token) => {
            const center = toViewBox(token, dims);
            return (
              <g
                key={token.id}
                onPointerDown={(evt) => handleTokenPointerDown(token, evt)}
                onClick={(evt) => handleTokenClick(token, evt)}
                style={{ cursor: readOnly ? 'default' : 'pointer' }}
              >
                <g
                  transform={`translate(${center.x} ${center.y}) rotate(${token.rotation || 0}) scale(${token.scale || 1}) translate(${-center.x} ${-center.y})`}
                >
                  <TokenShape
                    token={token}
                    dims={dims}
                    selected={token.id === selectedId || multiSelectedIds.includes(token.id)}
                  />
                </g>
                {showHandles && token.id === selectedId && (
                  <TokenHandles
                    token={token}
                    center={center}
                    onResizeStart={startHandle('resize-token', token.id)}
                    onRotateStart={startHandle('rotate-token', token.id)}
                  />
                )}
              </g>
            );
          })}

          {gesture?.kind === 'marquee' && <Marquee {...gesture} dims={dims} />}
          {deleteBadge && (
            <DeleteBadge point={deleteBadge} label={t('label_delete_selected')} onDelete={deleteSelected} />
          )}
        </svg>
      </Box>

      {layout && (
        <BoardSummary layout={layout} tokens={tokens} zone={zones.find((zone) => zone.id === selectedId)} />
      )}
    </Stack>
  );
});

TacticalBoard.displayName = 'TacticalBoard';
