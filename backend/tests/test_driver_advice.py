from driver_advice import advice


def test_hold_even_when_no_visible_damage():
    clear = dict(vehicle_type="CONTAINER", damages=[])
    assert "តែបន្ទាប់ពី" in advice([clear])
    assert "not clearance" in advice([clear], False)
    for result in [
        None,
        {},
        dict(clear, vehicle_type="UNKNOWN"),
        dict(clear, quality_issues=["dark"]),
    ]:
        assert "insufficient" in advice([result], False)
    assert "HOLD" in advice([dict(clear, components=[dict(status="UNCERTAIN")])], False)
    assert "HOLD" in advice([dict(clear, damages=[dict(severity="MINOR")])], False)


def test_urgent_including_second_pass_and_beyond_caption_limit():
    major = dict(component_code="CONTAINER_REAR_LEFT_CORNER_POST", severity="MAJOR")
    result = dict(
        vehicle_type="CONTAINER", damages=[{"severity": "MINOR"}] * 6 + [major]
    )
    assert "បង្គោលជ្រុងក្រោយឆ្វេង" in advice([result])
    assert "DO NOT USE" in advice([result], False)
    for issue in [
        dict(severity="CRITICAL"),
        dict(severity="MINOR", safety_warning="risk"),
    ]:
        result = dict(vehicle_type="UNKNOWN", damages=[], review_candidates=[issue])
        assert "ហាមប្រើប្រាស់" in advice([result])


def test_clearance_does_not_override_safety_holds():
    clean = dict(vehicle_type="CONTAINER", damages=[])
    assert advice([clean], False).startswith("✅")
    assert "Inspector cleared" in advice([clean], False, authorized=True)
    for result in [
        dict(clean, review_candidates=[dict(severity="MINOR")]),
        dict(clean, quality_issues=["blur"]),
        dict(clean, components=[dict(status="UNCERTAIN")]),
        dict(clean, damages=[dict(severity="MAJOR", verified=True)]),
        dict(clean, damages=[dict(severity="MINOR", verified=True, safety_warning="unsafe")]),
    ]:
        assert "✅" not in advice([result], False, authorized=True)
