"""
Registro declarativo de plantillas especiales (Piedras, Perla y Bordado)
y carga consolidada de sus catálogos de opciones desde Excel.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List
import openpyxl

SPECIAL_TYPES = ("PIEDRAS", "PERLA", "BORDADO")

GARBAGE_VALUES = {"COTTON,BLANCO", "COTTON, BLANCO"}

SPECIAL_FICHA_SPECS: Dict[str, Dict[str, Any]] = {
    "PIEDRAS": {
        "template_filename": "FORMATO FICHA PIEDRAS 2026.xlsm",
        "sheet_name": "FICHA",
        "data_sheet": "DATOS 2026",
        "insumos_sheet": "Hoja2",
        "file_suffix": "PIEDRAS",
        "default_proceso": "PIEDRERIA",
        "cell_map": {
            "referencia": "B3",
            "campana": "E3",
            "anio": "G3",
            "linea": "I3",
            "proceso": "I4",
            "marca": "B5",
            "dis_grafico": "D5",
            "dis_moda": "H5",
            "codigo_tela": "J5",
            "pieza": "B7",
            "fecha_ficha": "F7",
            "ruta_proceso_externo": "J7",
            "ancho_cm": "B20",
            "alto_cm": "B21",
            "nombre_insumo": "C22",
            "ubicacion": "D24",
            "observaciones": "F25",
            "costo": "J25",
        },
        "numeric_fields": {"anio", "codigo_tela", "ancho_cm", "alto_cm", "costo"},
        "optional_skip_if_empty": {"costo", "observaciones", "ubicacion", "nombre_insumo"},
        "table_start_row": 24,
        "table_max_rows": 4,
        "table_cols": {"material": "A", "color": "B", "und": "C"},
        "table_numeric_cols": {"und"},
        "images": {
            "img_foto_lupa": {"cell": "A11", "max_size": (340, 290)},
            "img_medidas_ubicacion": {"cell": "F10", "max_size": (480, 360)},
        },
        "vlookup_tela_from_codigo": True,
    },
    "PERLA": {
        "template_filename": "FORMATO FICHA PERLA 2026.xlsm",
        "sheet_name": "FICHA",
        "data_sheet": "DATOS 2026",
        "insumos_sheet": "Hoja2",
        "file_suffix": "PERLA",
        "default_proceso": "PERLA",
        "cell_map": {
            "referencia": "B3",
            "campana": "E3",
            "anio": "G3",
            "linea": "I3",
            "proceso": "I4",
            "marca": "B5",
            "dis_grafico": "D5",
            "dis_moda": "H5",
            "codigo_tela": "J5",
            "pieza": "B7",
            "fecha_ficha": "F7",
            "ruta_proceso_externo": "J7",
            "ancho_cm": "B20",
            "alto_cm": "B21",
            "nombre_insumo": "C22",
            "ubicacion": "D24",
            "observaciones": "F25",
            "costo": "J25",
        },
        "numeric_fields": {"anio", "codigo_tela", "ancho_cm", "alto_cm", "costo"},
        "optional_skip_if_empty": {"costo", "observaciones", "ubicacion", "nombre_insumo"},
        "table_start_row": 24,
        "table_max_rows": 4,
        "table_cols": {"material": "A", "color": "B", "und": "C"},
        "table_numeric_cols": {"und"},
        "images": {
            "img_foto_lupa": {"cell": "A11", "max_size": (340, 290)},
            "img_medidas_ubicacion": {"cell": "F10", "max_size": (480, 360)},
        },
        "vlookup_tela_from_codigo": True,
    },
    "BORDADO": {
        "template_filename": "FORMATO FICHA BORDADO 2025.xlsm",
        "sheet_name": "FICHA",
        "data_sheet": " DATOS L26",
        "insumos_sheet": None,
        "file_suffix": "BORDADO",
        "default_proceso": "BORDADO",
        "cell_map": {
            "referencia": "B3",
            "campana": "E3",
            "anio": "G3",
            "linea": "I3",
            "proceso": "I4",
            "marca": "B5",
            "dis_grafico": "D5",
            "dis_moda": "H5",
            "codigo_tela": "J5",
            "tela_base": "B6",
            "pieza": "B7",
            "fecha_ficha": "F7",
            "ruta_proceso_externo": "J7",
            "ancho_cm": "B20",
            "alto_cm": "B21",
            "puntadas": "B22",
            "ubicacion": "D24",
            # J24 (COSTO) se omite intencionalmente para preservar la fórmula de Excel:
            # =IF(A24="LUREX",(B22*0.55),(B22*0.45))
        },
        "numeric_fields": {"anio", "codigo_tela", "ancho_cm", "alto_cm", "puntadas"},
        "optional_skip_if_empty": {"ubicacion", "codigo_tela"},
        "table_start_row": 24,
        "table_max_rows": 4,
        "table_cols": {"hilo": "A", "color": "B", "pantone": "C"},
        "table_numeric_cols": set(),
        "images": {
            "img_foto_lupa": {"cell": "A11", "max_size": (340, 270)},
            "img_medidas_ubicacion": {"cell": "F10", "max_size": (480, 340)},
        },
        "vlookup_tela_from_codigo": False,
    },
}


def get_special_template_path(templates_dir: str, tipo: str) -> str:
    spec = SPECIAL_FICHA_SPECS[tipo]
    return os.path.join(templates_dir, spec["template_filename"])


def _clean_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _header_index(headers: List[str], candidates: List[str]) -> int:
    norm_headers = [h.strip().upper() for h in headers]
    for cand in candidates:
        c_up = cand.strip().upper()
        if c_up in norm_headers:
            return norm_headers.index(c_up)
    return -1


def load_special_options(templates_dir: str) -> Dict[str, Any]:
    """
    Lee los catálogos específicos de Piedras, Perla y Bordado:
      - pieza_especial (19 piezas)
      - ruta_proceso_externo
      - procesos_por_tipo
      - hilos_bordado
      - telas_por_tipo (lista de {codigo, nombre, clasificacion} por plantilla)
      - insumos_catalogo (Hoja2 de Piedras y Perla)
      - campanas_extra, dis_mod_extra, anios_extra
    """
    pieza_especial = set()
    ruta_proceso_externo = set()
    hilos_bordado = set()
    procesos_por_tipo: Dict[str, List[str]] = {}
    telas_por_tipo: Dict[str, List[Dict[str, str]]] = {}
    insumos_seen: Dict[str, Dict[str, str]] = {}
    campanas_extra = set()
    dis_mod_extra = set()

    for tipo in SPECIAL_TYPES:
        spec = SPECIAL_FICHA_SPECS[tipo]
        tpath = get_special_template_path(templates_dir, tipo)
        procesos_set = set()
        telas_list: List[Dict[str, str]] = []
        seen_telas = set()

        if not os.path.exists(tpath):
            procesos_por_tipo[tipo] = [spec["default_proceso"]]
            telas_por_tipo[tipo] = []
            continue

        try:
            wb = openpyxl.load_workbook(tpath, read_only=True, data_only=True)

            # 1. Leer hoja de datos principal
            ds_name = spec["data_sheet"]
            if ds_name in wb.sheetnames:
                ws = wb[ds_name]
                rows_iter = ws.iter_rows(values_only=True)
                raw_headers = next(rows_iter, None)
                if raw_headers:
                    headers = [_clean_str(h) for h in raw_headers]
                    idx_cod = _header_index(headers, ["CODIGO"])
                    idx_desc = _header_index(headers, ["DESCRIPCIÓN", "DESCRIPCION", "TELA"])
                    idx_clas = _header_index(headers, ["CLASIFICACION", "CLASIFICACIÓN"])
                    idx_camp = _header_index(headers, ["CAMPAÑA", "CAMPANA"])
                    idx_ruta = _header_index(headers, ["RUTA PROCESO EXTERNO"])
                    idx_proc = _header_index(headers, ["PROCESO"])
                    idx_pieza = _header_index(headers, ["PIEZA"])
                    idx_mat = _header_index(headers, ["MATERIAL"])
                    idx_dmod = _header_index(headers, ["DIS.MOD", "DIS. MOD"])

                    for row in rows_iter:
                        if not row or not any(row):
                            continue

                        # Telas (código + nombre + clasificación)
                        cod = _clean_str(row[idx_cod]) if idx_cod != -1 and idx_cod < len(row) else ""
                        desc = _clean_str(row[idx_desc]) if idx_desc != -1 and idx_desc < len(row) else ""
                        clas = _clean_str(row[idx_clas]) if idx_clas != -1 and idx_clas < len(row) else ""
                        if desc:
                            dedup_key = (cod, desc)
                            if dedup_key not in seen_telas:
                                seen_telas.add(dedup_key)
                                telas_list.append({
                                    "codigo": cod,
                                    "nombre": desc,
                                    "clasificacion": clas,
                                })

                        if idx_camp != -1 and idx_camp < len(row):
                            v = _clean_str(row[idx_camp])
                            if v and v.upper() not in GARBAGE_VALUES:
                                campanas_extra.add(v)

                        if idx_ruta != -1 and idx_ruta < len(row):
                            v = _clean_str(row[idx_ruta])
                            if v:
                                ruta_proceso_externo.add(v)

                        if idx_proc != -1 and idx_proc < len(row):
                            v = _clean_str(row[idx_proc])
                            if v:
                                procesos_set.add(v)

                        if idx_pieza != -1 and idx_pieza < len(row):
                            v = _clean_str(row[idx_pieza])
                            if v:
                                pieza_especial.add(v)

                        if idx_dmod != -1 and idx_dmod < len(row):
                            v = _clean_str(row[idx_dmod])
                            if v:
                                dis_mod_extra.add(v)

                        if tipo == "BORDADO" and idx_mat != -1 and idx_mat < len(row):
                            v = _clean_str(row[idx_mat])
                            if v:
                                hilos_bordado.add(v)

            # 2. Leer catálogo de insumos (Hoja2 en Piedras y Perla)
            ins_sheet = spec.get("insumos_sheet")
            if ins_sheet and ins_sheet in wb.sheetnames:
                ws_ins = wb[ins_sheet]
                for row in ws_ins.iter_rows(min_row=2, values_only=True):
                    if not row or not any(row):
                        continue
                    cod = _clean_str(row[0]) if len(row) > 0 else ""
                    mat = _clean_str(row[1]) if len(row) > 1 else ""
                    col = _clean_str(row[2]) if len(row) > 2 else ""
                    if cod or mat:
                        key = cod or f"{mat}|{col}"
                        if key not in insumos_seen:
                            insumos_seen[key] = {
                                "codigo": cod,
                                "material": mat,
                                "color": col,
                            }

            wb.close()
        except Exception as e:
            print(f"Warning loading special options for {tipo}: {e}")

        procesos_por_tipo[tipo] = sorted(procesos_set) if procesos_set else [spec["default_proceso"]]
        telas_por_tipo[tipo] = telas_list

    return {
        "pieza_especial": sorted(pieza_especial),
        "ruta_proceso_externo": sorted(ruta_proceso_externo) or ["ANTES DE CONFECCIÓN", "DESPUES DE CONFECCIÓN"],
        "procesos_por_tipo": procesos_por_tipo,
        "hilos_bordado": sorted(hilos_bordado) or ["LUREX", "POLIESTER"],
        "telas_por_tipo": telas_por_tipo,
        "insumos_catalogo": list(insumos_seen.values()),
        "campanas_extra": campanas_extra,
        "dis_mod_extra": dis_mod_extra,
    }
