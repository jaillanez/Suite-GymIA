"""Marca del producto: el nombre que ve la gente sale de acá (frontend: app/core/brand.js).

Los nombres internos (rutas /api/gymia, base gymia, contenedores, loggers) no cambian.
"""
import os

BRAND_NAME = os.getenv('BRAND_NAME', 'Alma')
ASSISTANT_NAME = os.getenv('ASSISTANT_NAME', BRAND_NAME)
