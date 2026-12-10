import re

CLOCK_EN = re.compile(r",?\s*t=\s*\d+(?:\.\d+)?\s*s\b")
CLOCK_KO = re.compile(r",?\s*\d+(?:\.\d+)?초(?=\s*$|\s*[;)])")


def drop_clock(text):
    return CLOCK_KO.sub("", CLOCK_EN.sub("", text or "")).strip()


def drop_clock_fields(event):
    event["situation_en"] = drop_clock(event["situation_en"])
    event["situation_ko"] = drop_clock(event["situation_ko"])
    return event
