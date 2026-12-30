"""En liten karttjener for testene, med WMS, WMTS og innlogging. Skriver porten sin til stdout.

Innloggingen svarer slik som Norge i bilder: 401 på feil passord, 499 uten token
og 498 på et token som ikke gjelder. /gamle-token gjør alle utdelte token ugyldige.
"""

import json
import struct
import sys
import zlib
from base64 import b64encode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import pi, sin
from urllib.parse import parse_qsl, urlsplit

WMS_COLOR, WMTS_COLOR, NIB_COLOR = (0, 200, 0), (0, 0, 200), (200, 0, 0)
PROJECTS = {
    # Navn: fargen på bildene, dato, type og hvor langt øst prosjektet går.
    "Testbygda 2024": ((0, 200, 200), "2024-05-15T00:00:00", 9, 200000),
    "Testbygda & omegn 2017": ((200, 0, 200), "2017-06-02T00:00:00", 1, 200000),
    "Testbygda 1956": ((90, 90, 90), "1956-07-15T00:00:00", 2, 101000),
    "Testbygda IR 2024": ((200, 100, 0), "2024-05-15T00:00:00", 7, 200000),
    "Satellitt 2023": ((0, 0, 0), "2023-08-31T00:00:00", 6, 200000),
}
IN_MOSAIC = {"Testbygda 2024", "Testbygda & omegn 2017"}
USER, PASSWORD = "kåre", "test:passord"  # finnes bare her

WMS = """<?xml version="1.0"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms" xmlns:xlink="http://www.w3.org/1999/xlink">
<Service><Name>WMS</Name><Title>Test</Title></Service>
<Capability><Request>
<GetCapabilities><Format>text/xml</Format><DCPType><HTTP><Get><OnlineResource xlink:href="{base}/wms?"/></Get></HTTP></DCPType></GetCapabilities>
<GetMap><Format>image/png</Format><DCPType><HTTP><Get><OnlineResource xlink:href="{base}/wms?"/></Get></HTTP></DCPType></GetMap>
</Request>
<Layer><Title>Alt</Title><CRS>EPSG:25833</CRS>
<EX_GeographicBoundingBox><westBoundLongitude>4</westBoundLongitude><eastBoundLongitude>32</eastBoundLongitude><southBoundLatitude>57</southBoundLatitude><northBoundLatitude>72</northBoundLatitude></EX_GeographicBoundingBox>
<Layer queryable="0"><Name>gronn</Name><Title>Grønt kart</Title></Layer>
<Layer queryable="0"><Name>kant</Name><Title>Skille</Title></Layer></Layer>
</Capability></WMS_Capabilities>"""

# Samme oppbygning som hos Kartverket: ett sett med fliser for hver UTM-sone.
WMTS = """<?xml version="1.0"?>
<Capabilities version="1.0.0" xmlns="http://www.opengis.net/wmts/1.0" xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:xlink="http://www.w3.org/1999/xlink">
<Contents><Layer><ows:Title>Topo</ows:Title><ows:Identifier>topograatone</ows:Identifier>
<Style isDefault="true"><ows:Identifier>default</ows:Identifier></Style><Format>image/png</Format>
<TileMatrixSetLink><TileMatrixSet>utm33n</TileMatrixSet></TileMatrixSetLink>
<ResourceURL format="image/png" resourceType="tile" template="{base}/fliser/{{TileMatrixSet}}/{{TileMatrix}}/{{TileRow}}/{{TileCol}}.png"/>
</Layer>
<TileMatrixSet><ows:Identifier>utm33n</ows:Identifier><ows:SupportedCRS>urn:ogc:def:crs:EPSG::25833</ows:SupportedCRS>
<TileMatrix><ows:Identifier>0</ows:Identifier><ScaleDenominator>3571.4285714</ScaleDenominator><TopLeftCorner>-2500000 9045984</TopLeftCorner><TileWidth>256</TileWidth><TileHeight>256</TileHeight><MatrixWidth>20000</MatrixWidth><MatrixHeight>20000</MatrixHeight></TileMatrix>
</TileMatrixSet></Contents></Capabilities>"""


def png(width: int, height: int, color: tuple[int, int, int]) -> bytes:
    return png_rows(width, height, (b"\0" + bytes(color) * width) * height)


def edge_png(width: int, height: int, box: str) -> bytes:
    """Mørkt i vest og lyst i øst. Skillet går i en bue på 6 m øst for grensen i testfilen."""
    left, bottom, right, top = map(float, box.split(","))
    rows = b""
    for row in range(height):
        north = top - (row + 0.5) * (top - bottom) / height
        east = 100100 + 6 * sin(pi * (north - 6600000) / 100)
        dark = min(max(round((east - left) * width / (right - left)), 0), width)
        rows += b"\0" + bytes((40, 60, 30)) * dark + bytes((190, 180, 120)) * (width - dark)
    return png_rows(width, height, rows)


def png_rows(width: int, height: int, rows: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def hill_tiff(width: int, height: int, top: float) -> bytes:
    """Flat mark i vest, og en skråning opp til ``top`` meter i øst. Den første ruten er uten data."""
    row = [max(0.0, 2 * (column + 0.5) / width - 1) * top for column in range(width)]
    data = struct.pack("<f", -32767) + struct.pack(f"<{width * height - 1}f", *(row * height)[1:])
    tags = [(256, 4, width), (257, 4, height), (258, 3, 32), (259, 3, 1), (262, 3, 1), (273, 4, 8)]
    tags += [(277, 3, 1), (278, 4, height), (279, 4, len(data)), (339, 3, 3)]
    entries = b"".join(struct.pack("<HHII", tag, kind, 1, value) for tag, kind, value in tags)
    return struct.pack("<2sHI", b"II", 42, 8 + len(data)) + data + struct.pack("<H", len(tags)) + entries + bytes(4)


class Handler(BaseHTTPRequestHandler):
    issued = 0
    oldest = 1

    def _projects(self, request: dict) -> None:
        """Samme svar som Norge i bilder gir, med bare noen av opplysningene."""
        east, _ = request["geometry"]["coordinates"]
        assert request["inputWkid"] == 25833 and request["returnMetadata"]
        found = [
            {"projectName": name, "metadata": {"photoDate": taken, "orthophotoType": kind, "pixelSize": 0.1, "inCache": name in IN_MOSAIC}, "geometry": None}
            for name, (_, taken, kind, limit) in PROJECTS.items()
            if east < limit
        ]
        self._send("application/json", json.dumps({"projects": found}).encode())

    def do_POST(self):
        text = self.rfile.read(int(self.headers["Content-Length"])).decode()
        if self.path == "/projects":
            self._projects(json.loads(text))
            return
        body = dict(parse_qsl(text))
        expected = "Basic " + b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if self.path != "/token/tilecache" or self.headers["Authorization"] != expected:
            self.send_error(401)
        elif body != {"client": "requestip", "expiration": "1440", "f": "json"}:
            self.send_error(400)
        else:
            Handler.issued += 1
            self._send("application/json", json.dumps({"token": f"t{Handler.issued}+/="}).encode())

    def _refused(self) -> bool:
        """Kontroller tokenet, og svar hvis det ikke gjelder."""
        token = self.headers.get("X-Esri-Authorization")
        good = {f"Bearer t{number}+/=" for number in range(Handler.oldest, Handler.issued + 1)}
        if token not in good:
            self.send_error(498 if token else 499, "Token")
        return token not in good

    def do_GET(self):
        url = urlsplit(self.path)
        query = {key.upper(): value for key, value in parse_qsl(url.query)}
        base = f"http://127.0.0.1:{self.server.server_port}"
        if url.path == "/gamle-token":
            Handler.oldest = Handler.issued + 1
            self._send("text/plain", b"")
        elif url.path.startswith("/wmts/utm33_euref89"):
            if self._refused():
                return
            if "/fliser/" in url.path:
                self._send("image/png", png(256, 256, NIB_COLOR))
            else:
                text = WMTS.format(base=f"{base}/wmts/utm33_euref89")
                self._send("text/xml", text.replace("topograatone", "Nib").encode())
        elif url.path == "/wms/prosjekter":
            if self._refused():
                return
            if query["LAYERS"] in PROJECTS:
                self._send("image/png", png(int(query["WIDTH"]), int(query["HEIGHT"]), PROJECTS[query["LAYERS"]][0]))
            else:
                self._send("text/xml", b"<ServiceExceptionReport><ServiceException>Ukjent lag.</ServiceException></ServiceExceptionReport>")
        elif query.get("REQUEST") == "GetCoverage":
            assert query["COVERAGE"] == f"nhm_{url.path[-13:-10]}_topo_25833" and query["CRS"] == "EPSG:25833"
            top = 40 if "dtm" in url.path else 60
            self._send("image/tiff", hill_tiff(int(query["WIDTH"]), int(query["HEIGHT"]), top))
        elif query.get("STYLES") == "feil":
            self.send_error(403)
        elif query.get("REQUEST") == "GetMap" and query["LAYERS"] == "kant":
            self._send("image/png", edge_png(int(query["WIDTH"]), int(query["HEIGHT"]), query["BBOX"]))
        elif query.get("REQUEST") == "GetMap":
            self._send("image/png", png(int(query["WIDTH"]), int(query["HEIGHT"]), WMS_COLOR))
        elif url.path == "/wms":
            self._send("text/xml", WMS.format(base=base).encode())
        elif url.path.endswith("WMTSCapabilities.xml"):
            self._send("text/xml", WMTS.format(base=base).encode())
        elif url.path.startswith("/fliser/utm33n/0/"):
            self._send("image/png", png(256, 256, WMTS_COLOR))
        else:
            self.send_error(404)

    def _send(self, kind: str, data: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_port)
    sys.stdout.flush()
    server.serve_forever()
