import json

from cast_app.backends.chromecast import ChromecastBackend, parse_static_targets
from cast_app.config import Settings


def test_parse_static_targets_list_and_legacy_dict():
    as_list = parse_static_targets(
        json.dumps([
            {"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"},
            {"name": "Office Display", "host": "192.0.2.11", "port": 8010},
        ])
    )
    assert len(as_list) == 2
    assert as_list[0].id == "living_room"
    assert as_list[1].id == "office_display"
    assert as_list[1].extra["port"] == 8010

    as_dict = parse_static_targets(
        json.dumps({
            "patio": {"name": "Patio Projector", "host": "192.0.2.12"},
        })
    )
    assert len(as_dict) == 1
    assert as_dict[0].id == "patio"
    assert as_dict[0].name == "Patio Projector"


def test_chromecast_backend_static_without_mdns():
    cfg = Settings(
        cast_token="secret",
        backend="chromecast",
        chromecast_mdns=False,
        targets_json=json.dumps([
            {"id": "living_room", "name": "Living Room TV", "host": "192.0.2.10"},
            {"id": "bedroom", "name": "Bedroom TV", "host": "192.0.2.11"},
        ]),
    )
    backend = ChromecastBackend(cfg)
    assert backend.is_configured() is True
    targets = backend.list_targets()
    assert [t.name for t in targets] == ["Bedroom TV", "Living Room TV"]
