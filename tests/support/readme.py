"""The table of options in the README. After changing an option: python -m tests.support.readme"""
import re

from tests.support.modules import ROOT, load

README = ROOT / "README.md"
PART = re.compile(r"(<!-- options: [^\n]*-->\n).*?(<!-- end of options -->)", re.DOTALL)


def table():
    options, usual = load("options"), load("cli_options")._usual_value
    rows = [f"| `{option.flag}`{'*' if option.lasting else ''} | {usual(option)} | {option.text} |" for option in options.OPTIONS]
    return "\n".join(["| Option | Default | What it does |", "| --- | --- | --- |", *rows]) + "\n"


def updated(text):
    return PART.sub(lambda part: part[1] + table() + part[2], text)


if __name__ == "__main__":
    README.write_text(updated(README.read_text(encoding="utf-8")), encoding="utf-8")
