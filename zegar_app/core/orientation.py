"""Geometry shared by display layouts, settings and optional animations."""
from PIL import Image

LANDSCAPE = "landscape"
PORTRAIT_LEFT = "portrait_left"
PORTRAIT_RIGHT = "portrait_right"
ORIENTATIONS = (LANDSCAPE, PORTRAIT_LEFT, PORTRAIT_RIGHT)
PORTRAIT_ORIENTATIONS = (PORTRAIT_LEFT, PORTRAIT_RIGHT)
MATRIX_SIZE = (64, 8)
PORTRAIT_SIZE = (8, 64)

def get_orientation(settings, size=MATRIX_SIZE):
    selected = settings.get("display", "orientation", LANDSCAPE)
    if size == MATRIX_SIZE and selected in PORTRAIT_ORIENTATIONS:
        return selected
    return LANDSCAPE

def pack_portrait(image, orientation):
    if image.size != PORTRAIT_SIZE:
        raise ValueError("Portrait frame must be 8×64")
    rotation = Image.Transpose.ROTATE_270 if orientation == PORTRAIT_LEFT else Image.Transpose.ROTATE_90
    return image.transpose(rotation)
