"""Repository consistency checks (cheap guards against broken releases)."""
import json
import pathlib
import re

import yaml

REPO = pathlib.Path(__file__).resolve().parents[1]
COMP = REPO / "custom_components" / "dreame_mc1808"


def _flatten(node, prefix=""):
    keys = set()
    for key, value in node.items():
        path = f"{prefix}{key}"
        keys.add(path)
        if isinstance(value, dict):
            keys |= _flatten(value, path + ".")
    return keys


def test_manifest_is_hassfest_shaped():
    manifest = json.loads((COMP / "manifest.json").read_text())
    keys = list(manifest)
    assert keys[:2] == ["domain", "name"] and keys[2:] == sorted(keys[2:])   # hassfest ordering rule
    assert manifest["domain"] == COMP.name
    for required in ("version", "documentation", "issue_tracker", "codeowners", "requirements"):
        assert manifest.get(required)


def test_version_is_consistent_everywhere():
    manifest = json.loads((COMP / "manifest.json").read_text())["version"]
    const = re.search(r'^VERSION = "([^"]+)"', (COMP / "const.py").read_text(), re.M).group(1)
    assert manifest == const
    assert f"## [{manifest}]" in (REPO / "CHANGELOG.md").read_text()


def test_strings_match_english_translation_and_other_languages_are_complete():
    strings = json.loads((COMP / "strings.json").read_text())
    english = json.loads((COMP / "translations" / "en.json").read_text())
    assert strings == english
    for path in (COMP / "translations").glob("*.json"):
        translated = json.loads(path.read_text())
        assert _flatten(translated) == _flatten(english), f"{path.name} differs from en.json"


def test_every_flow_error_and_step_used_in_code_is_translated():
    code = (COMP / "config_flow.py").read_text()
    english = json.loads((COMP / "translations" / "en.json").read_text())
    errors = set(re.findall(r'(?:errors\[[^\]]+\] = |return |reason=)"([a-z_]+)"', code))
    assert {"invalid_auth", "invalid_captcha", "invalid_two_factor", "cloud_login_error"} <= errors
    for key in errors:
        assert key in english["config"]["error"] or key in english["config"]["abort"], key
    steps = set(re.findall(r"async def async_step_([a-z_]+)", code))
    config_steps, options_steps = set(english["config"]["step"]), set(english["options"]["step"])
    assert {"user", "options", "cloud_captcha", "cloud_two_factor", "reauth_confirm", "init"} <= steps
    for step in steps - {"reauth", "init"}:
        assert step in config_steps, step                    # config flow forms
    assert {"init", "cloud_captcha", "cloud_two_factor"} <= options_steps   # options flow forms


def test_services_yaml_matches_registered_services():
    services = yaml.safe_load((COMP / "services.yaml").read_text())
    registered = set(re.findall(r'async_register_entity_service\(\s*"([a-z_]+)"', (COMP / "vacuum.py").read_text()))
    assert registered == set(services)


def test_hacs_json_and_docs_present():
    hacs = json.loads((REPO / "hacs.json").read_text())
    assert hacs["name"] and hacs["homeassistant"]
    for name in ("README.md", "README.ru.md", "LICENSE", "CHANGELOG.md"):
        assert (REPO / name).exists(), name
