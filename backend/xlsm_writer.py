"""
Motor de escritura quirúrgica OOXML para archivos .xlsm.

Modifica únicamente las celdas destino de la hoja indicada e inserta imágenes
en su drawing existente, copiando byte a byte el resto del paquete ZIP original
(vbaProject.bin, <extLst>/<x14:dataValidations>, hojas ocultas, vmlDrawings,
drawings de otras hojas, printerSettings, customXml, styles, sharedStrings, etc.).
"""

from __future__ import annotations

import os
import posixpath
import re
import tempfile
import zipfile
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree as ET
from PIL import Image as PILImage

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"

REL_TYPE_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
REL_TYPE_DRAWING = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
REL_TYPE_CALC_CHAIN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain"

EMU_PER_PIXEL = 9525  # 96 DPI (914400 / 96)

_CELL_RE = re.compile(r"^([A-Za-z]+)(\d+)$")
_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def col_letters_to_index(col: str) -> int:
    """Convierte letras de columna ('A' -> 1, 'Z' -> 26, 'AA' -> 27)."""
    idx = 0
    for ch in col.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx


def index_to_col_letters(idx: int) -> str:
    """Convierte índice 1-based a letras de columna (1 -> 'A')."""
    letters = []
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def parse_cell_coord(coord: str) -> Tuple[int, int]:
    """Devuelve (col_idx_1based, row_idx_1based) para una coordenada tipo 'B12'."""
    m = _CELL_RE.match(coord.strip())
    if not m:
        raise ValueError(f"Coordenada de celda inválida: {coord!r}")
    return col_letters_to_index(m.group(1)), int(m.group(2))


def parse_numeric_value(val: Any) -> Any:
    """Convierte un string numérico puro a int/float; si no es numérico, lo deja tal cual."""
    if val is None or isinstance(val, (int, float)):
        return val
    s = str(val).strip()
    if not s:
        return ""
    normalized = s.replace(",", ".")
    try:
        if re.fullmatch(r"[+-]?\d+", normalized):
            return int(normalized)
        if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+)", normalized):
            return float(normalized)
    except ValueError:
        pass
    return s


def parse_percent_value(val: Any) -> Any:
    """
    Convierte un porcentaje tipo '25%' o '25' a decimal (0.25) para celdas con
    formato de porcentaje en Excel (numFmtId=9 -> '0%').
    """
    if val is None or isinstance(val, (int, float)):
        return val
    s = str(val).strip()
    if not s:
        return ""
    has_pct = s.endswith("%")
    num_str = s[:-1].strip() if has_pct else s
    num_str = num_str.replace(",", ".")
    try:
        num = float(num_str)
        if has_pct or num > 1.0:
            return round(num / 100.0, 6)
        return num
    except ValueError:
        return s


def _resolve_zip_target(base_part: str, target: str) -> str:
    """Resuelve una ruta relativa dentro del ZIP respecto a base_part."""
    if target.startswith("/"):
        return target.lstrip("/")
    base_dir = posixpath.dirname(base_part)
    return posixpath.normpath(posixpath.join(base_dir, target))


def _find_sheet_part(zf: zipfile.ZipFile, sheet_name: str) -> str:
    """Encuentra el path interno del XML de la hoja solicitada."""
    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
    rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))

    rel_map = {
        el.get("Id"): el.get("Target")
        for el in rels_root.findall(f"{{{NS_PKG_REL}}}Relationship")
    }

    sheets = wb_root.findall(f".//{{{NS_MAIN}}}sheets/{{{NS_MAIN}}}sheet")
    chosen_rid = None
    for sh in sheets:
        if sh.get("name") == sheet_name:
            chosen_rid = sh.get(f"{{{NS_REL}}}id")
            break
    if not chosen_rid and sheets:
        chosen_rid = sheets[0].get(f"{{{NS_REL}}}id")

    if not chosen_rid or chosen_rid not in rel_map:
        raise ValueError(f"No se pudo localizar la hoja {sheet_name!r} en xl/workbook.xml")

    return _resolve_zip_target("xl/workbook.xml", rel_map[chosen_rid])


def _build_merge_map(sheet_root: ET._Element) -> Dict[Tuple[int, int], Tuple[int, int]]:
    """Mapea cada celda dentro de un rango combinado a su esquina superior izquierda."""
    merge_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for mc in sheet_root.findall(f".//{{{NS_MAIN}}}mergeCells/{{{NS_MAIN}}}mergeCell"):
        ref = mc.get("ref")
        if not ref or ":" not in ref:
            continue
        start_str, end_str = ref.split(":", 1)
        c1, r1 = parse_cell_coord(start_str)
        c2, r2 = parse_cell_coord(end_str)
        top_left = (c1, r1)
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                merge_map[(c, r)] = top_left
    return merge_map


def _get_or_create_row(sheet_data: ET._Element, row_num: int) -> ET._Element:
    """Obtiene <row r="row_num"> o la inserta manteniendo el orden ascendente."""
    row_tag = f"{{{NS_MAIN}}}row"
    for idx, row_el in enumerate(sheet_data):
        if row_el.tag != row_tag:
            continue
        r_attr = row_el.get("r")
        if r_attr is None:
            continue
        curr = int(r_attr)
        if curr == row_num:
            return row_el
        if curr > row_num:
            new_row = ET.Element(row_tag, r=str(row_num))
            sheet_data.insert(idx, new_row)
            return new_row

    new_row = ET.Element(row_tag, r=str(row_num))
    sheet_data.append(new_row)
    return new_row


def _get_or_create_cell(row_el: ET._Element, col_idx: int, row_num: int) -> ET._Element:
    """Obtiene <c r="..."> dentro de row_el o la inserta manteniendo el orden de columnas."""
    c_tag = f"{{{NS_MAIN}}}c"
    coord = f"{index_to_col_letters(col_idx)}{row_num}"
    for idx, c_el in enumerate(row_el):
        if c_el.tag != c_tag:
            continue
        r_attr = c_el.get("r")
        if not r_attr:
            continue
        curr_col, _ = parse_cell_coord(r_attr)
        if curr_col == col_idx:
            return c_el
        if curr_col > col_idx:
            new_c = ET.Element(c_tag, r=coord)
            row_el.insert(idx, new_c)
            return new_c

    new_c = ET.Element(c_tag, r=coord)
    row_el.append(new_c)
    return new_c


def _set_cell_value(cell_el: ET._Element, value: Any) -> None:
    """Escribe un valor en <c> preservando el estilo (s="...") y limpiando hijos previos."""
    # Limpiar hijos previos (<v>, <is>, <f>)
    for child in list(cell_el):
        cell_el.remove(child)

    if value is None or value == "":
        cell_el.attrib.pop("t", None)
        return

    if isinstance(value, bool):
        cell_el.set("t", "b")
        v_el = ET.SubElement(cell_el, f"{{{NS_MAIN}}}v")
        v_el.text = "1" if value else "0"
        return

    if isinstance(value, (int, float)):
        cell_el.attrib.pop("t", None)
        v_el = ET.SubElement(cell_el, f"{{{NS_MAIN}}}v")
        v_el.text = str(value)
        return

    text = _ILLEGAL_XML_RE.sub("", str(value))
    cell_el.set("t", "inlineStr")
    is_el = ET.SubElement(cell_el, f"{{{NS_MAIN}}}is")
    t_el = ET.SubElement(is_el, f"{{{NS_MAIN}}}t")
    if text != text.strip() or "\n" in text or "\r" in text:
        t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t_el.text = text


def _patch_worksheet_xml(sheet_bytes: bytes, cell_values: Dict[str, Any]) -> bytes:
    """Parchea solo las celdas indicadas en sheetX.xml sin tocar validaciones ni extLst."""
    parser = ET.XMLParser(remove_blank_text=False)
    root = ET.fromstring(sheet_bytes, parser=parser)
    sheet_data = root.find(f"{{{NS_MAIN}}}sheetData")
    if sheet_data is None:
        raise ValueError("La hoja no contiene <sheetData>")

    merge_map = _build_merge_map(root)

    for coord, value in cell_values.items():
        col_idx, row_num = parse_cell_coord(coord)
        col_idx, row_num = merge_map.get((col_idx, row_num), (col_idx, row_num))
        row_el = _get_or_create_row(sheet_data, row_num)
        cell_el = _get_or_create_cell(row_el, col_idx, row_num)
        _set_cell_value(cell_el, value)

    return ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _find_sheet_drawing_part(zf: zipfile.ZipFile, sheet_part: str) -> Optional[str]:
    """Encuentra el xl/drawings/drawingN.xml asociado a sheet_part."""
    sheet_dir = posixpath.dirname(sheet_part)
    sheet_base = posixpath.basename(sheet_part)
    rels_part = posixpath.join(sheet_dir, "_rels", f"{sheet_base}.rels")
    if rels_part not in zf.namelist():
        return None
    rels_root = ET.fromstring(zf.read(rels_part))
    for rel in rels_root.findall(f"{{{NS_PKG_REL}}}Relationship"):
        if rel.get("Type") == REL_TYPE_DRAWING:
            return _resolve_zip_target(sheet_part, rel.get("Target", ""))
    return None


def _next_media_number(zip_names: List[str]) -> int:
    max_num = 0
    for name in zip_names:
        m = re.match(r"^xl/media/image(\d+)\.", name, re.IGNORECASE)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return max_num + 1


def _next_rel_number(rels_root: ET._Element) -> int:
    max_num = 0
    for rel in rels_root.findall(f"{{{NS_PKG_REL}}}Relationship"):
        rid = rel.get("Id", "")
        m = re.match(r"^rId(\d+)$", rid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return max_num + 1


def _max_drawing_id(drawing_root: ET._Element) -> int:
    max_id = 1
    for el in drawing_root.iter():
        if el.tag.endswith("}cNvPr") or el.tag == "cNvPr":
            id_attr = el.get("id")
            if id_attr and id_attr.isdigit():
                max_id = max(max_id, int(id_attr))
    return max_id


def _detect_image_info(img_path: str, max_size: Tuple[int, int]) -> Tuple[bytes, str, int, int]:
    """Lee bytes reales de la imagen, detecta extensión (png/jpg) y calcula tamaño en EMUs."""
    with open(img_path, "rb") as f:
        raw_bytes = f.read()

    with PILImage.open(img_path) as pil_img:
        w, h = pil_img.size
        fmt = (pil_img.format or "PNG").upper()

    ext = "jpg" if fmt in ("JPEG", "JPG") else "png"
    ratio = min(max_size[0] / max(1, w), max_size[1] / max(1, h))
    cx = int(round(w * ratio * EMU_PER_PIXEL))
    cy = int(round(h * ratio * EMU_PER_PIXEL))
    return raw_bytes, ext, cx, cy


def _build_one_cell_anchor(
    col_0based: int,
    row_0based: int,
    cx: int,
    cy: int,
    pic_id: int,
    pic_name: str,
    rel_id: str,
) -> ET._Element:
    """Construye un nodo <xdr:oneCellAnchor> OOXML válido para insertar una imagen."""
    anchor = ET.Element(f"{{{NS_XDR}}}oneCellAnchor")

    from_el = ET.SubElement(anchor, f"{{{NS_XDR}}}from")
    ET.SubElement(from_el, f"{{{NS_XDR}}}col").text = str(col_0based)
    ET.SubElement(from_el, f"{{{NS_XDR}}}colOff").text = "0"
    ET.SubElement(from_el, f"{{{NS_XDR}}}row").text = str(row_0based)
    ET.SubElement(from_el, f"{{{NS_XDR}}}rowOff").text = "0"

    ET.SubElement(anchor, f"{{{NS_XDR}}}ext", cx=str(cx), cy=str(cy))

    pic = ET.SubElement(anchor, f"{{{NS_XDR}}}pic")
    nv_pic_pr = ET.SubElement(pic, f"{{{NS_XDR}}}nvPicPr")
    ET.SubElement(nv_pic_pr, f"{{{NS_XDR}}}cNvPr", id=str(pic_id), name=pic_name)
    c_nv_pic_pr = ET.SubElement(nv_pic_pr, f"{{{NS_XDR}}}cNvPicPr")
    ET.SubElement(c_nv_pic_pr, f"{{{NS_A}}}picLocks", noChangeAspect="1")

    blip_fill = ET.SubElement(pic, f"{{{NS_XDR}}}blipFill")
    ET.SubElement(blip_fill, f"{{{NS_A}}}blip", {f"{{{NS_REL}}}embed": rel_id})
    stretch = ET.SubElement(blip_fill, f"{{{NS_A}}}stretch")
    ET.SubElement(stretch, f"{{{NS_A}}}fillRect")

    sp_pr = ET.SubElement(pic, f"{{{NS_XDR}}}spPr")
    xfrm = ET.SubElement(sp_pr, f"{{{NS_A}}}xfrm")
    ET.SubElement(xfrm, f"{{{NS_A}}}off", x="0", y="0")
    ET.SubElement(xfrm, f"{{{NS_A}}}ext", cx=str(cx), cy=str(cy))
    prst = ET.SubElement(sp_pr, f"{{{NS_A}}}prstGeom", prst="rect")
    ET.SubElement(prst, f"{{{NS_A}}}avLst")

    ET.SubElement(anchor, f"{{{NS_XDR}}}clientData")
    return anchor


def _patch_workbook_full_calc(wb_bytes: bytes) -> bytes:
    """Activa fullCalcOnLoad='1' en <calcPr> para que Excel recalcule fórmulas al abrir."""
    root = ET.fromstring(wb_bytes)
    calc_pr = root.find(f"{{{NS_MAIN}}}calcPr")
    if calc_pr is None:
        calc_pr = ET.SubElement(root, f"{{{NS_MAIN}}}calcPr")
    calc_pr.set("fullCalcOnLoad", "1")
    return ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _strip_calc_chain_rel(wb_rels_bytes: bytes) -> bytes:
    """Elimina la relación a calcChain.xml de xl/_rels/workbook.xml.rels."""
    root = ET.fromstring(wb_rels_bytes)
    for rel in list(root.findall(f"{{{NS_PKG_REL}}}Relationship")):
        if rel.get("Type") == REL_TYPE_CALC_CHAIN or "calcChain" in (rel.get("Target") or ""):
            root.remove(rel)
    return ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _patch_content_types(ct_bytes: bytes, required_image_exts: set[str]) -> bytes:
    """
    Asegura que las extensiones de imagen insertadas existan en [Content_Types].xml
    y elimina el Override de /xl/calcChain.xml si estaba presente.
    """
    root = ET.fromstring(ct_bytes)

    # Eliminar Override de calcChain
    for ov in list(root.findall(f"{{{NS_CT}}}Override")):
        if ov.get("PartName") == "/xl/calcChain.xml":
            root.remove(ov)

    existing_defaults = {
        (el.get("Extension") or "").lower()
        for el in root.findall(f"{{{NS_CT}}}Default")
    }
    ext_mime = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
    }
    for ext in sorted(required_image_exts):
        if ext not in existing_defaults and ext in ext_mime:
            new_def = ET.Element(
                f"{{{NS_CT}}}Default",
                Extension=ext,
                ContentType=ext_mime[ext],
            )
            root.insert(0, new_def)

    return ET.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def patch_xlsm(
    template_path: str,
    output_path: str,
    sheet_name: str,
    cell_values: Dict[str, Any],
    images: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """
    Genera output_path a partir de template_path parcheando solo:
      - las celdas de `sheet_name` indicadas en `cell_values`
      - las imágenes de `images` en el drawing existente de `sheet_name`
      - `fullCalcOnLoad="1"` (y remoción segura de calcChain.xml)

    Todo lo demás del .xlsm (VBA, x14:dataValidations, otras hojas, dibujos,
    printerSettings, customXml, estilos) se copia byte a byte sin alteración.
    """
    images = images or []
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    with zipfile.ZipFile(template_path, "r") as zin:
        all_names = zin.namelist()
        sheet_part = _find_sheet_part(zin, sheet_name)

        replacements: Dict[str, bytes] = {}
        new_entries: Dict[str, bytes] = {}
        skip_entries = {"xl/calcChain.xml"}
        required_image_exts: set[str] = set()

        # 1. Parchear celdas de la hoja destino
        replacements[sheet_part] = _patch_worksheet_xml(zin.read(sheet_part), cell_values)

        # 2. Insertar imágenes en el drawing existente de la hoja
        valid_images = [img for img in images if img.get("path") and os.path.exists(img["path"])]
        if valid_images:
            drawing_part = _find_sheet_drawing_part(zin, sheet_part)
            if not drawing_part or drawing_part not in all_names:
                raise ValueError(
                    f"La hoja {sheet_name!r} no tiene un drawing existente para insertar imágenes."
                )

            drawing_dir = posixpath.dirname(drawing_part)
            drawing_base = posixpath.basename(drawing_part)
            drawing_rels_part = posixpath.join(drawing_dir, "_rels", f"{drawing_base}.rels")

            drawing_root = ET.fromstring(zin.read(drawing_part))
            if drawing_rels_part in all_names:
                drawing_rels_root = ET.fromstring(zin.read(drawing_rels_part))
            else:
                drawing_rels_root = ET.Element(f"{{{NS_PKG_REL}}}Relationships")

            next_pic_id = _max_drawing_id(drawing_root) + 1
            next_rid_num = _next_rel_number(drawing_rels_root)
            next_media_num = _next_media_number(all_names)

            for img_spec in valid_images:
                img_path = img_spec["path"]
                cell_coord = img_spec["cell"]
                max_size = img_spec.get("max_size", (300, 300))

                raw_bytes, ext, cx, cy = _detect_image_info(img_path, max_size)
                required_image_exts.add(ext)

                media_filename = f"image{next_media_num}.{ext}"
                media_part = f"xl/media/{media_filename}"
                rel_id = f"rId{next_rid_num}"
                pic_name = f"Imagen {next_pic_id}"

                col_1, row_1 = parse_cell_coord(cell_coord)
                anchor = _build_one_cell_anchor(
                    col_0based=col_1 - 1,
                    row_0based=row_1 - 1,
                    cx=cx,
                    cy=cy,
                    pic_id=next_pic_id,
                    pic_name=pic_name,
                    rel_id=rel_id,
                )
                drawing_root.append(anchor)

                ET.SubElement(
                    drawing_rels_root,
                    f"{{{NS_PKG_REL}}}Relationship",
                    Id=rel_id,
                    Type=REL_TYPE_IMAGE,
                    Target=f"../media/{media_filename}",
                )
                new_entries[media_part] = raw_bytes

                next_pic_id += 1
                next_rid_num += 1
                next_media_num += 1

            replacements[drawing_part] = ET.tostring(
                drawing_root, xml_declaration=True, encoding="UTF-8", standalone=True
            )
            replacements[drawing_rels_part] = ET.tostring(
                drawing_rels_root, xml_declaration=True, encoding="UTF-8", standalone=True
            )

        # 3. Forzar recálculo limpio al abrir en Excel
        replacements["xl/workbook.xml"] = _patch_workbook_full_calc(zin.read("xl/workbook.xml"))
        if "xl/_rels/workbook.xml.rels" in all_names:
            replacements["xl/_rels/workbook.xml.rels"] = _strip_calc_chain_rel(
                zin.read("xl/_rels/workbook.xml.rels")
            )
        replacements["[Content_Types].xml"] = _patch_content_types(
            zin.read("[Content_Types].xml"), required_image_exts
        )

        # 4. Escribir ZIP resultante de forma atómica
        out_dir = os.path.dirname(os.path.abspath(output_path))
        fd, tmp_out = tempfile.mkstemp(suffix=".xlsm", dir=out_dir)
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                written = set()
                for item in zin.infolist():
                    name = item.filename
                    if name in skip_entries:
                        continue
                    if name in replacements:
                        zout.writestr(name, replacements[name])
                    else:
                        zout.writestr(item, zin.read(name))
                    written.add(name)

                # Si drawing_rels_part no existía en la plantilla original
                for name, data in replacements.items():
                    if name not in written:
                        zout.writestr(name, data)
                        written.add(name)

                for name, data in new_entries.items():
                    zout.writestr(name, data)

            os.replace(tmp_out, output_path)
        except Exception:
            if os.path.exists(tmp_out):
                os.remove(tmp_out)
            raise
