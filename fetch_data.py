#!/usr/bin/env python3
"""
VU: individualiųjų studijų laisvų vietų duomenų rinkiklis (GitHub Actions / Pages).

Skriptas atsisiunčia VU dalykų lentelę, išanalizuoja „iš viso / užimta“ reikšmes
ir išsaugo rezultatą į `data.json`.
"""
from html.parser import HTMLParser
import json
import os
import re
import time
from urllib.parse import urljoin
import urllib.request

SOURCE_URL = (
    "https://www.vu.lt/ind/?p_lpd_srautas_id=46&p_kalba_name=lt"
    "&p_kam_skirta=25109&p_pad_id=-1&p_ind_dal_blokas_id="
)
OUT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json")
REFRESH_SECONDS = 300

MARKER = "dėst. kalba"
NAME_LANG_RE = re.compile(r"^(?P<name>.+?)\s*,\s*dėst\.\s*kalba:\s*(?P<lang>.+?)\s*$")
PLACES_RE = re.compile(r"(\d+)\s*/\s*(\d+)")


class _TableParser(HTMLParser):
    """Išskiria lentelės eilutes (<tr>) ir jų langelius (<td>) be išorinių bibliotekų."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row_stack = []
        self._cell_stack = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        attr_map = dict(attrs)
        if t == "tr":
            self._row_stack.append({"attrs": attr_map, "cells": []})
        elif t in ("td", "th") and self._row_stack:
            cell = {"parts": [], "links": [], "in_a": None}
            self._row_stack[-1]["cells"].append(cell)
            self._cell_stack.append(cell)
        elif t == "a" and self._cell_stack:
            href = attr_map.get("href", "")
            self._cell_stack[-1]["in_a"] = {"href": href, "parts": []}
        elif t == "br" and self._cell_stack:
            self._cell_stack[-1]["parts"].append(" ")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t == "a" and self._cell_stack:
            cell = self._cell_stack[-1]
            link = cell.get("in_a")
            if link is not None:
                text = " ".join("".join(link["parts"]).split())
                cell["links"].append((text, link["href"]))
                cell["in_a"] = None
        elif t in ("td", "th") and self._cell_stack:
            self._cell_stack.pop()
        elif t == "tr" and self._row_stack:
            row = self._row_stack.pop()
            self.rows.append(row)

    def handle_data(self, data):
        if self._cell_stack:
            cell = self._cell_stack[-1]
            cell["parts"].append(data)
            if cell["in_a"] is not None:
                cell["in_a"]["parts"].append(data)


def _norm(text):
    return " ".join(text.replace("\xa0", " ").split())


def fetch_html():
    req = urllib.request.Request(
        SOURCE_URL,
        headers={"User-Agent": "Mozilla/5.0 (vu-places-pages)"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        charset = r.headers.get_content_charset() or "windows-1257"
    try:
        return raw.decode(charset)
    except (LookupError, UnicodeDecodeError):
        return raw.decode("windows-1257", errors="replace")


def parse(html):
    parser = _TableParser()
    parser.feed(html)
    parser.close()

    faculty = ""
    good = []
    bad = []
    seen_ids = set()

    for row in parser.rows:
        cells = row["cells"]
        if not cells:
            continue
        cls = (row["attrs"].get("class") or "").lower()
        if "active" in cls.split() and len(cells) == 1:
            header = _norm("".join(cells[0]["parts"]))
            if header and header.upper() != "VILNIAUS UNIVERSITETAS":
                faculty = header
            continue

        texts = [_norm("".join(c["parts"])) for c in cells]
        if len(texts) < 11 or MARKER not in texts[1]:
            continue

        m_name = NAME_LANG_RE.match(texts[1])
        m_places = PLACES_RE.search(texts[7])
        if not m_name or not m_places:
            bad.append({"error": True, "raw": " | ".join(texts)[:300], "faculty": faculty})
            continue

        # VU sistemoje stulpelis „Vietų skaičius“ yra „iš viso / užimta“
        total = int(m_places.group(1))
        occupied = int(m_places.group(2))
        free = max(0, total - occupied)

        name = m_name.group("name").strip(" *")
        lang = m_name.group("lang").strip()
        credits = int(texts[2]) if texts[2].isdigit() else texts[2]
        hours = int(texts[3]) if texts[3].isdigit() else texts[3]
        exam = texts[4]
        mode = texts[5]
        lecturer = texts[6]
        requirements = "" if texts[9].lower() in ("", "nėra") else texts[9]
        block = texts[10]

        links = {}
        link_texts = []
        for label, href in cells[8]["links"]:
            low = label.lower()
            link_texts.append(label)
            if "aprašas" in low:
                links["syllabus"] = urljoin(SOURCE_URL, href)
            elif "tvarkaraštis" in low:
                links["schedule"] = urljoin(SOURCE_URL, href)

        note = texts[8]
        for lt in link_texts:
            if lt:
                note = note.replace(lt, "")
        note = _norm(note)

        cid = f"{faculty}|{name}|{lang}|{lecturer}|{block}"
        if cid in seen_ids:
            cid = f"{cid}|{len(good)}"
        seen_ids.add(cid)

        good.append({
            "id": cid,
            "faculty": faculty,
            "name": name,
            "lang": lang,
            "credits": credits,
            "hours": hours,
            "exam": exam,
            "mode": mode,
            "lecturer": lecturer,
            "total": total,
            "occupied": occupied,
            "free": free,
            "block": block,
            "requirements": requirements,
            "note": note,
            "syllabus": links.get("syllabus", ""),
            "schedule": links.get("schedule", ""),
        })

    return good, bad


def load_previous():
    if not os.path.exists(OUT_FILE):
        return {}
    try:
        with open(OUT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def build_state(html, prev_state=None):
    prev_state = prev_state or {}
    old_free = {c["id"]: c["free"] for c in prev_state.get("courses", [])}
    good, bad = parse(html)
    for c in good:
        prev = old_free.get(c["id"])
        c["prev_free"] = prev if prev is not None else None
    return {
        "courses": good,
        "unparsed": bad,
        "updated": int(time.time()),
        "ok": bool(good),
        "error": "" if good else "Nepavyko rasti nė vieno dalyko: puslapio struktūra pasikeitė.",
        "source": SOURCE_URL,
        "refresh_seconds": REFRESH_SECONDS,
    }


def main():
    prev_state = load_previous()
    try:
        html = fetch_html()
        state = build_state(html, prev_state)
    except Exception as e:
        state = {
            "courses": prev_state.get("courses", []),
            "unparsed": prev_state.get("unparsed", []),
            "updated": prev_state.get("updated"),
            "ok": bool(prev_state.get("courses")),
            "error": f"Atsisiuntimo klaida: {e}",
            "source": SOURCE_URL,
            "refresh_seconds": REFRESH_SECONDS,
        }

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Išsaugota {len(state['courses'])} dalykų -> {OUT_FILE}")


if __name__ == "__main__":
    main()
