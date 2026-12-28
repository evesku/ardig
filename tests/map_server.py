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


class Handler(BaseHTTPRequestHandler):
    issued = 0
    oldest = 1

    def do_POST(self):
        body = dict(parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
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
