from connection import should_start_hunt


def test_starts_when_parked_in_center():
    assert should_start_hunt({"huntSlug": "onix", "noCentro": True}, "larvitar")


def test_starts_when_no_hunt_at_all():
    assert should_start_hunt({"huntSlug": None, "noCentro": False}, "larvitar")
    assert should_start_hunt({}, "larvitar")


def test_keeps_account_already_hunting():
    assert not should_start_hunt({"huntSlug": "onix", "noCentro": False}, "larvitar")


def test_nothing_without_configured_hunt():
    assert not should_start_hunt({"noCentro": True}, None)
    assert not should_start_hunt({"noCentro": True}, "")
