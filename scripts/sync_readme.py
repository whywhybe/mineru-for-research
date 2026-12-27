"""Check the two guides and publish the Chinese version as the GitHub homepage."""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SWITCH = {
    "en": '<strong>English</strong> &nbsp;·&nbsp; <a href="README.md">简体中文</a>',
    "zh-CN": '<a href="README.en.md">English</a> &nbsp;·&nbsp; <strong>简体中文</strong>',
}


def read_guide(language):
    path = ROOT / f"README.{language}.md"
    guide = path.read_text(encoding="utf-8").strip()
    banner, navigation, body = guide.split("\n\n", 2)
    if navigation != f'<p align="center">\n  {SWITCH[language]}\n</p>':
        raise SystemExit(f"{path.name}: check the centered language switch")
    return guide, [banner, *body.split("\n\n")]


def signature(block):
    """Check the formatting and literal examples without comparing translated prose."""
    if block.startswith("```"):
        return block
    structure = re.findall(r"^(#+ |\| |\|-|- |> )", block, re.MULTILINE)
    literals = re.findall(r"`[^`\n]+`|\]\([^)]+\)|\d+(?:\.\d+)?", block)
    return structure, sorted(literals)


def build():
    _, en = read_guide("en")
    chinese, zh = read_guide("zh-CN")
    if en[0] != zh[0]:
        raise SystemExit("Banner mismatch between English and Chinese")
    if len(en) != len(zh):
        raise SystemExit(f"Different Markdown block counts: EN {len(en)}, ZH {len(zh)}")
    for i, (left, right) in enumerate(zip(en, zh), 1):
        if signature(left) != signature(right):
            raise SystemExit(f"Check paired block {i}: {left[:55]!r} / {right[:55]!r}")

    return chinese + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify without writing files")
    args = parser.parse_args()
    page = ROOT / "README.md"
    expected = build()
    if args.check:
        if not page.exists() or page.read_text(encoding="utf-8") != expected:
            raise SystemExit("README.md is stale. Run python scripts/sync_readme.py")
        print("Guide checks passed. README.md matches README.zh-CN.md.")
    else:
        page.write_text(expected, encoding="utf-8", newline="\n")
