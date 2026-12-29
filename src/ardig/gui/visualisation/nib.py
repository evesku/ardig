"""Norge i bilder: innlogging med GeoID, og token til karttjenesten.

Et token varer i ett døgn og gjelder bare IP-adressen det ble hentet fra. Det
sendes i en egen header, så det havner verken i adresser eller i innstillinger.
Passordet lagres bare når brukeren ber om det, og da kryptert av QGIS.
"""

from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ElementTree
from base64 import b64encode
from urllib.parse import quote, urlencode

from qgis.core import (
    QgsApplication,
    QgsAuthMethodConfig,
    QgsBlockingNetworkRequest,
    QgsCoordinateReferenceSystem,
    QgsSettings,
)
from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice, QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

TOKEN_URL = "https://backend-api.klienter-prod-k8s2.norgeibilder.no/token/tilecache"
TILE_HOST = "https://tilecache.norgeibilder.no"
SERVICES = {"EPSG:25832": "utm32_euref89", "EPSG:25833": "utm33_euref89", "EPSG:25835": "utm35_euref89"}
HEADER = "X-Esri-Authorization"
MINUTES = 24 * 60
SAVED = "ardig/nib"
"""Innstillingen med id-en til innloggingen i QGIS. Selve innloggingen står ikke her."""

WMTS = "{http://www.opengis.net/wmts/1.0}"
OWS = "{http://www.opengis.net/ows/1.1}"


class NibError(Exception):
    """Norge i bilder kan ikke brukes. Teksten kan vises til brukeren."""


class LoginRejected(NibError):
    """GeoID eller passord er feil, eller mangler."""


class TokenRejected(NibError):
    """Tokenet er for gammelt, eller gjelder en annen IP-adresse."""


class NibLogin:
    """Innloggingen til én bruker, og tokenet som gjelder nå."""

    def __init__(self):
        self._user = self._password = ""
        self._token = ""
        self._fetched = 0.0

    def log_in(self, user: str, password: str, remember: bool) -> bool:
        """Prøv innloggingen, og behold den hvis den virker.

        Svaret er False når den skulle huskes, men ikke ble lagret.
        """
        token = _fetch_token(user, password)
        self._user, self._password = user, password
        self._token, self._fetched = token, time.time()
        self._delete_saved()
        return self._save() if remember else True

    def forget(self) -> None:
        self._user = self._password = self._token = ""
        self._delete_saved()

    @property
    def known(self) -> bool:
        """Om det finnes en innlogging, i minnet eller lagret i QGIS."""
        return bool(self._user or QgsSettings().value(SAVED, ""))

    @property
    def age(self) -> float:
        """Hvor mange sekunder siden tokenet ble hentet."""
        return time.time() - self._fetched

    def renew(self) -> None:
        """Hent et nytt token. Et passord som blir avvist prøves ikke om igjen."""
        self._token = ""
        if not self._user:
            self._load()
        try:
            token = _fetch_token(self._user, self._password)
        except LoginRejected:
            self._user = self._password = ""
            raise
        self._token, self._fetched = token, time.time()

    def valid_token(self) -> str:
        """Tokenet som gjelder nå. Et som mangler eller snart er for gammelt, hentes på nytt."""
        if not self._token or self.age > MINUTES * 60 * 0.9:
            self.renew()
        return self._token

    def uri_for(self, system: QgsCoordinateReferenceSystem) -> str:
        """Kilden til QGIS for flisene i samme UTM-sone som filen."""
        self.valid_token()
        code = system.authid() if system.authid() in SERVICES else "EPSG:25833"
        url = _service_url(code)
        try:
            capabilities = self._capabilities(url)
        except TokenRejected:
            self.renew()
            capabilities = self._capabilities(url)
        choice = _choose_layer(capabilities, code)
        parts = {"crs": code, **choice, "url": url, f"http-header:{HEADER}": f"Bearer {self._token}"}
        # QGIS 3.34 kjenner ikke igjen image%2Fpng, så skråstrek og kolon må stå som de er.
        return urlencode(parts, safe="/:", quote_via=quote)

    def token_works(self) -> bool:
        """Spør tjenesten. Andre feil enn et avvist token teller ikke."""
        try:
            self._capabilities(_service_url("EPSG:25833"))
        except TokenRejected:
            return False
        except NibError:
            pass
        return True

    def _capabilities(self, url: str) -> bytes:
        request = safe_request(url)
        request.setRawHeader(HEADER.encode(), f"Bearer {self._token}".encode())
        return _send(request)

    # Lagring i QGIS, kryptert med hovedpassordet der.

    def _save(self) -> bool:
        manager = QgsApplication.authManager()
        config = QgsAuthMethodConfig("Basic")
        config.setName("Norge i bilder (GeoID)")
        config.setConfig("username", self._user)
        config.setConfig("password", self._password)
        if manager.isDisabled() or not manager.setMasterPassword(True):
            return False
        if not _succeeded(manager.storeAuthenticationConfig(config)):
            return False
        QgsSettings().setValue(SAVED, config.id())
        return True

    def _load(self) -> None:
        saved = QgsSettings().value(SAVED, "")
        if not saved:
            raise LoginRejected("Logg inn med GeoID først")
        manager, config = QgsApplication.authManager(), QgsAuthMethodConfig()
        if saved not in manager.configIds():
            QgsSettings().remove(SAVED)
            raise LoginRejected("Den lagrede innloggingen er slettet i QGIS. Logg inn på nytt")
        if not manager.setMasterPassword(True):
            raise NibError("Hovedpassordet i QGIS trengs for å bruke den lagrede innloggingen")
        if not _succeeded(manager.loadAuthenticationConfig(saved, config, True)):
            raise NibError("Den lagrede innloggingen kunne ikke leses")
        self._user, self._password = config.config("username"), config.config("password")

    def _delete_saved(self) -> None:
        if saved := QgsSettings().value(SAVED, ""):
            QgsApplication.authManager().removeAuthenticationConfig(saved)
            QgsSettings().remove(SAVED)


class LoginDialog(QDialog):
    """Spør om GeoID og passord, og lukkes først når innloggingen virker."""

    def __init__(self, login: NibLogin, parent: QWidget | None = None):
        super().__init__(parent)
        self._login = login
        self.saved = True
        self.setWindowTitle("Norge i bilder")
        self.setMinimumWidth(420)
        self.user, self.password = QLineEdit(), QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.remember = QCheckBox("Husk innloggingen")
        self.remember.setChecked(True)
        about = QLabel(
            "Logg inn med GeoID. Passordet lagres kryptert i QGIS når det skal huskes. "
            "QGIS kan spørre om hovedpassordet sitt, eller be deg lage et."
        )
        about.setWordWrap(True)
        # QFormLayout gir ellers ikke plass til alle linjene.
        about.setMinimumHeight(about.heightForWidth(390))
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setObjectName("error")

        roles = QDialogButtonBox.ButtonRole
        buttons = QDialogButtonBox()
        self.accept_button = buttons.addButton("Logg inn", roles.AcceptRole)
        buttons.addButton("Avbryt", roles.RejectRole)
        self.forget_button = buttons.addButton("Glem innloggingen", roles.ResetRole)
        self.forget_button.setVisible(login.known)
        self.forget_button.clicked.connect(self._forget)
        buttons.accepted.connect(self._try)
        buttons.rejected.connect(self.reject)

        form = QFormLayout(self)
        form.addRow(about)
        form.addRow("GeoID", self.user)
        form.addRow("Passord", self.password)
        form.addRow(self.remember)
        form.addRow(self.error)
        form.addRow(buttons)

    def _try(self) -> None:
        user, password = self.user.text().strip(), self.password.text()
        if not user or not password:
            self.error.setText("Fyll inn både GeoID og passord")
            return
        self.accept_button.setEnabled(False)
        self.error.setText("Logger inn …")
        try:
            self.saved = self._login.log_in(user, password, self.remember.isChecked())
        except NibError as error:
            self.error.setText(str(error))
            return
        finally:
            self.accept_button.setEnabled(True)
        self.password.clear()
        self.accept()

    def _forget(self) -> None:
        self._login.forget()
        self.reject()


def _fetch_token(user: str, password: str) -> str:
    request = safe_request(TOKEN_URL)
    credentials = b64encode(f"{user}:{password}".encode()).decode()
    request.setRawHeader(b"Authorization", f"Basic {credentials}".encode())
    request.setRawHeader(b"Content-Type", b"application/x-www-form-urlencoded")
    body = urlencode({"client": "requestip", "expiration": MINUTES, "f": "json"}).encode()
    try:
        token = json.loads(_send(request, body)).get("token")
    except (ValueError, AttributeError):
        token = None
    if not isinstance(token, str) or not token:
        raise NibError("Norge i bilder ga ikke noe token")
    return token


def _service_url(code: str) -> str:
    return f"{TILE_HOST}/wmts/{SERVICES[code]}?SERVICE=WMTS&REQUEST=GetCapabilities"


def safe_request(url: str) -> QNetworkRequest:
    request = QNetworkRequest(QUrl(url))
    # Innlogging og token skal ikke følge med til andre nettsteder.
    request.setAttribute(
        QNetworkRequest.Attribute.RedirectPolicyAttribute,
        QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy,
    )
    return request


def _send(request: QNetworkRequest, body: bytes | None = None) -> bytes:
    network = QgsBlockingNetworkRequest()
    if body is None:
        network.get(request, True)
    else:
        buffer = QBuffer()
        buffer.setData(QByteArray(body))
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        network.post(request, buffer, True)
    reply = network.reply()
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    if status == 200:
        return bytes(reply.content())
    if status == 401:
        raise LoginRejected("Feil GeoID eller passord")
    if status == 403:
        raise NibError("Brukeren har ikke tilgang til Norge i bilder")
    if status in (498, 499):
        raise TokenRejected("Norge i bilder godtok ikke tokenet")
    raise NibError(f"Norge i bilder svarte ikke som ventet ({status or 'ingen kontakt'})")


def _choose_layer(capabilities: bytes, code: str) -> dict[str, str]:
    """Det første laget i tjenesten, med et sett av fliser i riktig koordinatsystem."""
    try:
        contents = ElementTree.fromstring(capabilities).find(f"{WMTS}Contents")
        layer = contents.find(f"{WMTS}Layer")
        systems = {
            matrix.findtext(f"{OWS}Identifier"): matrix.findtext(f"{OWS}SupportedCRS") or ""
            for matrix in contents.findall(f"{WMTS}TileMatrixSet")
        }
        links = [link.text for link in layer.iter(f"{WMTS}TileMatrixSet")]
        matrix = next(name for name in links if systems[name].endswith(code.split(":")[1]))
        formats = [element.text for element in layer.findall(f"{WMTS}Format")]
        return {
            "layers": layer.findtext(f"{OWS}Identifier"),
            "styles": layer.findtext(f"{WMTS}Style/{OWS}Identifier") or "",
            "tileMatrixSet": matrix,
            "format": "image/jpeg" if "image/jpeg" in formats else formats[0],
        }
    except (ElementTree.ParseError, AttributeError, KeyError, IndexError, StopIteration):
        raise NibError("Beskrivelsen av tjenesten hos Norge i bilder kunne ikke leses") from None


def _succeeded(result) -> bool:
    # QGIS gir enten et ja eller nei, eller et par med objektet i tillegg.
    return bool(result[0] if isinstance(result, tuple) else result)
