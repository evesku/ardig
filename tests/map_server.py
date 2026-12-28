"""En liten karttjener for testene, med WMS og WMTS. Skriver porten sin til stdout."""

import struct
import sys
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

WMS_COLOR, WMTS_COLOR = (0, 200, 0), (0, 0, 200)

WMS = """<?xml version="1.0"?>
<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms" xmlns:xlink="http://www.w3.org/1999/xlink">
<Service><Name>WMS</Name><Title>Test</Title></Service>
<Capability><Request>
<GetCapabilities><Format>text/xml</Format><DCPType><HTTP><Get><OnlineResource xlink:href="{base}/wms?"/></Get></HTTP></DCPType></GetCapabilities>
<GetMap><Format>image/png</Format><DCPType><HTTP><Get><OnlineResource xlink:href="{base}/wms?"/></Get></HTTP></DCPType></GetMap>
</Request>
<Layer><Title>Alt</Title><CRS>EPSG:25833</CRS>
<EX_GeographicBoundingBox><westBoundLongitude>4</westBoundLongitude><eastBoundLongitude>32</eastBoundLongitude><southBoundLatitude>57</southBoundLatitude><northBoundLatitude>72</northBoundLatitude></EX_GeographicBoundingBox>
<Layer queryable="0"><Name>gronn</Name><Title>Grønt kart</Title></Layer></Layer>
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
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\0" + bytes(color) * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        query = {key.upper(): value for key, value in parse_qsl(url.query)}
        base = f"http://127.0.0.1:{self.server.server_port}"
        if query.get("STYLES") == "feil":
            self.send_error(403)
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
    server = HTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_port)
    sys.stdout.flush()
    server.serve_forever()
