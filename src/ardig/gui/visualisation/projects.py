"""Prosjektene i Norge i bilder: hvilke som dekker et sted, og bildene fra dem.

Listen over prosjekter er åpen. Bildene kommer fra prosjekt-WMS-en, som bruker det
samme tokenet som flisene i bakgrunnskartet.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ElementTree
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

from qgis.core import QgsNetworkAccessManager, QgsPointXY, QgsRectangle
from qgis.PyQt.QtCore import QByteArray, QObject, QSize, pyqtSignal
from qgis.PyQt.QtGui import QImage
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from .nib import HEADER, NibError, NibLogin, safe_request

PROJECTS_URL = "https://backend-api.klienter-prod-k8s2.norgeibilder.no/projects"
WMS_URL = "https://services.norgeibilder.no/wms/prosjekter"
OTHER_IMAGES = {6, 7}
"""Satellittbilder og infrarøde bilder, som ikke er med i listen."""
KEPT = 8
"""Antall bilder som huskes, så det går fort å bla fram og tilbake."""


@dataclass(frozen=True)
class Project:
    name: str
    date: date | None
    pixel: float | None = None
    """Hvor mange meter hver piksel dekker."""
    in_mosaic: bool = False
    """Om bildet er med i mosaikken som bakgrunnskartet viser."""

    @property
    def label(self) -> str:
        taken = f"{self.date:%d.%m.%Y}" if self.date else "Uten dato"
        size = f" ({self.pixel * 100:.0f} cm)" if self.pixel else ""
        return f"{taken}  {self.name}{size}"


def read_projects(body: bytes) -> list[Project]:
    """Prosjektene i svaret fra tjenesten, de nyeste først."""
    try:
        found = []
        for project in json.loads(body)["projects"]:
            about = project.get("metadata") or {}
            if project["projectName"] and about.get("orthophotoType") not in OTHER_IMAGES:
                taken = about.get("photoDate")
                day = date.fromisoformat(taken[:10]) if taken else None
                used = bool(about.get("inCache"))
                found.append(Project(project["projectName"], day, about.get("pixelSize"), used))
    except (ValueError, KeyError, TypeError, AttributeError):
        raise NibError("Listen over prosjekter hos Norge i bilder kunne ikke leses") from None
    return sorted(found, key=lambda project: (_day(project), project.name), reverse=True)


def pick(projects: list[Project], wanted: Project | None) -> Project | None:
    """Prosjektet som skal vises: det brukeren valgte, eller det som er tatt nærmest i tid.

    Uten et valg vises bildet før det nyeste, for det nyeste ligger gjerne i kartet ved siden av.
    """
    if not projects or wanted in projects:
        return wanted if projects else None
    if wanted:
        return min(projects, key=lambda project: abs(_day(project) - _day(wanted)))
    return next((project for project in projects if project.date != projects[0].date), projects[0])


def _day(project: Project) -> date:
    return project.date or date.min


class ProjectService(QObject):
    """Henter listen og bildene uten at vinduet stopper. En ny forespørsel avbryter den forrige."""

    listed = pyqtSignal(object)
    """Prosjektene på stedet, de nyeste først."""
    received = pyqtSignal(object, object)
    """Et bilde, og utsnittet det dekker."""
    failed = pyqtSignal(str)

    def __init__(self, login: NibLogin, parent: QObject | None = None):
        super().__init__(parent)
        self._login = login
        self._replies: dict[str, QNetworkReply] = {}
        self._images: OrderedDict[str, QImage] = OrderedDict()

    def list_projects(self, place: QgsPointXY, system: int) -> None:
        request = safe_request(PROJECTS_URL)
        request.setRawHeader(b"Content-Type", b"application/json")
        body = {
            "geometry": {"type": "Point", "coordinates": [round(place.x()), round(place.y())]},
            "inputWkid": system,
            "returnMetadata": True,
        }
        network = QgsNetworkAccessManager.instance()
        self._follow("list", network.post(request, QByteArray(json.dumps(body).encode())), self._read_list)

    def fetch_image(self, project: Project, extent: QgsRectangle, size: QSize, system: str) -> None:
        url = f"{WMS_URL}?" + urlencode(
            {
                "SERVICE": "WMS",
                "VERSION": "1.3.0",
                "REQUEST": "GetMap",
                "LAYERS": project.name,
                "STYLES": "",
                "CRS": system,
                "BBOX": f"{extent.xMinimum()},{extent.yMinimum()},{extent.xMaximum()},{extent.yMaximum()}",
                "WIDTH": size.width(),
                "HEIGHT": size.height(),
                "FORMAT": "image/jpeg",
            }
        )
        if url in self._images:
            self._stop("image")
            self._images.move_to_end(url)
            self.received.emit(self._images[url], extent)
        else:
            self._get_image(url, extent, retry=True)

    def cancel(self) -> None:
        for kind in list(self._replies):
            self._stop(kind)

    def forget(self) -> None:
        self.cancel()
        self._images.clear()

    def _get_image(self, url: str, extent: QgsRectangle, retry: bool) -> None:
        try:
            token = self._login.valid_token()
        except NibError as error:
            self._stop("image")
            self.failed.emit(str(error))
            return
        request = safe_request(url)
        request.setRawHeader(HEADER.encode(), f"Bearer {token}".encode())
        reply = QgsNetworkAccessManager.instance().get(request)
        self._follow("image", reply, lambda status, body: self._read_image(url, extent, retry, status, body))

    def _follow(self, kind: str, reply: QNetworkReply, read: Callable[[int | None, bytes], None]) -> None:
        self._stop(kind)
        self._replies[kind] = reply

        def finished() -> None:
            reply.deleteLater()
            if self._replies.get(kind) is reply:
                del self._replies[kind]
                status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
                read(status, bytes(reply.readAll()))

        reply.finished.connect(finished)

    def _stop(self, kind: str) -> None:
        if reply := self._replies.pop(kind, None):
            reply.abort()

    def _read_list(self, status: int | None, body: bytes) -> None:
        try:
            if status != 200:
                raise NibError(f"Listen over prosjekter kunne ikke hentes ({status or 'ingen kontakt'})")
            projects = read_projects(body)
        except NibError as error:
            self.failed.emit(str(error))
        else:
            self.listed.emit(projects)

    def _read_image(self, url: str, extent: QgsRectangle, retry: bool, status: int | None, body: bytes) -> None:
        image = QImage()
        if status == 200 and image.loadFromData(body):
            self._images[url] = image
            if len(self._images) > KEPT:
                self._images.popitem(last=False)
            self.received.emit(image, extent)
            return
        code, reason = read_error(body)
        rejected = status in (401, 498, 499) or code in (498, 499)
        if retry and rejected:
            try:
                self._login.renew()
            except NibError as error:
                self.failed.emit(str(error))
            else:
                self._get_image(url, extent, retry=False)
            return
        if rejected:
            reason = "Norge i bilder godtok ikke tokenet"
        reason = reason.rstrip(". ") or f"Svar fra tjenesten: {status or 'ingen kontakt'}"
        self.failed.emit(f"Bildet kunne ikke hentes. {reason}")


def read_error(body: bytes) -> tuple[int | None, str]:
    """Feilkoden og forklaringen, fra JSON som ArcGIS gir eller XML fra en WMS."""
    try:
        error = json.loads(body)["error"]
        return error.get("code"), str(error.get("message") or "")
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        text = " ".join(ElementTree.fromstring(body).itertext())
    except ElementTree.ParseError:
        return None, ""
    return None, re.sub(r"\s+", " ", text).strip()[:200]
