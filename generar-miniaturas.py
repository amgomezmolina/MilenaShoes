# generar-miniaturas.py — Milena's Shoes
#
# Genera miniaturas livianas (480x480, WebP calidad 78) en assets/car-thumb/
# para TODOS los productos de catalogo.json.
#
# Las usan:
#   - el carrusel "Disponibles ahora" de index.html
#   - las tarjetas del catalogo en productos.html y el carrito
# Las fotos originales de assets/ (hasta 1600x1600, ~150-240KB) solo se cargan
# en el lightbox (vista ampliada). Con 358 tarjetas, cargar las originales
# hacia la pagina muy pesada y en moviles el carrusel se congelaba.
#
# Uso:  python generar-miniaturas.py
# Requiere Pillow:  python -m pip install --user pillow
# Solo regenera las miniaturas cuya foto original es mas nueva.

import json
import os
import sys

from PIL import Image, ImageOps

THUMB_SIZE = 480
THUMB_QUALITY = 78

root = os.path.dirname(os.path.abspath(__file__))
src_dir = os.path.join(root, "assets")
out_dir = os.path.join(root, "assets", "car-thumb")
os.makedirs(out_dir, exist_ok=True)

with open(os.path.join(root, "catalogo.json"), encoding="utf-8-sig") as f:
    ids = sorted({int(p["id"]) for p in json.load(f)})

done = skipped = failed = 0
for pid in ids:
    src = os.path.join(src_dir, f"{pid}.webp")
    out = os.path.join(out_dir, f"{pid}.webp")
    if not os.path.exists(src):
        failed += 1
        print("FALTA foto:", src)
        continue
    if os.path.exists(out) and os.path.getmtime(out) > os.path.getmtime(src):
        skipped += 1
        continue
    try:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            ImageOps.fit(im, (THUMB_SIZE, THUMB_SIZE), Image.LANCZOS).save(
                out, "WEBP", quality=THUMB_QUALITY, method=6)
        done += 1
    except Exception as e:  # una foto danada no debe frenar las demas
        failed += 1
        print("ERROR", pid, e)

print(f"Listo. Generadas: {done}, ya al dia: {skipped}, fallidas: {failed}, total: {len(ids)}")
sys.exit(1 if failed else 0)
