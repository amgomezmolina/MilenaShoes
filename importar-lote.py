# importar-lote.py — Milena's Shoes
#
# Carga un LOTE nuevo de inventario (un Excel + sus fotos) a la web.
#
# El lote es una carpeta con:
#   - un Excel con columnas: NUMERO, MARCA, GENERO, TALLA, REFERENCIA, PRECIO COMPRA
#     (opcionales: PRECIO VENTA / VENTA, CATEGORIA)
#   - las fotos nombradas con el NUMERO de la fila: 1.jpeg, 2.png, ...
#
# Los NUMERO del lote (1, 2, 3...) chocan con los IDs que ya existen en la web,
# asi que cada fila recibe un ID nuevo a continuacion del ultimo (366, 367, ...).
# Primero las zapatillas y despues los conjuntos, para que cada grupo quede seguido.
# La equivalencia fila -> ID queda en lotes-importados.csv (archivo local, no se publica).
#
# Que hace:
#   1. Convierte las fotos a assets/{id}.webp (max 1600px, calidad 82)
#   2. Agrega los productos a catalogo.json (conjuntos con "c":"C")
#   3. Con --maestro, tambien agrega las filas al Excel maestro assets/LISTA ZAPATILLAS.xlsx
#      (antes guarda una copia de respaldo). Hazlo cuando la vista previa este aprobada,
#      porque actualizar-inventario.ps1 regenera catalogo.json SOLO desde el Excel maestro.
#
# Filas sin foto NO se publican (quedan anotadas para cargarlas cuando llegue la foto).
# Volver a correrlo con el mismo lote no duplica nada.
#
# Uso:
#   python importar-lote.py "D:\MILENASHOES\ZAPATILLAS Y CONJUNTOS"
#   python importar-lote.py "D:\MILENASHOES\ZAPATILLAS Y CONJUNTOS" --maestro
#
# Requiere: python -m pip install --user pillow openpyxl

import csv
import datetime
import glob
import json
import os
import re
import shutil
import sys

import openpyxl
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.abspath(__file__))
CATALOGO = os.path.join(ROOT, "catalogo.json")
MAESTRO = os.path.join(ROOT, "assets", "LISTA ZAPATILLAS.xlsx")
REGISTRO = os.path.join(ROOT, "lotes-importados.csv")
FOTO_MAX = 1600
FOTO_CALIDAD = 82
# En el Excel maestro la columna VENTA de TODAS las zapatillas es la formula =COSTO+45000.
# Si el lote no trae precio de venta, a las zapatillas se les aplica esa misma regla.
# A los conjuntos NO (la regla es de zapatos): quedan sin precio hasta que la dueña lo defina.
MARGEN_ZAPATILLAS = 45000

# Misma limpieza que actualizar-inventario.ps1 (mantener las dos tablas iguales)
ERRATAS = {"NE BALANCE": "NEW BALANCE", "OF WHITE": "OFF WHITE", "LOIS VUITTON": "LOUIS VUITTON",
           "SKRCHERS": "SKECHERS", "OC ON CLOUD": "ON CLOUD"}
MODELO_COMO_MARCA = {"SAMBA": "ADIDAS", "SUPERSTAR": "ADIDAS", "UNDER": "UNDER ARMOUR", "JORDAN": "NIKE"}


def texto(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip().upper()
    for k, v in ERRATAS.items():
        s = re.sub(r"\b" + re.escape(k) + r"\b", v, s)
    return s


def talla(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip().upper()
    m = re.match(r"^(EU )?(\d+) AL (\d+)$", s)
    if m:
        return f"EU {m.group(2)} AL {m.group(3)}"
    # Tallas de ropa: "M & L" -> "M Y L", "S/M/L" -> "S Y M Y L"
    letras = re.findall(r"\b(XXS|XS|S|M|L|XL|XXL)\b", s)
    if letras and re.fullmatch(r"[\sSMLX&,/Y-]+", s):
        return " Y ".join(dict.fromkeys(letras))
    return s


def genero(s):
    s = texto(s)
    return "H" if s == "H" else "M" if s == "M" else "U"


def leer_lote(carpeta):
    xls = [f for f in glob.glob(os.path.join(carpeta, "*.xlsx")) if not os.path.basename(f).startswith("~$")]
    if len(xls) != 1:
        sys.exit(f"ERROR: se esperaba 1 Excel en {carpeta}, hay {len(xls)}")
    ws = openpyxl.load_workbook(xls[0], data_only=True).worksheets[0]
    filas = list(ws.iter_rows(values_only=True))
    head = [texto(h) for h in filas[0]]

    def col(*nombres):
        for n in nombres:
            if n in head:
                return head.index(n)
        return None

    c = {k: col(*v) for k, v in {
        "num": ["NUMERO"], "marca": ["MARCA"], "gen": ["GENERO"], "talla": ["TALLA"],
        "ref": ["REFERENCIA"], "costo": ["PRECIO COMPRA", "COSTO"],
        "venta": ["PRECIO VENTA", "VENTA", "PRECIO"], "cat": ["CATEGORIA"]}.items()}
    for k in ("num", "marca", "gen", "talla", "ref"):
        if c[k] is None:
            sys.exit(f"ERROR: falta la columna {k.upper()} en {xls[0]}")

    items = []
    for f in filas[1:]:
        if f[c["num"]] in (None, ""):
            continue
        get = lambda k: f[c[k]] if c[k] is not None else None
        ref = texto(get("ref"))
        marca = texto(get("marca"))
        if marca in MODELO_COMO_MARCA:
            if not ref.startswith(marca):
                ref = f"{marca} {ref}".strip()
            marca = MODELO_COMO_MARCA[marca]
        cat = texto(get("cat"))
        es_conjunto = cat.startswith("CONJ") or ref.startswith("CONJUNTO")
        items.append({
            "fila": int(get("num")), "g": genero(get("gen")), "m": marca, "r": ref,
            "t": talla(get("talla")), "costo": get("costo"),
            "p": int(get("venta") or 0), "conjunto": es_conjunto,
            "venta_formula": not get("venta") and not es_conjunto and bool(get("costo")),
        })
    for it in items:
        if it["venta_formula"]:
            it["p"] = int(it["costo"]) + MARGEN_ZAPATILLAS
    return xls[0], items


def foto_de(carpeta, fila):
    for ext in ("jpeg", "jpg", "png", "webp", "JPEG", "JPG", "PNG", "WEBP"):
        p = os.path.join(carpeta, f"{fila}.{ext}")
        if os.path.exists(p):
            return p
    return None


def convertir(src, dst):
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((FOTO_MAX, FOTO_MAX), Image.LANCZOS)
        im.save(dst, "WEBP", quality=FOTO_CALIDAD, method=6)


def main():
    if len(sys.argv) < 2:
        sys.exit('Uso: python importar-lote.py "<carpeta del lote>" [--maestro]')
    carpeta = os.path.abspath(sys.argv[1])
    con_maestro = "--maestro" in sys.argv
    lote = os.path.basename(carpeta.rstrip("\\/"))
    excel, items = leer_lote(carpeta)

    with open(CATALOGO, encoding="utf-8-sig") as fh:
        catalogo = json.load(fh)
    registro = []
    if os.path.exists(REGISTRO):
        with open(REGISTRO, encoding="utf-8") as fh:
            registro = list(csv.DictReader(fh))
    ya = {(r["lote"], int(r["fila"])): int(r["id"]) for r in registro}

    ids_usados = {p["id"] for p in catalogo} | {int(r["id"]) for r in registro}
    if os.path.exists(MAESTRO):
        ws = openpyxl.load_workbook(MAESTRO).worksheets[0]
        fila_enc, col = encabezados(ws)
        for r in range(fila_enc + 1, ws.max_row + 1):
            v = ws.cell(row=r, column=col["NUMERO"]).value
            if isinstance(v, (int, float)):
                ids_usados.add(int(v))
    siguiente = max(ids_usados) + 1

    # Zapatillas primero, conjuntos despues
    items.sort(key=lambda it: (it["conjunto"], it["fila"]))
    nuevos, sin_foto = [], []
    for it in items:
        key = (lote, it["fila"])
        if key in ya:
            it["id"] = ya[key]
        else:
            it["id"] = siguiente
            siguiente += 1
            registro.append({"lote": lote, "fila": it["fila"], "id": it["id"], "referencia": it["r"]})
        foto = foto_de(carpeta, it["fila"])
        it["foto"] = foto
        if not foto:
            sin_foto.append(it)
            continue
        convertir(foto, os.path.join(ROOT, "assets", f"{it['id']}.webp"))
        nuevos.append(it)

    por_id = {p["id"]: p for p in catalogo}
    for it in nuevos:
        prod = {"id": it["id"], "g": it["g"], "m": it["m"], "r": it["r"], "t": it["t"], "p": it["p"]}
        if it["conjunto"]:
            prod["c"] = "C"
        por_id[it["id"]] = prod
    catalogo = sorted(por_id.values(), key=lambda p: p["id"])
    with open(CATALOGO, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(catalogo, ensure_ascii=False, separators=(",", ":")))

    with open(REGISTRO, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["lote", "fila", "id", "referencia"])
        w.writeheader()
        w.writerows(registro)

    if con_maestro:
        agregar_al_maestro(nuevos)

    print(f"Lote: {lote}  ({os.path.basename(excel)})")
    print(f"{'Fila':>4}  {'ID web':>6}  Tipo       Producto")
    for it in items:
        tipo = "Conjunto " if it["conjunto"] else "Zapatilla"
        estado = "" if it["foto"] else "   <- SIN FOTO, no se publica"
        print(f"{it['fila']:>4}  {it['id']:>6}  {tipo}  {it['m']} {it['r']} ({it['t']}){estado}")
    print(f"\nPublicados en catalogo.json: {len(nuevos)}  |  sin foto: {len(sin_foto)}  |  total catalogo: {len(catalogo)}")
    if not con_maestro:
        print("Vista previa: el Excel maestro NO se toco. Cuando este aprobado: agregar --maestro")


def encabezados(ws):
    """Busca la fila de encabezados (la que tiene NUMERO) en las primeras 5 filas."""
    for r in range(1, 6):
        col = {texto(ws.cell(row=r, column=c).value): c for c in range(1, ws.max_column + 1)
               if ws.cell(row=r, column=c).value}
        if "NUMERO" in col:
            return r, col
    sys.exit("ERROR: no encontre la fila de encabezados (NUMERO) en el Excel maestro")


def agregar_al_maestro(nuevos):
    respaldo = MAESTRO.replace(".xlsx", f" (respaldo {datetime.date.today()}).xlsx")
    shutil.copy2(MAESTRO, respaldo)
    wb = openpyxl.load_workbook(MAESTRO)
    ws = wb.worksheets[0]
    fila_enc, col = encabezados(ws)
    if "CATEGORIA" not in col:
        col["CATEGORIA"] = ws.max_column + 1
        ws.cell(row=fila_enc, column=col["CATEGORIA"], value="CATEGORIA")
    existentes = {ws.cell(row=r, column=col["NUMERO"]).value for r in range(fila_enc + 1, ws.max_row + 1)}
    letra_costo = openpyxl.utils.get_column_letter(col["COSTO"]) if "COSTO" in col else None
    gen_txt = {"H": "H", "M": "M", "U": "M Y H"}
    for it in nuevos:
        if it["id"] in existentes:
            continue
        r = ws.max_row + 1
        if it["venta_formula"] and letra_costo:
            venta = f"={letra_costo}{r}+{MARGEN_ZAPATILLAS}"  # igual que el resto del Excel
        else:
            venta = it["p"] or None
        valores = {"NUMERO": it["id"], "GENERO": gen_txt[it["g"]], "MARCA": it["m"], "REFERENCIA": it["r"],
                   "TALLA": it["t"], "COSTO": it["costo"], "VENTA": venta, "DISPONIBLE": "S",
                   "FECHA ACTUALIZACIÓN": datetime.datetime.combine(datetime.date.today(), datetime.time()),
                   "CATEGORIA": "CONJUNTO" if it["conjunto"] else "ZAPATILLA"}
        for k, v in valores.items():
            if k in col:
                ws.cell(row=r, column=col[k], value=v)
    wb.save(MAESTRO)
    print(f"Excel maestro actualizado. Respaldo: {respaldo}")


if __name__ == "__main__":
    main()
