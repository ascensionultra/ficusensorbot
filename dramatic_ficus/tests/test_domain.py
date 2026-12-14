import pytest

from app.domain import PlantStatus, ValidationError, clamp_humidity, get_status, validate_drama


@pytest.mark.parametrize(("humidity", "status"), [
    (0, PlantStatus.CRITICAL), (19, PlantStatus.CRITICAL), (20, PlantStatus.THIRSTY),
    (39, PlantStatus.THIRSTY), (40, PlantStatus.HEALTHY), (100, PlantStatus.HEALTHY),
])
def test_status_boundaries(humidity, status):
    assert get_status(humidity) == status


@pytest.mark.parametrize("value", [-1, 101, True, False, 20.0, "20"])
def test_invalid_humidity(value):
    with pytest.raises(ValidationError):
        get_status(value)


@pytest.mark.parametrize("value", [0, 6, True, 2.0, "2"])
def test_invalid_drama(value):
    with pytest.raises(ValidationError):
        validate_drama(value)


@pytest.mark.parametrize("value", range(1, 6))
def test_valid_drama(value):
    validate_drama(value)


def test_clamp():
    assert [clamp_humidity(value) for value in (-40, 35, 101)] == [0, 35, 100]
