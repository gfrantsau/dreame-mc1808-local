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

edit('src/hooks/useVacuumEntityIds.ts', (s) => {
  s = mustReplace(
    s,
    "import { useMemo } from 'react';\nimport { CARD_COMPANION_ENTITIES } from '@/config/entity-ui-mapping';\nimport { useDeviceEntities } from '@/contexts/useVacuumCard';",
    "import { useMemo } from 'react';\nimport { CARD_COMPANION_ENTITIES } from '@/config/entity-ui-mapping';\nimport { useDeviceEntities, useEntity, useHass, useConfig } from '@/contexts';",
    'MC1808 companion imports'
  );

  return mustReplace(
    s,
    /export function useVacuumEntityIds\(\): VacuumEntityIds \{[\s\S]*?\n\}/,
    "export function useVacuumEntityIds(): VacuumEntityIds {\n" +
      "  const { get } = useDeviceEntities();\n" +
      "  const entity = useEntity();\n" +
      "  const hass = useHass();\n" +
      "  const config = useConfig();\n\n" +
      "  return useMemo(() => {\n" +
      "    const ids: VacuumEntityIds = {};\n" +
      "    for (const [name, { platform, key }] of Object.entries(CARD_COMPANION_ENTITIES)) {\n" +
      "      ids[name as CardCompanionName] = get(platform, key);\n" +
      "    }\n\n" +
      "    const isMc1808 = entity.attributes.model === 'dreame.vacuum.mc1808' || config.entity.includes('dreame_mc1808');\n" +
      "    if (!isMc1808) return ids;\n\n" +
      "    const prefix = config.entity.replace(/^vacuum\\./, '');\n" +
      "    const selectId = 'select.' + prefix + '_cleaning_mode';\n" +
      "    const waterId = 'select.' + prefix + '_water_level';\n" +
      "    if (hass.states[selectId]) {\n" +
      "      ids.suctionLevel = selectId;\n" +
      "      delete ids.cleaningMode;\n" +
      "    }\n" +
      "    if (hass.states[waterId]) {\n" +
      "      ids.waterVolume = waterId;\n" +
      "    }\n" +
      "    return ids;\n" +
      "  }, [get, entity.attributes.model, config.entity, hass.states]);\n" +
      "}",
    'MC1808 companion resolution'
  );
});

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

  s = mustReplace(
    s,
    /const entries = await currentHass\.callWS<EntityRegistryEntry\[\]>\(\{ type: 'config\/entity_registry\/list' \}\);/,
    "const entries = await currentHass.callWS<EntityRegistryEntry[]>({ type: 'config/entity_registry/list' });\n        const normalizedEntries = entries.map((entry) => {\n          if (entry.translation_key) return entry;\n          const state = currentHass.states[entry.entity_id];\n          const text = (entry.entity_id + ' ' + String(state?.attributes?.friendly_name ?? '')).toLowerCase();\n          const aliases: Array<{ domain: string; key: string; translationKey: string }> = [\n            { domain: 'select', key: 'cleaning_mode', translationKey: 'suction_level' },\n            { domain: 'select', key: 'water_level', translationKey: 'water_volume' },\n            { domain: 'number', key: 'volume', translationKey: 'volume' },\n            { domain: 'switch', key: 'do_not_disturb', translationKey: 'dnd' },\n            { domain: 'switch', key: 'dnd', translationKey: 'dnd' },\n            { domain: 'time', key: 'dnd_start_time', translationKey: 'dnd_start' },\n            { domain: 'time', key: 'dnd_stop_time', translationKey: 'dnd_end' },\n          ];\n          const domain = entry.entity_id.split('.')[0];\n          const match = aliases.find((alias) =>\n            alias.domain === domain &&\n            (entry.entity_id.toLowerCase().includes('_' + alias.key) || text.includes(alias.key.replaceAll('_', ' ')))\n          );\n          return match ? { ...entry, translation_key: match.translationKey } : entry;\n        });",
    'MC1808 entity aliases'
  );

  s = mustReplace(
    s,
    /setIndex\(indexDeviceEntities\(entries, vacuum\.device_id, curatedCompanionKeys\(\)\)\);/,
    "setIndex(indexDeviceEntities(normalizedEntries, vacuum.device_id, curatedCompanionKeys()));",
    'MC1808 normalized index'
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


console.log('MC1808 image-map adapter patch applied.');

