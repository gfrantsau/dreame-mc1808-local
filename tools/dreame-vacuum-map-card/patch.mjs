import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(process.argv[2] || '.');
const NL = '\n';

function edit(name, transform) {
  const target = path.join(root, name);
  const before = fs.readFileSync(target, 'utf8');
  const after = transform(before);
  if (after === before) throw new Error('No change made to ' + name);
  fs.writeFileSync(target, after);
}

function mustReplace(text, pattern, replacement, label) {
  const after = text.replace(pattern, replacement);
  if (after === text) throw new Error('Pattern not found: ' + label);
  return after;
}

edit('src/utils/typeGuards.ts', (s) => {
  s = mustReplace(
    s,
    /const cameraEntitySchema = entityIdSchema\.refine\(\(id\) => id\.startsWith\('camera\.'\), \{\s*message: 'Expected camera\.\* entity',\s*\}\);/,
    "const cameraEntitySchema = entityIdSchema.refine((id) => id.startsWith('camera.'), {\n  message: 'Expected camera.* entity',\n});\nconst mapEntitySchema = entityIdSchema.refine((id) => id.startsWith('camera.') || id.startsWith('image.'), {\n  message: 'Expected camera.* or image.* entity',\n});",
    'map entity schema'
  );
  s = mustReplace(s, /map_entity: cameraEntitySchema\.optional\(\),/, 'map_entity: mapEntitySchema.optional(),', 'map config schema');
  return s + NL + "export function isMapEntityId(entityId: unknown): entityId is string {" + NL +
    "  return mapEntitySchema.safeParse(entityId).success;" + NL + "}" + NL;
});

edit('src/main.tsx', (s) => {
  s = mustReplace(
    s,
    /const CARD_TAG = 'dreame-vacuum-map-card';/,
    "const CARD_TAG = 'dreame-vacuum-map-card-mc1808';",
    'MC1808 unique card type'
  );
  s = mustReplace(
    s,
    /\{ name: 'map_entity', selector: \{ entity: \{ domain: 'camera' \} \} \},/,
    "{ name: 'map_entity', selector: { entity: { domain: ['camera', 'image'] } } },",
    'visual map selector'
  );
  s = mustReplace(s, /map_entity: 'Map camera \(found automatically when empty\)',/, "map_entity: 'Map entity (found automatically when empty)',", 'map label');
  return mustReplace(s, /name: 'Dreame Vacuum Map Card',/, "name: 'Dreame Vacuum Map Card (MC1808)',", 'unique card picker name');
});

edit('src/utils/deviceEntities.ts', (s) => {
  s = mustReplace(
    s,
    /export interface DeviceEntityIndex \{\s*entities: Map<string, string>;\s*rooms: Map<string, string>;\s*extras: DiscoveredEntity\[\];\s*\}/,
    "export interface DeviceEntityIndex {\n  entities: Map<string, string>;\n  rooms: Map<string, string>;\n  extras: DiscoveredEntity[];\n  mapEntityId?: string;\n}",
    'device entity index'
  );
  s = mustReplace(
    s,
    /const entities = new Map<string, string>\(\);\s*const rooms = new Map<string, string>\(\);\s*const extras: DiscoveredEntity\[\] = \[\];/,
    "const entities = new Map<string, string>();\n  const rooms = new Map<string, string>();\n  const extras: DiscoveredEntity[] = [];\n\n  const mapEntityId = entries\n    .filter((entry) => {\n      if (entry.device_id !== deviceId || entry.disabled_by) return false;\n      const domain = entry.entity_id.split('.')[0];\n      return domain === 'image' || domain === 'camera';\n    })\n    .map((entry) => {\n      const domain = entry.entity_id.split('.')[0];\n      const idText = entry.entity_id.toLowerCase();\n      const nameText = (entry.translation_key || '').toLowerCase();\n      const isMap = idText.includes('map') || nameText.includes('map');\n      const domainScore = domain === 'image' ? 100 : 0;\n      return { id: entry.entity_id, score: domainScore + (isMap ? 20 : 0) };\n    })\n    .sort((a, b) => b.score - a.score)[0]?.id;",
    'map entity discovery'
  );
  return mustReplace(s, /return \{ entities, rooms, extras \};/, 'return { entities, rooms, extras, mapEntityId };', 'device entity return');
});

edit('src/hooks/useLoadDeviceEntities.ts', (s) => {
  s = mustReplace(
    s,
    /export interface DeviceEntities \{\s*status: 'loading' \| 'ready' \| 'error';\s*get: \(domain: string, translationKey: string\) => string \| undefined;\s*getRoom:/,
    "export interface DeviceEntities {\n  status: 'loading' | 'ready' | 'error';\n  get: (domain: string, translationKey: string) => string | undefined;\n  getMap: () => string | undefined;\n  getRoom:",
    'device entities API'
  );
  return mustReplace(
    s,
    /return \{\s*status,\s*get: \(domain, translationKey\) =>\s*ready \? index\.entities\.get\(entityLookupKey\(domain, translationKey\)\) : undefined,\s*getRoom:/,
    "return {\n      status,\n      get: (domain, translationKey) =>\n        ready ? index.entities.get(entityLookupKey(domain, translationKey)) : undefined,\n      getMap: () => (ready ? index.mapEntityId : undefined),\n      getRoom:",
    'getMap implementation'
  );
});

edit('src/components/MapSelector/MapSelector.tsx', (s) => {
  s = mustReplace(s, /import \{ useTranslation, getEntityState \} from '@\/hooks';/, "import { getEntityState } from '@/hooks';", 'map selector unused translation import');
  s = mustReplace(s, /  const \{ t \} = useTranslation\(\);\n/, '', 'map selector unused translation hook');
  s = mustReplace(s, /export function MapSelector\(\) \{/, "interface MapSelectorProps {\n  mapEntityId?: string;\n}\n\nexport function MapSelector({ mapEntityId }: MapSelectorProps) {", 'map selector map entity prop');
  s = mustReplace(
    s,
    /const attributes = entity\.attributes;\n\n  const maps = useMemo\(\(\) => \(attributes\.maps as MapInfo\[\] \| undefined\) \?\? \[\], \[attributes\.maps\]\);/,
    `const attributes = entity.attributes;
  const mapEntity = mapEntityId ? hass.states[mapEntityId] : undefined;
  const mapEntityName = typeof mapEntity?.attributes?.map_name === 'string' && mapEntity.attributes.map_name
    ? mapEntity.attributes.map_name
    : typeof mapEntity?.attributes?.friendly_name === 'string'
      ? mapEntity.attributes.friendly_name
      : undefined;

  const maps = useMemo(() => (attributes.maps as MapInfo[] | undefined) ?? [], [attributes.maps]);`,
    'MC1808 map name source'
  );
  s = mustReplace(
    s,
    /const selectedMapName = selectedMap\?\.custom_name \|\| selectedMap\?\.name \|\| t\('map_selector\.unknown'\);/,
    `const selectedMapName = selectedMap?.custom_name || selectedMap?.name || mapEntityName || 'Map';`,
    'MC1808 selected map name'
  );
  s = mustReplace(
    s,
    /const selectState = getEntityState\(hass, selectEntityId\);/,
    `const selectState = getEntityState(hass, selectEntityId);
  const hasMapSelection = maps.length > 0 && Boolean(selectEntityId);`,
    'MC1808 map selection availability'
  );
  s = mustReplace(
    s,
    /const isDisabled = selectState\.unavailable;/,
    "const isDisabled = selectState.unavailable || !hasMapSelection;",
    'MC1808 map selector disabled state'
  );
  s = mustReplace(
    s,
    /onClick=\{\(\) => !isDisabled && setIsOpen\(!isOpen\)\}/,
    "onClick={() => hasMapSelection && !isDisabled && setIsOpen(!isOpen)}",
    'MC1808 map selector click guard'
  );
  return s;
});

edit('src/components/DreameVacuumCard/DreameVacuumCard.tsx', (s) => {
  s = mustReplace(s, /deviceEntities\.get\('camera', 'map'\)/, 'deviceEntities.getMap()', 'card map lookup');
  return mustReplace(s, /<MapSelector \/>/, '<MapSelector mapEntityId={mapEntityId} />', 'map selector map entity prop');
});

edit('src/components/CleaningModeModal/CustomizeMode.tsx', (s) => {
  s = mustReplace(s, /const \{ get \} = useDeviceEntities\(\);/, 'const { getMap } = useDeviceEntities();', 'customize device entities');
  return mustReplace(s, /get\('camera', 'map'\)/, 'getMap()', 'customize map lookup');
});

edit('src/utils/entityHelpers.ts', (s) => {
  s = s.replaceAll('cameraEntityId', 'mapEntityId').replaceAll('cameraEntity', 'mapEntity');
  s = mustReplace(
    s,
    /const roomsData = mapEntity\?\.attributes\?\.rooms as[\s\S]*?if \(roomsData\) \{[\s\S]*?\n  \}/,
    "const roomsData = mapEntity?.attributes?.rooms as\n    | Array<{ room_id?: number; id?: number | string; name?: string }>\n    | Record<string, { room_id?: number; id?: number | string; name?: string }>\n    | undefined;\n  const roomNameById = new Map<number, string>();\n\n  const addRoomName = (room: { room_id?: number; id?: number | string; name?: string }, fallbackId: number) => {\n    const roomId = Number(room.room_id ?? room.id ?? fallbackId);\n    if (!Number.isFinite(roomId)) return;\n    const name = typeof room.name === 'string' && room.name ? room.name : 'Room ' + roomId;\n    roomNameById.set(roomId, resolveRoomName(roomId, name, roomNames));\n  };\n\n  if (Array.isArray(roomsData)) {\n    roomsData.forEach((room, index) => addRoomName(room, index));\n  } else if (roomsData) {\n    Object.values(roomsData).forEach((room, index) => addRoomName(room, index));\n  }",
    'active rooms parser'
  );
  return s;
});

edit('src/utils/roomParser.ts', (s) => {
  s = s.replace('interface CameraRoomData {', 'interface MapRoomData {');
  s = s.replace('CameraRoomData', 'MapRoomData');
  return mustReplace(
    s,
    /export function parseRooms\(roomsValue: unknown, roomNames\?: Record<string, string>\): Room\[\] \{[\s\S]*?\n\}\n\nexport function parseRoomsFromCamera/,
    "export function parseRooms(roomsValue: unknown, roomNames?: Record<string, string>): Room[] {\n  if (typeof roomsValue !== 'object' || roomsValue === null) return [];\n\n  const entries: Array<[string, MapRoomData]> = Array.isArray(roomsValue)\n    ? roomsValue.map((room, index) => [String(index), room as MapRoomData])\n    : Object.entries(roomsValue as Record<string, MapRoomData>);\n\n  return entries.flatMap(([key, room]) => {\n    const roomId = Number(room.room_id ?? room.id ?? key);\n    if (!Number.isFinite(roomId)) return [];\n    const roomName = typeof room.name === 'string' && room.name ? room.name : 'Room ' + roomId;\n    return [{\n      id: roomId,\n      name: resolveRoomName(roomId, roomName, roomNames),\n      icon: room.icon,\n      visibility: room.visibility,\n      rings: parseRoomRings(room),\n      x0: room.x0,\n      y0: room.y0,\n      x1: room.x1,\n      y1: room.y1,\n      x: room.x,\n      y: room.y,\n    }];\n  });\n}\n\nexport function parseRoomsFromCamera",
    'room parser array support'
  );
});

edit('src/components/VacuumMap/VacuumMap.tsx', (s) => {
  const wrapperPropsOld = "interface MapControlsWrapperProps {
  showViewToggle: boolean;
  showZoomControls: boolean;
  viewMode: RoomViewMode;
  onViewToggle: () => void;
  isMapLocked: boolean;
  onToggleLock: () => void;
  onResetTransformReady: (resetFn: () => void) => void;
}";
  const wrapperPropsNew = "interface MapControlsWrapperProps {
  showViewToggle: boolean;
  showZoomControls: boolean;
  viewMode: RoomViewMode;
  onViewToggle: () => void;
  isMapLocked: boolean;
  onToggleLock: () => void;
  onFitTransformReady: (fitFn: () => void) => void;
  calculateFitTransform: () => { x: number; y: number; scale: number } | null;
}";
  s = mustReplace(s, wrapperPropsOld, wrapperPropsNew, 'fit transform control props');

  const wrapperBodyOld = "function MapControlsWrapper({
  showViewToggle,
  showZoomControls,
  viewMode,
  onViewToggle,
  isMapLocked,
  onToggleLock,
  onResetTransformReady,
}: MapControlsWrapperProps) {
  const { zoomIn, zoomOut, resetTransform } = useControls();

  // Pass resetTransform to parent via callback in effect
  useEffect(() => {
    onResetTransformReady(resetTransform);
  }, [resetTransform, onResetTransformReady]);

  return (";
  const wrapperBodyNew = "function MapControlsWrapper({
  showViewToggle,
  showZoomControls,
  viewMode,
  onViewToggle,
  isMapLocked,
  onToggleLock,
  onFitTransformReady,
  calculateFitTransform,
}: MapControlsWrapperProps) {
  const { zoomIn, zoomOut, resetTransform, setTransform } = useControls();

  const fitToViewport = useCallback(() => {
    const fit = calculateFitTransform();
    if (fit) {
      setTransform(fit.x, fit.y, fit.scale, 180, 'easeOut');
    }
  }, [calculateFitTransform, setTransform]);

  useEffect(() => {
    onFitTransformReady(fitToViewport);
  }, [fitToViewport, onFitTransformReady]);

  return (";
  s = mustReplace(s, wrapperBodyOld, wrapperBodyNew, 'fit transform control body');

  s = mustReplace(
    s,
    "  const mapRef = useRef<HTMLDivElement>(null);
  const resetTransformRef = useRef<(() => void) | null>(null);
  const [imageDimensions, setImageDimensions] = useState({ width: 0, height: 0 });",
    "  const mapRef = useRef<HTMLDivElement>(null);
  const fitTransformRef = useRef<(() => void) | null>(null);
  const [imageDimensions, setImageDimensions] = useState({ width: 0, height: 0 });",
    'fit transform ref'
  );

  s = mustReplace(
    s,
    "  // Callback to receive resetTransform from child component
  const handleResetTransformReady = useCallback((resetFn: () => void) => {
    resetTransformRef.current = resetFn;
  }, []);

  // Handle lock toggle - reset transform when locking
  const handleToggleLock = useCallback(() => {
    const newLocked = !isMapLocked;
    if (newLocked && resetTransformRef.current) {
      resetTransformRef.current();
    }
    setIsMapLocked(newLocked);
    try {
      localStorage.setItem(mapLockedKey, String(newLocked));
    } catch {
      // localStorage not available
    }
  }, [isMapLocked, mapLockedKey]);",
    "  // Callback to receive the image-map fit function from the zoom/pan wrapper.
  const handleFitTransformReady = useCallback((fitFn: () => void) => {
    fitTransformRef.current = fitFn;
  }, []);

  const calculateFitTransform = useCallback(() => {
    const container = mapRef.current;
    const image = container?.querySelector<HTMLImageElement>('.vacuum-map__image');
    const wrapper = container?.querySelector<HTMLDivElement>('.react-transform-wrapper');

    if (!container || !image || !wrapper || !image.naturalWidth || !image.naturalHeight) {
      return null;
    }

    const wrapperRect = wrapper.getBoundingClientRect();
    const imageRect = image.getBoundingClientRect();
    const wrapperWidth = wrapper.clientWidth;
    const wrapperHeight = wrapper.clientHeight;

    if (!wrapperWidth || !wrapperHeight || !imageRect.width || !imageRect.height) {
      return null;
    }

    const displayScaleX = imageRect.width / image.naturalWidth;
    const displayScaleY = imageRect.height / image.naturalHeight;

    let minX = 0;
    let minY = 0;
    let maxX = image.naturalWidth;
    let maxY = image.naturalHeight;

    if (geometry.transform && geometry.rooms.length > 0) {
      const points = geometry.rooms.flatMap((room) => {
        if (
          room.x0 === undefined ||
          room.y0 === undefined ||
          room.x1 === undefined ||
          room.y1 === undefined
        ) {
          return [];
        }

        return [
          geometry.transform!.vacuumToMap({ x: room.x0, y: room.y0 }),
          geometry.transform!.vacuumToMap({ x: room.x1, y: room.y0 }),
          geometry.transform!.vacuumToMap({ x: room.x1, y: room.y1 }),
          geometry.transform!.vacuumToMap({ x: room.x0, y: room.y1 }),
        ];
      });

      if (points.length > 0 && points.every((point) => Number.isFinite(point.x) && Number.isFinite(point.y))) {
        minX = Math.max(0, Math.min(...points.map((point) => point.x)));
        minY = Math.max(0, Math.min(...points.map((point) => point.y)));
        maxX = Math.min(image.naturalWidth, Math.max(...points.map((point) => point.x)));
        maxY = Math.min(image.naturalHeight, Math.max(...points.map((point) => point.y)));
      }
    }

    const contentMinX = minX * displayScaleX;
    const contentMinY = minY * displayScaleY;
    const contentMaxX = maxX * displayScaleX;
    const contentMaxY = maxY * displayScaleY;
    const contentWidth = Math.max(contentMaxX - contentMinX, 1);
    const contentHeight = Math.max(contentMaxY - contentMinY, 1);

    const targetWidth = wrapperWidth * 0.92;
    const targetHeight = wrapperHeight * 0.92;
    const scale = Math.min(4, Math.max(0.5, Math.min(targetWidth / contentWidth, targetHeight / contentHeight)));

    const imageOffsetX = imageRect.left - wrapperRect.left;
    const imageOffsetY = imageRect.top - wrapperRect.top;
    const contentCenterX = (contentMinX + contentMaxX) / 2;
    const contentCenterY = (contentMinY + contentMaxY) / 2;

    return {
      x: wrapperWidth / 2 - imageOffsetX - contentCenterX * scale,
      y: wrapperHeight / 2 - imageOffsetY - contentCenterY * scale,
      scale,
    };
  }, [geometry]);

  // Handle lock toggle - fit image maps to the available viewport instead of resetting to 1:1.
  const handleToggleLock = useCallback(() => {
    const newLocked = !isMapLocked;
    if (newLocked && mapEntityId.startsWith('image.')) {
      requestAnimationFrame(() => fitTransformRef.current?.());
    }
    setIsMapLocked(newLocked);
    try {
      localStorage.setItem(mapLockedKey, String(newLocked));
    } catch {
      // localStorage not available
    }
  }, [isMapLocked, mapEntityId, mapLockedKey]);",
    'fit transform lock behavior'
  );

  s = mustReplace(
    s,
    "  // Handle image load and capture natural dimensions
  const handleImageLoad = useCallback(",
    "  const fitGeometryKey = (geometry.transform?.source ?? 'none') + ':' + geometry.rooms.length;
  useEffect(() => {
    if (!mapEntityId.startsWith('image.') || !isMapLocked || !imageDimensions.width || !imageDimensions.height) {
      return;
    }

    const frame = requestAnimationFrame(() => fitTransformRef.current?.());
    return () => cancelAnimationFrame(frame);
  }, [mapEntityId, isMapLocked, imageDimensions.width, imageDimensions.height, fitGeometryKey]);

  // Handle image load and capture natural dimensions
  const handleImageLoad = useCallback(",
    'initial locked image fit'
  );

  s = mustReplace(
    s,
    "            onToggleLock={handleToggleLock}
            onResetTransformReady={handleResetTransformReady}
          />",
    "            onToggleLock={handleToggleLock}
            onFitTransformReady={handleFitTransformReady}
            calculateFitTransform={calculateFitTransform}
          />",
    'fit transform wrapper call'
  );

  return s;
});

edit('src/hooks/useVacuumServices.ts', (s) => {
  s = mustReplace(
    s,
    /const \{ t \} = useTranslation\(\);/,
    "const { t } = useTranslation();\n  const vacuumEntity = hass.states[entityId];\n  const isMc1808 = vacuumEntity?.attributes?.model === 'dreame.vacuum.mc1808' || entityId.includes('dreame_mc1808');\n\n  const mc1808FanSpeed = () => {\n    const value = vacuumEntity?.attributes?.fan_speed;\n    if (typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 3) return value;\n    const key = String(value ?? '').toLowerCase();\n    return ({ silent: 0, standard: 1, strong: 2, turbo: 3 } as Record<string, number>)[key] ?? 1;\n  };\n\n  const mc1808WaterLevel = () => {\n    const value = Number(vacuumEntity?.attributes?.water_level);\n    return Number.isInteger(value) && value >= 1 && value <= 3 ? value : 3;\n  };",
    'MC1808 helpers'
  );

  s = mustReplace(
    s,
    /const success = await safeCallService\(\s*hass,\s*'dreame_vacuum',\s*'vacuum_clean_segment',\s*\{\s*entity_id: entityId,\s*segments,\s*repeats,\s*\},/,
    "const success = await safeCallService(\n        hass,\n        isMc1808 ? 'vacuum' : 'dreame_vacuum',\n        isMc1808 ? 'clean_rooms' : 'vacuum_clean_segment',\n        isMc1808\n          ? {\n              entity_id: entityId,\n              room_ids: segments,\n              repeats,\n              fan_speed: mc1808FanSpeed(),\n              water_level: mc1808WaterLevel(),\n            }\n          : { entity_id: entityId, segments, repeats },",
    'MC1808 room service'
  );

  s = mustReplace(
    s,
    /'dreame_vacuum',\s*'vacuum_clean_zone',\s*\{\s*entity_id: entityId,\s*zone: conversion\.zones,\s*repeats,\s*\},/,
    "isMc1808 ? 'vacuum' : 'dreame_vacuum',\n        isMc1808 ? 'clean_zone' : 'vacuum_clean_zone',\n        isMc1808\n          ? {\n              entity_id: entityId,\n              x1: conversion.zones[0][0],\n              y1: conversion.zones[0][1],\n              x2: conversion.zones[0][2],\n              y2: conversion.zones[0][3],\n              repeats,\n              fan_speed: mc1808FanSpeed(),\n              water_level: mc1808WaterLevel(),\n            }\n          : { entity_id: entityId, zone: conversion.zones, repeats },",
    'MC1808 zone service'
  );

  s = mustReplace(
    s,
    /const conversion = buildCleanZonePayload\(zones, mapTransform, imageWidth, imageHeight\);/,
    "const conversion = buildCleanZonePayload(zones, mapTransform, imageWidth, imageHeight);\n      if (isMc1808 && conversion.ok && conversion.zones.length !== 1) {\n        onError?.(t('errors.service_call_failed'));\n        return;\n      }",
    'single MC1808 zone guard'
  );

  s = mustReplace(
    s,
    /if \(spots\.length === 0\) \{\s*onError\?\.\(t\('toast\.select_spot_first'\)\);\s*return false;\s*\}/,
    "if (spots.length === 0) {\n        onError?.(t('toast.select_spot_first'));\n        return false;\n      }\n      if (isMc1808) {\n        onError?.(t('errors.service_call_failed'));\n        return false;\n      }",
    'MC1808 spot guard'
  );

  return s;
});


edit('src/components/VacuumMap/VacuumMap.scss', (s) => {
  const marker = "  &__image {\n";
  if (!s.includes(marker)) throw new Error('Pattern not found: image styles');
  const addition = "  &--image {\n    & .vacuum-map__content {\n      width: fit-content;\n      max-width: 100%;\n      height: auto;\n    }\n\n    & .vacuum-map__image {\n      width: auto;\n      max-width: 100%;\n      height: auto;\n    }\n  }\n\n";
  return s.replace(marker, addition + marker);
});

console.log('MC1808 image-map adapter patch applied.');

