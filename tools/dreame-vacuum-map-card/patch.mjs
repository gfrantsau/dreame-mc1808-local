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
    /export interface DeviceEntities \{[\s\S]*?get: \(domain: string, translationKey: string\) => string \| undefined;\n/,
    `export interface DeviceEntities {
  status: 'loading' | 'ready' | 'error';
  get: (domain: string, translationKey: string) => string | undefined;
  getMap: () => string | undefined;
`,
    'MC1808 getMap API'
  );
  s = mustReplace(
    s,
    /return useMemo\(\(\) => \{\n    const ready = status === 'ready';\n    return \{\n      status,\n      get: \(domain, translationKey\) =>\n        ready \? index\.entities\.get\(entityLookupKey\(domain, translationKey\)\) : undefined,/,
    `return useMemo(() => {
    const ready = status === 'ready';
    return {
      status,
      get: (domain, translationKey) =>
        ready ? index.entities.get(entityLookupKey(domain, translationKey)) : undefined,
      getMap: () => (ready ? index.mapEntityId : undefined),`,
    'MC1808 getMap implementation'
  );
  return s;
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
  s = mustReplace(s, /const chargerPosition = mapEntity\?\.attributes\?\.charger_position as VacuumPosition \| undefined;/, "const chargerPosition = (mapEntity?.attributes?.charger_position ?? mapEntity?.attributes?.charger) as VacuumPosition | undefined;", 'charger fallback');
  s = mustReplace(s, /const mapClassName = `vacuum-map\$\{isMapLocked \? ' vacuum-map--locked' : ''\}`;/, "const mapClassName = `vacuum-map${isMapLocked ? ' vacuum-map--locked' : ''}${mapEntityId.startsWith('image.') ? ' vacuum-map--image' : ''}`;", 'image map class');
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
  const addition = "  &--image {\n    & .vacuum-map__content {\n      width: 100%;\n      height: 100%;\n    }\n\n    & .vacuum-map__image {\n      width: 100%;\n      height: 100%;\n      max-width: 100%;\n      max-height: 100%;\n      object-fit: contain;\n    }\n  }\n\n";
  return s.replace(marker, addition + marker);
});



edit('src/hooks/useLoadDeviceEntities.ts', (s) => {
  return mustReplace(
    s,
    /const entries = await currentHass\.callWS<EntityRegistryEntry\[\]>\(\{ type: 'config\/entity_registry\/list' \}\);\s*if \(!active\) return;\s*setIndex\(indexDeviceEntities\(entries, vacuum\.device_id, curatedCompanionKeys\(\)\)\);/,
    \`const entries = await currentHass.callWS<EntityRegistryEntry[]>({ type: 'config/entity_registry/list' });
        if (!active) return;

        const normalizedEntries = entries.map((entry) => {
          if (entry.translation_key) return entry;
          const state = currentHass.states[entry.entity_id];
          const text = (
            entry.entity_id +
            ' ' +
            String(state?.attributes?.friendly_name ?? '')
          ).toLowerCase();

          const aliases: Array<{ domain: string; key: string; translationKey: string }> = [
            { domain: 'select', key: 'cleaning_mode', translationKey: 'cleaning_mode' },
            { domain: 'select', key: 'water_level', translationKey: 'water_volume' },
            { domain: 'number', key: 'volume', translationKey: 'volume' },
            { domain: 'switch', key: 'dnd', translationKey: 'dnd' },
            { domain: 'switch', key: 'save_map_mode', translationKey: 'map_saving' },
            { domain: 'switch', key: 'save_map_status', translationKey: 'map_saving' },
            { domain: 'time', key: 'dnd_start', translationKey: 'dnd_start' },
            { domain: 'time', key: 'dnd_start_time', translationKey: 'dnd_start' },
            { domain: 'time', key: 'dnd_end', translationKey: 'dnd_end' },
            { domain: 'time', key: 'dnd_stop_time', translationKey: 'dnd_end' },
          ];

          const domain = entry.entity_id.split('.')[0];
          const match = aliases.find(
            (alias) =>
              alias.domain === domain &&
              (
                entry.entity_id.toLowerCase().includes('_' + alias.key) ||
                text.includes(alias.key.replaceAll('_', ' '))
              )
          );

          return match ? { ...entry, translation_key: match.translationKey } : entry;
        });

        setIndex(indexDeviceEntities(normalizedEntries, vacuum.device_id, curatedCompanionKeys()));\`,
    'MC1808 entity registry aliases'
  );
});
 
edit('src/components/DreameVacuumCard/DreameVacuumCard.tsx', (s) => {
  return mustReplace(
    s,
    /const mapEntityId = resolveMapEntityId\(config\.map_entity, deviceEntities\.getMap\(\)\);\s*const cameraAttributes = mapEntityId \? hass\.states\[mapEntityId\]\?\.attributes : undefined;\s*const mapFloor = readLiveMapFloor\(entity\?\.attributes\.selected_map_id, cameraAttributes, loadedImageKey\);\s*const mapReady = mapFloor\.floorReady && mapFloor\.imageReady;/,
    \`const mapEntityId = resolveMapEntityId(config.map_entity, deviceEntities.getMap());
  const mapState = mapEntityId ? hass.states[mapEntityId] : undefined;
  const cameraAttributes = mapState?.attributes;
  const isImageMap = mapEntityId.startsWith('image.');
  const imageMapToken = isImageMap
    ? (
        typeof mapState?.attributes?.map_fetched_at === 'string'
          ? mapState.attributes.map_fetched_at
          : typeof mapState?.attributes?.entity_picture === 'string'
            ? mapState.attributes.entity_picture
            : mapState?.last_updated ?? null
      )
    : null;
  const mapFloor = isImageMap
    ? {
        floorId: null,
        floorReady: Boolean(mapState),
        imageToken: imageMapToken,
        imageKey: imageMapToken,
        imageReady: imageMapToken !== null && imageMapToken === loadedImageKey,
      }
    : readLiveMapFloor(entity?.attributes.selected_map_id, cameraAttributes, loadedImageKey);
  const mapReady = isImageMap ? mapFloor.imageReady : mapFloor.floorReady && mapFloor.imageReady;\`,
    'MC1808 image map readiness'
  );
});
 
edit('src/components/CleaningModeModal/CustomizeMode.tsx', (s) => {
  return mustReplace(
    s,
    /const mapEntityId = resolveMapEntityId\(config\.map_entity, getMap\(\)\);\s*const camera = mapEntityId \? hass\.states\[mapEntityId\] : undefined;\s*const mapFloor = readLiveMapFloor\(hass\.states\[config\.entity\]\?\.attributes\.selected_map_id, camera\?\.attributes\);/,
    \`const mapEntityId = resolveMapEntityId(config.map_entity, getMap());
  const camera = mapEntityId ? hass.states[mapEntityId] : undefined;
  const isImageMap = mapEntityId.startsWith('image.');
  const mapFloor = isImageMap
    ? { floorReady: Boolean(camera), imageReady: Boolean(camera) }
    : readLiveMapFloor(hass.states[config.entity]?.attributes.selected_map_id, camera?.attributes);\`,
    'MC1808 customize map readiness'
  );
});
 
edit('src/components/VacuumMap/VacuumMap.tsx', (s) => {
  s = mustReplace(
    s,
    /function measurePicture\(img: HTMLImageElement\): PictureRect \| null \{[\s\S]*?\n\}/,
    \`function measurePicture(img: HTMLImageElement): PictureRect | null {
  const rect = containedRect(img.offsetWidth, img.offsetHeight, img.naturalWidth, img.naturalHeight);
  return rect && { ...rect, left: img.offsetLeft + rect.left, top: img.offsetTop + rect.top };
}

interface ImageCrop {
  left: number;
  top: number;
  width: number;
  height: number;
}

function detectImageCrop(img: HTMLImageElement): ImageCrop | null {
  const width = img.naturalWidth;
  const height = img.naturalHeight;
  if (!width || !height) return null;

  try {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    if (!context) return null;
    context.drawImage(img, 0, 0);

    const image = context.getImageData(0, 0, width, height);
    const data = image.data;
    const patchSize = Math.max(4, Math.min(24, Math.floor(Math.min(width, height) / 40)));
    const cornerPatches = [
      { x: 0, y: 0 },
      { x: Math.max(0, width - patchSize), y: 0 },
      { x: 0, y: Math.max(0, height - patchSize) },
      { x: Math.max(0, width - patchSize), y: Math.max(0, height - patchSize) },
    ];

    let background = { r: 0, g: 0, b: 0 };
    let bestVariance = Number.POSITIVE_INFINITY;

    for (const corner of cornerPatches) {
      let count = 0;
      let sumR = 0;
      let sumG = 0;
      let sumB = 0;
      const values: number[] = [];

      for (let y = corner.y; y < Math.min(height, corner.y + patchSize); y += 1) {
        for (let x = corner.x; x < Math.min(width, corner.x + patchSize); x += 1) {
          const index = (y * width + x) * 4;
          const r = data[index];
          const g = data[index + 1];
          const b = data[index + 2];
          const a = data[index + 3];
          if (a < 8) continue;
          const luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
          values.push(luminance);
          sumR += r;
          sumG += g;
          sumB += b;
          count += 1;
        }
      }

      if (!count) continue;
      const mean = values.reduce((total, value) => total + value, 0) / count;
      const variance = values.reduce((total, value) => total + (value - mean) ** 2, 0) / count;

      if (variance < bestVariance) {
        bestVariance = variance;
        background = {
          r: Math.round(sumR / count),
          g: Math.round(sumG / count),
          b: Math.round(sumB / count),
        };
      }
    }

    const step = Math.max(1, Math.floor(Math.max(width, height) / 700));
    const threshold = 26;
    let minX = width;
    let minY = height;
    let maxX = -1;
    let maxY = -1;

    for (let y = 0; y < height; y += step) {
      for (let x = 0; x < width; x += step) {
        const index = (y * width + x) * 4;
        const alpha = data[index + 3];
        if (alpha < 8) continue;

        const distance =
          Math.abs(data[index] - background.r) +
          Math.abs(data[index + 1] - background.g) +
          Math.abs(data[index + 2] - background.b);

        if (distance < threshold) continue;

        minX = Math.min(minX, x);
        minY = Math.min(minY, y);
        maxX = Math.max(maxX, x);
        maxY = Math.max(maxY, y);
      }
    }

    if (maxX < minX || maxY < minY) return null;

    const padding = Math.max(12, Math.round(Math.max(maxX - minX + 1, maxY - minY + 1) * 0.04));
    minX = Math.max(0, minX - padding);
    minY = Math.max(0, minY - padding);
    maxX = Math.min(width - 1, maxX + padding);
    maxY = Math.min(height - 1, maxY + padding);

    return {
      left: minX,
      top: minY,
      width: maxX - minX + 1,
      height: maxY - minY + 1,
    };
  } catch {
    return null;
  }
}\`,
    'MC1808 image crop detector'
  );

  s = mustReplace(
    s,
    /const \[imageDimensions, setImageDimensions\] = useState\(\{ width: 0, height: 0 \}\);/,
    \`const [imageDimensions, setImageDimensions] = useState({ width: 0, height: 0 });
  const [imageCrop, setImageCrop] = useState<ImageCrop | null>(null);\`,
    'MC1808 image crop state'
  );

  s = mustReplace(
    s,
    /if \(!mapUrl \|\| !img\.naturalWidth \|\| !img\.naturalHeight\) return;\s*setImageDimensions\(\{ width: img\.naturalWidth, height: img\.naturalHeight \}\);/,
    \`if (!mapUrl || !img.naturalWidth || !img.naturalHeight) return;
      setImageDimensions({ width: img.naturalWidth, height: img.naturalHeight });
      setImageCrop(mapEntityId.startsWith('image.') ? detectImageCrop(img) : null);\`,
    'MC1808 crop on image load'
  );

  s = mustReplace(
    s,
    /contentStyle=\{\{\s*width: '100%',\s*height: '100%',\s*display: 'flex',\s*alignItems: 'center',\s*justifyContent: 'center',\s*\}\}/,
    \`contentStyle={{
              width: mapEntityId.startsWith('image.') ? 'fit-content' : '100%',
              height: mapEntityId.startsWith('image.') ? 'fit-content' : '100%',
              display: mapEntityId.startsWith('image.') ? 'block' : 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}\`,
    'MC1808 crop transform content sizing'
  );

  s = mustReplace(
    s,
    /<div className="vacuum-map__content">/,
    \`<div
              className="vacuum-map__viewport"
              style={{
                width: imageCrop?.width ?? imageDimensions.width,
                height: imageCrop?.height ?? imageDimensions.height,
              }}
            >
              <div
                className="vacuum-map__content"
                style={
                  imageCrop
                    ? {
                        width: imageDimensions.width,
                        height: imageDimensions.height,
                        transform: \\\`translate(\${-imageCrop.left}px, \${-imageCrop.top}px)\\\`,
                      }
                    : {
                        width: imageDimensions.width || undefined,
                        height: imageDimensions.height || undefined,
                      }
                }
              >\`,
    'MC1808 crop viewport'
  );

  s = mustReplace(
    s,
    /            <\/div>\s*<\/TransformComponent>/,
    \`              </div>
            </div>
          </TransformComponent>\`,
    'MC1808 crop viewport close'
  );

  return s;
});

edit('src/components/VacuumMap/VacuumMap.scss', (s) => {
  const marker = "  &__image {\\n";
  if (!s.includes(marker)) throw new Error('Pattern not found: image styles');
  const addition = \`  &--image {
    & .vacuum-map__viewport {
      position: relative;
      overflow: hidden;
      border-radius: 0.9375rem;
    }

    & .vacuum-map__content {
      width: auto;
      height: auto;
    }

    & .vacuum-map__image {
      width: 100%;
      height: 100%;
      max-width: none;
      max-height: none;
      object-fit: fill;
    }
  }

\`;
  return s.replace(marker, addition + marker);
});
console.log('MC1808 image-map adapter patch applied.');

