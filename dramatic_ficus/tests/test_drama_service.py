import json
import random

import pytest

from app.domain import PlantStatus, ValidationError
from app.services.drama_service import DramaService


def test_pool_has_distinct_phrases_and_rng_is_deterministic(settings):
    service = DramaService(settings.drama_pool_path, random.Random(42))
    service.load()
    expected = json.loads(settings.drama_pool_path.read_text(encoding="utf-8"))
    rng = random.Random(42)
    for status in PlantStatus:
        for level in range(1, 6):
            choices = expected[status.value][str(level)]
            assert len(set(choices)) >= 3
            for _ in range(12):
                assert service.choose_message(status, level) == rng.choice(choices)
    with pytest.raises(ValidationError):
        service.choose_message(PlantStatus.HEALTHY, True)


@pytest.mark.parametrize(("data", "error"), [
    (None, "Не удалось прочитать"), ("{", "Некорректный JSON"), ("[]", "объектом JSON"),
    ("{}", "healthy"), ('{"healthy": {"1": []}}', "healthy/1"),
    ('{"healthy": {"1": [" "]}}', "healthy/1"),
    ('{"healthy": {"1": ["текст"]}}', "healthy/2"),
])
def test_bad_pool_fails_startup(tmp_path, data, error):
    path = tmp_path / "pool.json"
    if data is not None:
        path.write_text(data, encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        DramaService(path).load()


def test_pool_is_read_once(settings, tmp_path):
    path = tmp_path / "pool.json"
    path.write_bytes(settings.drama_pool_path.read_bytes())
    service = DramaService(path)
    service.load()
    path.unlink()
    service.load()
    assert service.choose_message(PlantStatus.HEALTHY, 1)
