from __future__ import annotations

DOMAIN = "dreame_mc1808"
NAME = "Dreame MC1808 Local"
MODEL = "dreame.vacuum.mc1808"
VERSION = "0.9.11"

CONF_TOKEN = "token"
CONF_POLL_INTERVAL = "poll_interval"
CONF_CLOUD_USERNAME = "cloud_username"
CONF_CLOUD_PASSWORD = "cloud_password"
CONF_CLOUD_SERVER = "cloud_server"
DEFAULT_POLL_INTERVAL = 10
MIN_POLL_INTERVAL = 5
MAX_POLL_INTERVAL = 120

SIID_BATTERY = 2
SIID_VACUUM = 3
SIID_IDENTIFY = 17
SIID_CLEAN = 18
SIID_CONSUMABLES = 19
SIID_DND = 20
SIID_REMOTE = 21
SIID_WARNING = 22
SIID_MAP = 23
SIID_AUDIO = 24
SIID_TIME = 25
SIID_MAIN_BRUSH = 26
SIID_FILTER = 27
SIID_SIDE_BRUSH = 28

# Battery
BATTERY_AIID_HOME = 1
# Vacuum
VACUUM_AIID_START = 1
VACUUM_AIID_STOP = 2
VACUUM_AIID_PAUSE = 2  # 3.2 stop-sweeping = pause
CLEAN_AIID_STOP = 2  # 18.2 stop-clean = full stop
# Identify
IDENTIFY_AIID = 1
# Consumables
BRUSH_RESET_AIID = 1
FILTER_RESET_AIID = 1
SIDE_BRUSH_RESET_AIID = 1
# Remote
REMOTE_AIID_START = 1
REMOTE_AIID_STOP = 2
REMOTE_AIID_EXIT = 3
# Audio
AUDIO_AIID_SET_VOICE = 2
AUDIO_AIID_PLAY_SOUND = 3
# Map
MAP_PIID_VIEW = 1
MAP_PIID_FRAME_INFO = 2
MAP_PIID_OBJECT_NAME = 3
MAP_PIID_EXTEND_DATA = 4
MAP_PIID_ROBOT_TIME = 5
MAP_AIID_REQ = 1
MAP_AIID_UPDATE = 2
MAP_REQUEST_FRAME = '{"req_type":1,"frame_type":"I","force_type":1}'

# MC1808 clean-mode constants documented in the community MIoT configs.
CLEAN_MODE_WHOLE = 2
CLEAN_MODE_ROOM = 18
CLEAN_MODE_ZONE = 19
CLEAN_MODE_SPOT = 20
CLEAN_MODE_FAST_MAPPING = 21

FAN_SPEEDS = {
    0: "Silent",
    1: "Standard",
    2: "Strong",
    3: "Turbo",
}

WATER_LEVELS = {
    1: "Low",
    2: "Medium",
    3: "High",
}

CLEAN_MODES = dict(FAN_SPEEDS)  # one source of truth for property 18.6

CHARGING_STATES = {
    1: "Charging",
    2: "Not charging",
    4: "Charging complete",
    5: "Going to charge",
}

STATUS_NAMES = {
    1: "Cleaning",
    2: "Idle",
    3: "Paused",
    4: "Paused",
    5: "Returning",
    6: "Charging",
}

WORK_MODES = {
    0: "Idle",
    1: "Paused",
    2: "Auto clean",
    3: "Back home",
    4: "Partial clean",
    5: "Follow wall",
    6: "Charging",
    7: "Firmware update",
    8: "Factory test",
    9: "Wi-Fi setup",
    10: "Power off",
    11: "Factory",
    12: "Error report",
    13: "Remote control",
    14: "Sleep",
    15: "Self test",
    16: "Factory function test",
    17: "Standby",
    18: "Room clean",
    19: "Zone clean",
    20: "Spot clean",
    21: "Fast mapping",
}

TASK_STATUS = {
    0: "Completed",
    1: "Auto cleaning",
    2: "Zone cleaning",
    3: "Room cleaning",
    4: "Spot cleaning",
    5: "Fast mapping",
    6: "Auto cleaning paused",
    7: "Zone cleaning paused",
    8: "Room cleaning paused",
    9: "Spot cleaning paused",
    10: "Map cleaning paused",
    11: "Charging paused",
    12: "Back washing paused",
    13: "Room back washing paused",
    14: "Zone back washing paused",
    15: "Auto back washing paused",
    16: "Auto charging paused",
    17: "Selected charging paused",
    18: "Zone charging paused",
}

FAULT_CODES = {
    0: "No fault",
    1: "Drop",
    2: "Cliff",
    3: "Bumper",
    4: "Gesture",
    5: "Bumper repeat",
    6: "Drop repeat",
    7: "Optical flow",
    8: "Dust box missing",
    9: "Tank box missing",
    10: "Water box empty",
    11: "Box full",
    12: "Main brush",
    13: "Side brush",
    14: "Fan",
    15: "Left wheel motor",
    16: "Right wheel motor",
    17: "Turn suffocate",
    18: "Forward suffocate",
    19: "Charger",
    20: "Low battery",
    21: "Charging fault",
    22: "Battery percentage",
    23: "Heartbeat",
    24: "Camera occlusion",
    25: "Camera fault",
    26: "Battery event",
    27: "Forward-looking",
    28: "Gyroscope",
}

WARNING_CODES = {
    0: "Normal",
    1: "Drop",
    2: "Cliff",
    3: "Bumper",
    4: "Gesture",
    5: "Bumper repeat",
    6: "Drop repeat",
    7: "Optical flow",
    8: "No dust box",
    9: "No tank box",
    10: "Water box empty",
    11: "Box full",
    12: "Main brush",
    13: "Side brush",
    14: "Fan",
    15: "Left wheel motor",
    16: "Right wheel motor",
    17: "Turn suffocate",
    18: "Forward suffocate",
    19: "Charger",
    20: "Low battery",
    21: "Charging fault",
    22: "Battery percentage",
    23: "Heartbeat",
    24: "Camera occlusion",
    25: "Camera fault",
    26: "Battery event",
    27: "Forward-looking",
    28: "Gyroscope",
}
