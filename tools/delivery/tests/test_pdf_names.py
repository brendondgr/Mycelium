"""A name is text, whatever is in it: the contents page of a report must not read it
as markup. A stand-in listens for anybody who asks for the image in one."""

from __future__ import annotations

import io
import pathlib
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pypdf import PdfReader

from tools.delivery import daily_report_pdf
from tools.delivery.management.commands.render_sample_report import build_sample

PICTURE = pathlib.Path(__file__).parents[1] / "report_assets/mycelium-logo.png"


@pytest.fixture
def asked():
    """A stand-in on this computer; what it was asked for."""
    got = []

    class Listener(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 -- the library's name
            got.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(PICTURE.read_bytes())

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Listener)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", got
    server.shutdown()
    server.server_close()


def squeezed(text):
    return "".join(text.split())


@pytest.mark.parametrize("who", ["project", "theme", "lab", "department", "person"])
@pytest.mark.parametrize(
    "name",
    [
        "a <b study",
        "R&D <draft>",
        "Reef</b></a> & kelp",
        'Reef <img src="{web}/asked.png"/>',
        'Reef <img src="{file}"/>',
    ],
)
def test_a_name_is_printed_as_it_is_written(who, name, asked):
    name = name.replace("{web}", asked[0]).replace("{file}", str(PICTURE))
    data = build_sample("lab" if who in ("lab", "department") else "personal")
    if who == "project":
        for part in data.projects:
            part.label = name
        for block in data.alerts:
            object.__setattr__(block, "project_label", name)
    elif who == "theme":
        for section in data.parts[0].themes:
            section.label = name
    else:
        data = replace(data, display_name=name)
        data.parts[0].label = name
    pdf = daily_report_pdf.render_report_pdf(data)
    assert asked[1] == []
    printed = [squeezed(p.extract_text()) for p in PdfReader(io.BytesIO(pdf)).pages]
    assert squeezed(name) in "".join(printed)
    if who in ("project", "theme"):
        assert squeezed(name) in printed[1]  # the contents page
