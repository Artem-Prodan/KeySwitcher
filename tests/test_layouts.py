"""Check the canonical layouts and the generated adapter copies."""
import json
from pathlib import Path

import pytest

from core.layouts import (
    EN_NORMAL, EN_SHIFT, RU_NORMAL, RU_SHIFT,
    EN_LAYOUT, RU_LAYOUT, EN_TO_RU, RU_TO_EN,
)


@pytest.mark.parametrize("en,ru", [(EN_NORMAL, RU_NORMAL), (EN_SHIFT, RU_SHIFT)],
                         ids=["normal", "shift"])
def test_row_lengths(en, ru):
    assert len(en) == len(ru) == 47


@pytest.mark.parametrize(
    "source,target,forward,reverse",
    [(EN_LAYOUT, RU_LAYOUT, EN_TO_RU, RU_TO_EN),
     (RU_LAYOUT, EN_LAYOUT, RU_TO_EN, EN_TO_RU)],
    ids=["en-to-ru", "ru-to-en"],
)
def test_layout_mapping_and_round_trip(source, target, forward, reverse):
    assert len(source) == len(set(source)) == 94
    assert source.translate(forward) == target
    assert source.translate(forward).translate(reverse) == source


@pytest.mark.parametrize("adapter", ["vscode/layouts.json", "chromium/layouts.mjs"])
def test_generated_adapter_mappings(adapter):
    root = Path(__file__).resolve().parents[1]
    content = (root / "adapters" / adapter).read_text(encoding="utf-8")
    if adapter.endswith(".mjs"):
        prefix = "// Generated from core/layouts.py.\nexport const layouts = "
        assert content.startswith(prefix) and content.rstrip().endswith(";")
        content = content[len(prefix):].rstrip()[:-1]
    expected = {
        "en_to_ru": dict(zip(EN_LAYOUT, RU_LAYOUT)),
        "ru_to_en": dict(zip(RU_LAYOUT, EN_LAYOUT)),
    }
    assert json.loads(content) == expected, "Run python -m tools.generate_adapter_layouts"
