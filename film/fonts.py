from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

base = Path(__file__).parent
vendor = base.parent / "site/node_modules/@fontsource-variable"
for family, style, weight, label in [
    ("inter", "standard-normal", 840, "Heading"),
    ("inter", "standard-normal", 520, "Body"),
    ("inter", "standard-italic", 840, "Italic"),
    ("geist-mono", "wght-normal", 530, "Terminal"),
    ("geist-mono", "wght-normal", 690, "Result"),
]:
    path = vendor / family / "files" / f"{family}-latin-{style}.woff2"
    font = TTFont(path)
    axes = {i.axisTag:i.defaultValue for i in font["fvar"].axes}
    if "opsz" in axes:
        axes["opsz"] = 32 if weight > 600 else 16
    axes["wght"] = weight
    instantiateVariableFont(font, axes, inplace=True)
    font.flavor = None
    font.save(base / (label + ".ttf"))
