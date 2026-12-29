"""Tegner terrenget med kartet over, som et vanlig bilde.

Bildet lages av skjermkortet uten et eget vindu. Da kan det vises i et vanlig felt, og
virker likt på X11, Wayland og Windows, og med både Qt 5 og Qt 6.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from math import cos, radians, sin, tan

from qgis.core import QgsPointXY, QgsRectangle
from qgis.PyQt.QtCore import QT_VERSION_STR, QPointF, QSize
from qgis.PyQt.QtGui import (
    QColor,
    QImage,
    QMatrix4x4,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
    QVector3D,
    QVector4D,
)

if QT_VERSION_STR.startswith("5"):
    from qgis.PyQt import QtGui as opengl
else:  # QGIS har ingen egen inngang til denne modulen i Qt 6.
    try:
        from PyQt6 import QtOpenGL as opengl
    except ImportError:
        opengl = None

from .heights import Heights, np

ANGLE = 40.0
"""Synsvinkelen loddrett, i grader."""
DEPTH_TEST, TRIANGLES, UNSIGNED_INT, FLOAT = 0x0B71, 0x0004, 0x1405, 0x1406
COLOR_AND_DEPTH = 0x4000 | 0x0100
STEPS = 600
"""Hvor mange steder langs siktlinjen som prøves når pekeren skal finnes igjen på bakken."""

VERTEX = """
attribute highp vec3 place;
attribute highp vec2 slope;
uniform highp mat4 view;
uniform highp vec4 image;
uniform highp float stretch;
varying highp vec2 at;
varying highp float light;
void main() {
    at = (place.xy - image.xy) / image.zw;
    highp vec3 normal = normalize(vec3(-slope * stretch, 1.0));
    light = dot(normal, normalize(vec3(-1.0, 1.0, 1.6)));
    gl_Position = view * vec4(place.xy, place.z * stretch, 1.0);
}
"""
FRAGMENT = """
uniform sampler2D map;
varying highp vec2 at;
varying highp float light;
void main() {
    highp vec3 color = texture2D(map, at).rgb;
    gl_FragColor = vec4(color * (0.45 + 0.65 * max(light, 0.0)), 1.0);
}
"""


class SceneError(Exception):
    """3D kan ikke vises på denne maskinen. Teksten kan vises til brukeren."""


@dataclass(frozen=True)
class Camera:
    """Hvor det ses fra: retningen og avstanden til stedet midt i bildet."""

    center: QgsPointXY
    height: float
    """Høyden midt i bildet, før den er overdrevet."""
    distance: float
    turn: float = 0.0
    """Himmelretningen det ses mot, i grader fra nord med klokken."""
    tilt: float = 45.0
    """Grader ned fra vannrett. 90 er rett ned."""
    stretch: float = 1.0
    """Hvor mye høydene er overdrevet."""

    def matrix(self, origin: QgsPointXY, size: QSize) -> QMatrix4x4:
        turn, tilt = radians(self.turn), radians(self.tilt)
        x, y = self.center.x() - origin.x(), self.center.y() - origin.y()
        target = QVector3D(x, y, self.height * self.stretch)
        ahead = QVector3D(sin(turn) * cos(tilt), cos(turn) * cos(tilt), -sin(tilt))
        up = QVector3D(sin(turn) * sin(tilt), cos(turn) * sin(tilt), cos(tilt))
        matrix = QMatrix4x4()
        matrix.perspective(ANGLE, size.width() / max(size.height(), 1), self.distance / 50, self.distance * 20)
        matrix.lookAt(target - ahead * self.distance, target, up)
        return matrix


def wanted_format() -> QSurfaceFormat:
    wanted = QSurfaceFormat()
    # Uten dette velger Qt OpenGL ES på Wayland med NVIDIA, og der finnes ikke versjon 2.1.
    wanted.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    wanted.setVersion(2, 1)
    wanted.setDepthBufferSize(24)
    return wanted


def distance_for(width: float) -> float:
    """Avstanden som gjør at så mange meter får plass i høyden."""
    return width / 2 / tan(radians(ANGLE / 2))


def project(camera: Camera, size: QSize, place: QgsPointXY, height: float) -> QPointF | None:
    """Hvor i bildet et sted havner. None når det er bak kameraet."""
    matrix = camera.matrix(camera.center, size)
    x, y = place.x() - camera.center.x(), place.y() - camera.center.y()
    point = matrix.map(QVector4D(x, y, height * camera.stretch, 1))
    if point.w() <= 0:
        return None
    return QPointF((point.x() / point.w() + 1) / 2 * size.width(), (1 - point.y() / point.w()) / 2 * size.height())


def place_at(camera: Camera, size: QSize, heights: Heights, at: QPointF) -> QgsPointXY | None:
    """Stedet på bakken som vises i dette punktet i bildet."""
    inverted, ok = camera.matrix(camera.center, size).inverted()
    if not ok:
        return None
    x, y = 2 * at.x() / size.width() - 1, 1 - 2 * at.y() / size.height()
    near, far = (inverted.map(QVector3D(x, y, z)) for z in (-1, 1))
    start = np.array([near.x() + camera.center.x(), near.y() + camera.center.y(), near.z()])
    ray = np.array([far.x() - near.x(), far.y() - near.y(), far.z() - near.z()])
    first, last = _within(start, ray, heights.area)
    if first >= last:
        return None

    def above(along):
        ground = heights.at(start[0] + ray[0] * along, start[1] + ray[1] * along)
        return start[2] + ray[2] * along - ground * camera.stretch

    for _ in range(2):  # Først grovt, og så nøyaktig der linjen går ned i bakken.
        along = np.linspace(first, last, STEPS)
        over = above(along)
        below = np.flatnonzero(over <= 0)
        if not below.size or below[0] == 0:
            return None
        first, last = along[below[0] - 1], along[below[0]]
    return QgsPointXY(float(start[0] + ray[0] * last), float(start[1] + ray[1] * last))


def _within(start, ray, area: QgsRectangle) -> tuple[float, float]:
    """Delen av siktlinjen som er over området."""
    first, last = 0.0, 1.0
    sides = ((area.xMinimum(), area.xMaximum()), (area.yMinimum(), area.yMaximum()))
    for axis, (low, high) in enumerate(sides):
        if abs(ray[axis]) < 1e-9:
            if not low <= start[axis] <= high:
                return 1.0, 0.0
            continue
        a, b = sorted(((low - start[axis]) / ray[axis], (high - start[axis]) / ray[axis]))
        first, last = max(first, a), min(last, b)
    return first, last


class _Functions:
    """De få funksjonene Qt ikke har egne klasser for. PyQt har dem ikke i alle pakker."""

    def __init__(self, context: QOpenGLContext):
        kind = ctypes.WINFUNCTYPE if sys.platform == "win32" else ctypes.CFUNCTYPE
        number, real, pointer = ctypes.c_uint, ctypes.c_float, ctypes.c_void_p
        for name, *arguments in (
            ("glViewport", ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
            ("glClearColor", real, real, real, real),
            ("glClear", number),
            ("glEnable", number),
            ("glDrawElements", number, ctypes.c_int, number, pointer),
        ):
            address = context.getProcAddress(name.encode())
            if not address:
                raise SceneError("3D krever OpenGL 2.1, som ikke er tilgjengelig her")
            setattr(self, name, kind(None, *arguments)(int(address)))


class Scene:
    """Terrenget og kartet hos skjermkortet. Lages først når 3D slås på."""

    def __init__(self):
        if opengl is None:
            raise SceneError("3D krever modulen QtOpenGL i PyQt6, som mangler her")
        wanted = wanted_format()
        self._context = QOpenGLContext()
        self._context.setFormat(wanted)
        self._surface = QOffscreenSurface()
        self._surface.setFormat(wanted)
        self._surface.create()
        self._program = self._points = self._corners = self._texture = self._buffer = None
        self._origin = QgsPointXY()
        self._shape: tuple[int, int] | None = None
        """Størrelsen på rutenettet som er lagt inn."""
        self._count = 0
        self._map_area = QgsRectangle()
        if not self._context.create() or not self._context.makeCurrent(self._surface):
            raise SceneError("3D krever OpenGL, som ikke er tilgjengelig her")
        try:
            self._gl = _Functions(self._context)
            self._program = opengl.QOpenGLShaderProgram()
            kinds = opengl.QOpenGLShader.ShaderTypeBit
            built = self._program.addShaderFromSourceCode(kinds.Vertex, VERTEX)
            built = built and self._program.addShaderFromSourceCode(kinds.Fragment, FRAGMENT)
            if not built or not self._program.link():
                raise SceneError("Skjermkortet kan ikke tegne 3D")
            self._points = opengl.QOpenGLBuffer(opengl.QOpenGLBuffer.Type.VertexBuffer)
            self._corners = opengl.QOpenGLBuffer(opengl.QOpenGLBuffer.Type.IndexBuffer)
            self._points.create()
            self._corners.create()
        finally:
            self._context.doneCurrent()

    def set_heights(self, heights: Heights) -> None:
        self._activate()
        rows, columns = heights.values.shape
        width, height = heights.cell
        self._origin = heights.area.center()
        points = np.empty((rows, columns, 5), np.float32)
        points[..., 0] = (np.arange(columns) + 0.5) * width - heights.area.width() / 2
        points[..., 1] = (heights.area.height() / 2 - (np.arange(rows) + 0.5) * height)[:, None]
        points[..., 2] = heights.values
        down, across = np.gradient(heights.values, height, width)
        points[..., 3], points[..., 4] = across, -down
        self._fill(self._points, points)
        if self._shape != (rows, columns):
            corner = np.arange(rows * columns, dtype=np.uint32).reshape(rows, columns)
            a, b, c, d = corner[:-1, :-1], corner[:-1, 1:], corner[1:, :-1], corner[1:, 1:]
            corners = np.stack([a, c, b, b, c, d], axis=-1)
            self._fill(self._corners, corners)
            self._shape, self._count = (rows, columns), corners.size
        self._context.doneCurrent()

    def set_map(self, image: QImage, area: QgsRectangle) -> None:
        """Kartet som legges over terrenget, og hva det dekker."""
        self._activate()
        if self._texture is not None:
            self._texture.destroy()
        texture = self._texture = opengl.QOpenGLTexture(image.convertToFormat(QImage.Format.Format_RGBA8888))
        texture.setWrapMode(opengl.QOpenGLTexture.WrapMode.ClampToEdge)
        texture.setMinMagFilters(opengl.QOpenGLTexture.Filter.LinearMipMapLinear, opengl.QOpenGLTexture.Filter.Linear)
        texture.setMaximumAnisotropy(8)  # Ellers blir grensene uklare der bakken ses på skrå.
        self._map_area = QgsRectangle(area)
        self._context.doneCurrent()

    def draw(self, camera: Camera, size: QSize, sky: QColor) -> QImage | None:
        """Bildet i denne størrelsen. None før både høydene og kartet er på plass."""
        if not self._count or self._texture is None:
            return None
        self._activate()
        if self._buffer is None or self._buffer.size() != size:
            form = opengl.QOpenGLFramebufferObjectFormat()
            form.setAttachment(opengl.QOpenGLFramebufferObject.Attachment.Depth)
            form.setSamples(4)
            self._buffer = opengl.QOpenGLFramebufferObject(size, form)
        if not self._buffer.bind():
            self._context.doneCurrent()
            raise SceneError("Skjermkortet kan ikke tegne 3D")
        gl, program = self._gl, self._program
        gl.glViewport(0, 0, size.width(), size.height())
        gl.glClearColor(sky.redF(), sky.greenF(), sky.blueF(), 1.0)
        gl.glClear(COLOR_AND_DEPTH)
        gl.glEnable(DEPTH_TEST)
        program.bind()
        self._texture.bind(0)
        program.setUniformValue("map", 0)
        program.setUniformValue("view", camera.matrix(self._origin, size))
        area = self._map_area
        x, y = area.xMinimum() - self._origin.x(), area.yMaximum() - self._origin.y()
        program.setUniformValue("image", QVector4D(x, y, area.width(), -area.height()))  # Bildet har nord øverst.
        program.setUniformValue("stretch", float(camera.stretch))
        self._points.bind()
        for name, start, length in (("place", 0, 3), ("slope", 12, 2)):
            program.enableAttributeArray(name)
            program.setAttributeBuffer(name, FLOAT, start, length, 20)
        self._corners.bind()
        gl.glDrawElements(TRIANGLES, self._count, UNSIGNED_INT, None)
        self._corners.release()
        self._points.release()
        program.release()
        self._buffer.release()
        image = self._buffer.toImage()
        self._context.doneCurrent()
        return image

    def dispose(self) -> None:
        """Slipp minnet hos skjermkortet, mens det fortsatt kan nås."""
        if self._context.makeCurrent(self._surface):
            for part in (self._texture, self._points, self._corners):
                if part is not None:  # Bufferne har en lengde i PyQt6, og kan ikke prøves som sanne.
                    part.destroy()
            self._texture = self._points = self._corners = self._buffer = self._program = None
            self._count = 0
            self._context.doneCurrent()
        self._surface.destroy()

    def _activate(self) -> None:
        if not self._context.makeCurrent(self._surface):
            raise SceneError("Skjermkortet svarer ikke. Slå 3D av og på igjen")

    @staticmethod
    def _fill(buffer: opengl.QOpenGLBuffer, values) -> None:
        buffer.bind()
        data = values.tobytes()
        buffer.allocate(data, len(data))
        buffer.release()
