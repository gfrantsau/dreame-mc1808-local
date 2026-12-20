"""Static checks for the user-facing entity layout."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMP = ROOT / "custom_components" / "dreame_mc1808"


def test_control_entities_are_exposed_on_the_existing_platforms():
    button = (COMP / "button.py").read_text()
    number = (COMP / "number.py").read_text()
    cleaning_controls = (COMP / "cleaning_controls.py").read_text()
    text = (COMP / "text.py").read_text()

    for name in ("Mc1808CleanRoomsButton", "Mc1808CleanZoneButton", "RegenerateMapButton", "RequestMapButton"):
        assert name in button
    for name in ("Mc1808RoomRepeatsNumber", "Mc1808ZoneRepeatsNumber"):
        assert name in number
    for name in ("Mc1808RoomIdsText", "Mc1808ZoneCoordinatesText"):
        assert name in text


def test_cleaning_controls_use_persistent_restore_state():
    code = (COMP / "cleaning_controls.py").read_text()
    assert "RestoreEntity" in code
    assert "async_get_last_state" in code
    assert "async_clean_rooms" in code
    assert "async_clean_zone" in code

def test_vacuum_is_the_device_main_entity():
    entity = (COMP / "entity.py").read_text()
    vacuum = (COMP / "vacuum.py").read_text()

    assert '_attr_has_entity_name = True' in entity
    assert '_attr_name = "Vacuum"' not in vacuum


def test_expected_entity_categories_are_present():
    sensor = (COMP / "sensor.py").read_text()
    select = (COMP / "select.py").read_text()
    number = (COMP / "number.py").read_text()
    cleaning_controls = (COMP / "cleaning_controls.py").read_text()
    text = (COMP / "text.py").read_text()
    switch = (COMP / "switch.py").read_text()
    button = (COMP / "button.py").read_text()
    time = (COMP / "time.py").read_text()

    assert sensor.count("EntityCategory.DIAGNOSTIC") >= 1
    assert "EntityCategory.CONFIG" in select
    assert "EntityCategory.CONFIG" in cleaning_controls
    assert "EntityCategory.CONFIG" in text
    assert "EntityCategory.CONFIG" in switch
    assert "EntityCategory.CONFIG" in button
    assert "EntityCategory.CONFIG" in time


def test_map_diagnostics_are_exposed():
    sensor = (COMP / "sensor.py").read_text()
    for key in ("map_source", "map_error", "map_last_update", "map_room_count"):
        assert re.search(rf'SensorSpec\("{key}"', sensor)


def test_documentation_uses_actual_entity_service_domain():
    for name in ("README.md", "README.ru.md"):
        content = (ROOT / name).read_text()
        assert "vacuum.clean_rooms" in content
        assert "vacuum.clean_zone" in content
        assert "dreame_mc1808.clean_rooms" not in content


def test_removed_duplicate_configuration_and_diagnostic_entities():
    text = (COMP / "text.py").read_text()
    sensor = (COMP / "sensor.py").read_text()
    init = (COMP / "__init__.py").read_text()

    assert "Mc1808VoicePackageText" not in text
    assert 'SensorSpec("warn_code"' not in sensor
    assert "_voice_package_text" in init
    assert "_warn_code" in init
    assert "_set_voice" in init
    assert "_clean_status" in init
    assert 'SensorSpec("clean_status"' not in sensor
    assert "SetVoiceButton" not in (COMP / "button.py").read_text()


def test_room_ids_has_explicit_icon():
    code = (COMP / "cleaning_controls.py").read_text()
    assert '_attr_icon = "mdi:format-list-numbered"' in code


def test_map_regeneration_button_is_a_configuration_entity():
    button = (COMP / "button.py").read_text()
    assert 'Regenerate map' in button
    assert 'RegenerateMapButton' in button
    assert '_attr_entity_category = EntityCategory.CONFIG' in button
    assert '_attr_icon = "mdi:map-marker-path"' in button



def test_water_tank_binary_sensor_is_exposed():
    init = (COMP / "__init__.py").read_text()
    coordinator = (COMP / "coordinator.py").read_text()
    binary_sensor = (COMP / "binary_sensor.py").read_text()

    assert "Platform.BINARY_SENSOR" in init
    assert '"water_box": (SIID_CLEAN, 9)' in coordinator
    assert "class Mc1808WaterTankSensor" in binary_sensor
    assert '_attr_name = "Water tank"' in binary_sensor
    assert 'value = int(self.coordinator.data.get("water_box"))' in binary_sensor
    assert "if value not in (0, 1):" in binary_sensor
    assert "return None" in binary_sensor
    assert 'f"{coordinator.device_uid}_water_tank"' in binary_sensor
