"""Regenerate editor adapter mappings from the Python conversion engine."""
import json
from pathlib import Path
from core.layouts import EN_LAYOUT, RU_LAYOUT


def main():
    root = Path(__file__).resolve().parents[1]
    mappings = {
        "en_to_ru": dict(zip(EN_LAYOUT, RU_LAYOUT)),
        "ru_to_en": dict(zip(RU_LAYOUT, EN_LAYOUT)),
    }
    data = json.dumps(mappings, ensure_ascii=False, indent=2)
    (root / "adapters/vscode/layouts.json").write_text(data + "\n", encoding="utf-8")
    (root / "adapters/chromium/layouts.mjs").write_text(
        "// Generated from core/layouts.py.\nexport const layouts = " + data + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
