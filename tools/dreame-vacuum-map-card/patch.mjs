import fs from 'node:fs';
import path from 'node:path';

const root = path.resolve(process.argv[2] || '.');

function file(name) {
  return path.join(root, name);
}

function edit(name, transform) {
  const target = file(name);
  const before = fs.readFileSync(target, 'utf8');
  const after = transform(before);
  if (after === before) {
    throw new Error(\`No change made to \${name}\`);
  }
  fs.writeFileSync(target, after);
}

function replaceOnce(text, from, to, label) {
  const index = text.indexOf(from);
  if (index < 0) throw new Error(\`Pattern not found: \${label}\`);
  return text.slice(0, index) + to + text.slice(index + from.length);
}

edit('src/utils/typeGuards.ts', (s) => {
  s = replaceOnce(
    s,
    "const cameraEntitySchema = entityIdSchema.refine((id) => id.startsWith('camera.'), {\\n  message: 'Expected camera.* entity',\\n});",
    "const cameraEntitySchema = entityIdSchema.refine((id) => id.startsWith('camera.'), {\\n  message: 'Expected camera.* entity',\\n});\\nconst mapEntitySchema = entityIdSchema.refine((id) => id.startsWith('camera.') || id.startsWith('image.'), {\\n  message: 'Expected camera.* or image.* entity',\\n});",
    'map schema'
  );
  s = replaceOnce(s, "map_entity: cameraEntitySchema.optional(),", "map_entity: mapEntitySchema.optional(),", 'map config schema');
  s += "\\nexport function isMapEntityId(entityId: unknown): entityId is string {\\n  return mapEntitySchema.safeParse(entityId).success;\\n}\\n";
  return s;
});

edit('src/main.tsx', (s) => {
  s = replaceOnce(
    s,
    "{ name: 'map_entity', selector: { entity: { domain: 'camera' } } },",
    "{ name: 'map_entity', selector: { entity: { domain: ['camera', 'image'] } } },",
    'visual map selector'
  );
  s = replaceOnce(
    s,
    "map_entity: 'Map camera (found automatically when empty)',",
    "map_entity: 'Map entity (found automatically when empty)',",
    'map label'
  );
  return s;
});

edit('src/utils/deviceEntities.ts', (s) => {
  s = replaceOnce(
    s,
    "export interface DeviceEntityIndex {\\n  entities: Map<string, string>;\\n  rooms: Map<string, string>;\\n  extras: DiscoveredEntity[];\\n}",
    "export interface DeviceEntityIndex {\\n  entities: Map<string, string>;\\n  rooms: Map<string, string>;\\n  extras: DiscoveredEntity[];\\n  mapEntityId?: string;\\n}",
    'device entity map field'
  );
  s = replaceOnce(
    s,
    "  const entities = new Map<string, string>();\\n  const rooms = new Map<string, string>();\\n  const extras: DiscoveredEntity[] = [];",
    "  const entities = new Map<string, string>();\\n  const rooms = new Map<string, string>();\\n  const extras: DiscoveredEntity[] = [];\\n\\n  const mapCandidates = entries\\n    .filter((entry) => {\\n      if (entry.device_id !== deviceId || entry.disabled_by) return false;\\n      const domain = entry.entity_id.split('.')[0];\\n      return domain === 'image' || domain === 'camera';\\n    })\\n    .map((entry) => {\\n      const domain = entry.entity_id.split('.')[0];\\n      const mapName = /map/i.test(entry.entity_id);\\n      return { entry, score: (domain === 'image' ? 100 : 0) + (mapName ? 10 : 0) };\\n    })\\n    .sort((a, b) => b.score - a.score);\\n  const mapEntityId = mapCandidates[0]?.entry.entity_id;",
    'map discovery'
  );
  s = replaceOnce(
    s,
    "  return { entities, rooms, extras };",
    "  return { entities, rooms, extras, mapEntityId };",
    'device entity return'
  );
  return s;
});

edit('src/hooks/useLoadDeviceEntities.ts', (s) => {
  s = replaceOnce(
    s,
    "export interface DeviceEntities {\\n  status: 'loading' | 'ready' | 'error';\\n  get: (domain: string, translationKey: string) => string | undefined;\\n  getRoom: (segmentId: number, domain: string, translationKey: string) => string | undefined;\\n  extras: DeviceEntityExtra[];\\n}",
    "export interface DeviceEntities {\\n  status: 'loading' | 'ready' | 'error';\\n  get: (domain: string, translationKey: string) => string | undefined;\\n  getMap: () => string | undefined;\\n  getRoom: (segmentId: number, domain: string, translationKey: string) => string | undefined;\\n  extras: DeviceEntityExtra[];\\n}",
    'device entity API'
  );
  s = replaceOnce(
    s,
    "  const [index, setIndex] = useState<DeviceEntityIndex>(EMPTY_INDEX);",
    "  const [index, setIndex] = useState<DeviceEntityIndex>(EMPTY_INDEX);",
    'index declaration'
  );
  s = replaceOnce(
    s,
    "      return {\\n        status,\\n        get: (domain, translationKey) =>\\n          ready ? index.entities.get(entityLookupKey(domain, translationKey)) : undefined,\\n        getRoom:",
    "      return {\\n        status,\\n        get: (domain, translationKey) =>\\n          ready ? index.entities.get(entityLookupKey(domain, translationKey)) : undefined,\\n        getMap: () => (ready ? index.mapEntityId : undefined),\\n        getRoom:",
    'device entity return API'
  );
  return s;
});

edit('src/components/DreameVacuumCard/DreameVacuumCard.tsx', (s) => {
  s = replaceOnce(
    s,
    "  const mapEntityId = resolveMapEntityId(config.map_entity, deviceEntities.get('camera', 'map'));",
    "  const mapEntityId = resolveMapEntityId(config.map_entity, deviceEntities.getMap());",
    'map entity resolution'
  );
  return s;
});

edit('src/components/CleaningModeModal/CustomizeMode.tsx', (s) => {
  s = replaceOnce(
    s,
    "  const mapEntityId = resolveMapEntityId(config.map_entity, get('camera', 'map'));",
    "  const mapEntityId = resolveMapEntityId(config.map_entity, useDeviceEntities().getMap());",
    'customize map entity resolution'
  );
  return s;
});

edit('src/utils/entityHelpers.ts', (s) => {
  s = s.replaceAll('cameraEntityId', 'mapEntityId').replaceAll('cameraEntity', 'mapEntity');
  s = replaceOnce(
    s,
    "  const roomsData = mapEntity?.attributes?.rooms as Record<string, { room_id: number; name: string }> | undefined;\\n  const roomNameById = new Map<number, string>();\\n\\n  if (roomsData) {\\n    Object.values(roomsData).forEach((room) => {\\n      roomNameById.set(room.room_id, resolveRoomName(room.room_id, room.name, roomNames));\\n    });\\n  }",
    "  const roomsData = mapEntity?.attributes?.rooms as\\n    | Array<{ room_id?: number; id?: number | string; name?: string }>\\n    | Record<string, { room_id?: number; id?: number | string; name?: string }>\\n    | undefined;\\n  const roomNameById = new Map<number, string>();\\n\\n  if (Array.isArray(roomsData)) {\\n    roomsData.forEach((room, index) => {\\n      const roomId = Number(room.room_id ?? room.id ?? index);\\n      if (!Number.isFinite(roomId)) return;\\n      const name = typeof room.name === 'string' && room.name ? room.name : \`Room \${roomId}\`;\\n      roomNameById.set(roomId, resolveRoomName(roomId, name, roomNames));\\n    });\\n  } else if (roomsData) {\\n    Object.values(roomsData).forEach((room, index) => {\\n      const roomId = Number(room.room_id ?? room.id ?? index);\\n      if (!Number.isFinite(roomId)) return;\\n      const name = typeof room.name === 'string' && room.name ? room.name : \`Room \${roomId}\`;\\n      roomNameById.set(roomId, resolveRoomName(roomId, name, roomNames));\\n    });\\n  }",
    'active rooms parser'
  );
  return s;
});

edit('src/utils/roomParser.ts', (s) => {
  s = replaceOnce(
    s,
    "interface CameraRoomData {",
    "interface MapRoomData {",
    'room data interface'
  );
  s = replaceOnce(
    s,
    "function parseRoomRings(room: CameraRoomData): RoomPoint[][] | undefined {",
    "function parseRoomRings(room: MapRoomData): RoomPoint[][] | undefined {",
    'room rings type'
  );
  s = replaceOnce(
    s,
    "  const roomsData = roomsValue as Record<string, CameraRoomData>;\\n  return Object.values(roomsData).map((room) => ({\\n    id: room.room_id,\\n    name: resolveRoomName(room.room_id, room.name, roomNames),",
    "  const entries: Array<[string, MapRoomData]> = Array.isArray(roomsValue)\\n    ? roomsValue.map((room, index) => [String(index), room as MapRoomData])\\n    : Object.entries(roomsValue as Record<string, MapRoomData>);\\n\\n  return entries.map(([key, room]) => {\\n    const roomId = Number(room.room_id ?? room.id ?? key);\\n    const roomName = typeof room.name === 'string' && room.name ? room.name : \`Room \${roomId}\`;\\n    return {\\n    id: roomId,\\n    name: resolveRoomName(roomId, roomName, roomNames),",
    'rooms array support'
  );
  s = replaceOnce(
    s,
    "    y: room.y,\\n  }));\\n}",
    "    y: room.y,\\n    };\\n  });\\n}",
    'rooms map closure'
  );
  return s;
});

edit('src/components/VacuumMap/VacuumMap.tsx', (s) => {
  s = replaceOnce(
    s,
    "  const chargerPosition = mapEntity?.attributes?.charger_position as VacuumPosition | undefined;",
    "  const chargerPosition = (mapEntity?.attributes?.charger_position ?? mapEntity?.attributes?.charger) as\\n    | VacuumPosition\\n    | undefined;",
    'charger fallback'
  );
  return s;
});

edit('src/hooks/useVacuumServices.ts', (s) => {
  s = replaceOnce(
    s,
    "  const { t } = useTranslation();",
    "  const { t } = useTranslation();\\n  const vacuumEntity = hass.states[entityId];\\n  const isMc1808 = vacuumEntity?.attributes?.model === 'dreame.vacuum.mc1808' || entityId.includes('dreame_mc1808');\\n\\n  const mc1808FanSpeed = () => {\\n    const value = vacuumEntity?.attributes?.fan_speed;\\n    if (typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= 3) return value;\\n    const key = String(value ?? '').toLowerCase();\\n    return ({ silent: 0, standard: 1, strong: 2, turbo: 3 } as Record<string, number>)[key] ?? 1;\\n  };\\n\\n  const mc1808WaterLevel = () => {\\n    const value = Number(vacuumEntity?.attributes?.water_level);\\n    return Number.isInteger(value) && value >= 1 && value <= 3 ? value : 3;\\n  };",
    'MC1808 service helpers'
  );

  s = replaceOnce(
    s,
    "      const success = await safeCallService(\\n        hass,\\n        'dreame_vacuum',\\n        'vacuum_clean_segment',\\n        {\\n          entity_id: entityId,\\n          segments,\\n          repeats,\\n        },\\n        onError,\\n        t('errors.service_call_failed')\\n      );",
    "      const success = await safeCallService(\\n        hass,\\n        isMc1808 ? 'vacuum' : 'dreame_vacuum',\\n        isMc1808 ? 'clean_rooms' : 'vacuum_clean_segment',\\n        isMc1808\\n          ? {\\n              entity_id: entityId,\\n              room_ids: segments,\\n              repeats,\\n              fan_speed: mc1808FanSpeed(),\\n              water_level: mc1808WaterLevel(),\\n            }\\n          : {\\n              entity_id: entityId,\\n              segments,\\n              repeats,\\n            },\\n        onError,\\n        t('errors.service_call_failed')\\n      );",
    'MC1808 room service'
  );

  s = replaceOnce(
    s,
    "        'dreame_vacuum',\\n        'vacuum_clean_zone',\\n        {\\n          entity_id: entityId,\\n          zone: conversion.zones,\\n          repeats,\\n        },",
    "        isMc1808 ? 'vacuum' : 'dreame_vacuum',\\n        isMc1808 ? 'clean_zone' : 'vacuum_clean_zone',\\n        isMc1808\\n          ? {\\n              entity_id: entityId,\\n              x1: conversion.zones[0][0],\\n              y1: conversion.zones[0][1],\\n              x2: conversion.zones[0][2],\\n              y2: conversion.zones[0][3],\\n              repeats,\\n              fan_speed: mc1808FanSpeed(),\\n              water_level: mc1808WaterLevel(),\\n            }\\n          : {\\n              entity_id: entityId,\\n              zone: conversion.zones,\\n              repeats,\\n            },",
    'MC1808 zone service'
  );

  s = replaceOnce(
    s,
    "        'dreame_vacuum',\\n        'vacuum_clean_spot',\\n        {\\n          entity_id: entityId,\\n          points: conversion.points,\\n          repeats,\\n        },",
    "        isMc1808 ? 'vacuum' : 'dreame_vacuum',\\n        isMc1808 ? 'clean_zone' : 'vacuum_clean_spot',\\n        isMc1808\\n          ? {\\n              entity_id: entityId,\\n              x1: Math.round(conversion.points[0][0] - 500),\\n              y1: Math.round(conversion.points[0][1] - 500),\\n              x2: Math.round(conversion.points[0][0] + 500),\\n              y2: Math.round(conversion.points[0][1] + 500),\\n              repeats,\\n              fan_speed: mc1808FanSpeed(),\\n              water_level: mc1808WaterLevel(),\\n            }\\n          : {\\n              entity_id: entityId,\\n              points: conversion.points,\\n              repeats,\\n            },",
    'MC1808 spot compatibility'
  );

  return s;
});

edit('src/components/CleaningModeModal/CustomizeMode.tsx', (s) => s);

console.log('Patched Dreame Vacuum Map Card for Home Assistant image.* map entities and Dreame MC1808 services.');
