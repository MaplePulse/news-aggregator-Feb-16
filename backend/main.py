import gc
import html as html_lib
import os
import re
import json
import time
import sqlite3
import urllib.request
import urllib.error
import threading
import hashlib
import hmac
import math
import copy
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

import feedparser
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ✅ Load backend/.env automatically
try:
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()
except Exception:
    pass

from lang_mapping import get_lang_for_subdivision

# ----------------------------
# App
# ----------------------------
app = FastAPI(title="News Aggregator API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # MVP / Codespaces
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ----------------------------
# Regions / source config
# Canonical model:
#   region -> subdivision
#
# Transitional compatibility:
#   "country" remains accepted for Mercosur and existing frontend calls.
# ----------------------------
REGIONS: Dict[str, Dict[str, Any]] = {
    "europe": {
        "key": "europe",
        "name": "Europe",
        "status": "live",
        "subdivision_label": "Country",
        "default_subdivision": "es",
        "default_country": "es",
        "aliases": ["europe", "eu", "europa"],
        "subdivisions": {
            "es": {"code": "ES", "name": "Spain", "flag_url": "https://flagcdn.com/w40/es.png"},
            "fr": {"code": "FR", "name": "France", "flag_url": "https://flagcdn.com/w40/fr.png"},
            "it": {"code": "IT", "name": "Italy", "flag_url": "https://flagcdn.com/w40/it.png"},
            "gr": {"code": "GR", "name": "Greece", "flag_url": "https://flagcdn.com/w40/gr.png"},
            "pt": {"code": "PT", "name": "Portugal", "flag_url": "https://flagcdn.com/w40/pt.png"},
            "cy": {"code": "CY", "name": "Cyprus", "flag_url": "https://flagcdn.com/w40/cy.png"},
            "hr": {"code": "HR", "name": "Croatia", "flag_url": "https://flagcdn.com/w40/hr.png"},
            "tr": {"code": "TR", "name": "Turkey", "flag_url": "https://flagcdn.com/w40/tr.png"},
            "mt": {"code": "MT", "name": "Malta", "flag_url": "https://flagcdn.com/w40/mt.png"},
        },
    },
    "south-america": {
        "key": "south-america",
        "name": "South America",
        "status": "live",
        "subdivision_label": "Country",
        "default_subdivision": "uy",
        "default_country": "uy",
        "aliases": ["south-america", "south_america", "southamerica", "mercosur"],
        "subdivisions": {
            "uy": {"code": "UY", "name": "Uruguay", "flag_url": "https://flagcdn.com/w40/uy.png"},
            "ar": {"code": "AR", "name": "Argentina", "flag_url": "https://flagcdn.com/w40/ar.png"},
            "br": {"code": "BR", "name": "Brazil", "flag_url": "https://flagcdn.com/w40/br.png"},
            "py": {"code": "PY", "name": "Paraguay", "flag_url": "https://flagcdn.com/w40/py.png"},
            "bo": {"code": "BO", "name": "Bolivia", "flag_url": "https://flagcdn.com/w40/bo.png"},
            "cl": {"code": "CL", "name": "Chile", "flag_url": "https://flagcdn.com/w40/cl.png"},
            "co": {"code": "CO", "name": "Colombia", "flag_url": "https://flagcdn.com/w40/co.png"},
            "pe": {"code": "PE", "name": "Peru", "flag_url": "https://flagcdn.com/w40/pe.png"},
            "ec": {"code": "EC", "name": "Ecuador", "flag_url": "https://flagcdn.com/w40/ec.png"},
            "ve": {"code": "VE", "name": "Venezuela", "flag_url": "https://flagcdn.com/w40/ve.png"},
        },
    },
    "mexico": {
        "key": "mexico",
        "name": "Mexico",
        "status": "live",
        "subdivision_label": "State",
        "default_subdivision": "all",
        "default_country": "all",  # transitional compatibility only
        "aliases": ["mexico", "mx"],
        "subdivisions": {
            "all": {"code": "ALL", "name": "All Mexico", "flag_url": "https://flagcdn.com/w40/mx.png"},
            "cdmx": {"code": "CDMX", "name": "CDMX", "flag_url": ""},
            "jalisco": {"code": "JAL", "name": "Jalisco", "flag_url": ""},
            "nuevo-leon": {"code": "NL", "name": "Nuevo León", "flag_url": ""},
            "edomex": {"code": "MEX", "name": "Estado de México", "flag_url": ""},
            "yucatan": {"code": "YUC", "name": "Yucatán", "flag_url": ""},
            "guanajuato": {"code": "GTO", "name": "Guanajuato", "flag_url": ""},
            "oaxaca": {"code": "OAX", "name": "Oaxaca", "flag_url": ""},
        },
    },
    "central-america": {
        "key": "central-america",
        "name": "Central America",
        "status": "live",
        "subdivision_label": "Country",
        "default_subdivision": "all",
        "default_country": "all",  # transitional compatibility only
        "aliases": ["central-america", "central", "central_america", "centralamerica"],
        "subdivisions": {
            "all": {"code": "ALL", "name": "All Central America", "flag_url": ""},
            "gt": {"code": "GT", "name": "Guatemala", "flag_url": "https://flagcdn.com/w40/gt.png"},
            "cr": {"code": "CR", "name": "Costa Rica", "flag_url": "https://flagcdn.com/w40/cr.png"},
            "pa": {"code": "PA", "name": "Panama", "flag_url": "https://flagcdn.com/w40/pa.png"},
            "sv": {"code": "SV", "name": "El Salvador", "flag_url": "https://flagcdn.com/w40/sv.png"},
            "hn": {"code": "HN", "name": "Honduras", "flag_url": "https://flagcdn.com/w40/hn.png"},
            "ni": {"code": "NI", "name": "Nicaragua", "flag_url": "https://flagcdn.com/w40/ni.png"},
            "bz": {"code": "BZ", "name": "Belize", "flag_url": "https://flagcdn.com/w40/bz.png"},
        },
    },
}

# South America: UY, AR, BR, PY, BO, CL, CO, PE, EC, VE
# Keep SOURCES as the master feed list. Additional regions can be appended here later.
SOURCES: List[Dict[str, Any]] = [
    # --- Uruguay (UY) ---
    {
        "id": "montevideo_portal",
        "name": "Montevideo Portal",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",  # backward compatibility
        "subdivision_code": "UY",
        "country_code": "UY",  # backward compatibility
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",  # backward compatibility
        "source_logo": "https://www.montevideo.com.uy/favicon.ico",
        "feed_url": "https://www.montevideo.com.uy/anxml.aspx?59",
    },
    {
        "id": "el_observador_uy",
        "name": "El Observador (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://www.elobservador.com.uy/favicon.ico",
        "feed_url": "https://www.elobservador.com.uy/rss/pages/home.xml",
    },
    {
        "id": "telemundo_uy",
        "name": "Teledoce (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://www.teledoce.com/favicon.ico",
        "feed_url": "https://www.teledoce.com/feed/",
    },
    {
        "id": "lamanana_uy",
        "name": "La Mañana (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://www.xn--lamaana-7za.uy/favicon.ico",
        "feed_url": "https://www.xn--lamaana-7za.uy/feed/",
    },
    {
        "id": "brecha_uy",
        "name": "Brecha (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://brecha.com.uy/favicon.ico",
        "feed_url": "https://brecha.com.uy/feed/",
    },
    {
        "id": "ladiaria_uy",
        "name": "La Diaria (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://ladiaria.com.uy/favicon.ico",
        "feed_url": "https://ladiaria.com.uy/feeds/articulos/",
    },
    {
        "id": "elpais_uy",
        "name": "El País (UY)",
        "region_key": "south-america",
        "subdivision_key": "uy",
        "country_key": "uy",
        "subdivision_code": "UY",
        "country_code": "UY",
        "subdivision_flag_url": "https://flagcdn.com/w40/uy.png",
        "country_flag_url": "https://flagcdn.com/w40/uy.png",
        "source_logo": "https://www.elpais.com.uy/favicon.ico",
        "feed_url": "https://www.elpais.com.uy/rss/latest",
        "max_entries": 15,  # Memory limit: El Pais has 100+ articles, causes OOM
        "request_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "es-UY,es;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        },
    },
    # --- Argentina (AR) ---
    {
        "id": "lanacion_ar",
        "name": "La Nación (AR)",
        "region_key": "south-america",
        "subdivision_key": "ar",
        "country_key": "ar",
        "subdivision_code": "AR",
        "country_code": "AR",
        "subdivision_flag_url": "https://flagcdn.com/w40/ar.png",
        "country_flag_url": "https://flagcdn.com/w40/ar.png",
        "source_logo": "https://www.lanacion.com.ar/favicon.ico",
        "feed_url": "https://www.lanacion.com.ar/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "clarin_ar_lo_ultimo",
        "name": "Clarín (AR) - Lo Último",
        "region_key": "south-america",
        "subdivision_key": "ar",
        "country_key": "ar",
        "subdivision_code": "AR",
        "country_code": "AR",
        "subdivision_flag_url": "https://flagcdn.com/w40/ar.png",
        "country_flag_url": "https://flagcdn.com/w40/ar.png",
        "source_logo": "https://www.clarin.com/favicon.ico",
        "feed_url": "https://www.clarin.com/rss/lo-ultimo/",
    },
    # --- Brazil (BR) ---
    {
        "id": "g1_br",
        "name": "G1 (BR)",
        "region_key": "south-america",
        "subdivision_key": "br",
        "country_key": "br",
        "subdivision_code": "BR",
        "country_code": "BR",
        "subdivision_flag_url": "https://flagcdn.com/w40/br.png",
        "country_flag_url": "https://flagcdn.com/w40/br.png",
        "source_logo": "https://g1.globo.com/favicon.ico",
        "feed_url": "https://g1.globo.com/rss/g1/",
    },
    {
        "id": "uol_br",
        "name": "UOL (BR)",
        "region_key": "south-america",
        "subdivision_key": "br",
        "country_key": "br",
        "subdivision_code": "BR",
        "country_code": "BR",
        "subdivision_flag_url": "https://flagcdn.com/w40/br.png",
        "country_flag_url": "https://flagcdn.com/w40/br.png",
        "source_logo": "https://www.uol.com.br/favicon.ico",
        "feed_url": "https://rss.uol.com.br/feed/noticias.xml",
    },
    # --- Paraguay (PY) ---
    {
        "id": "abccolor_py",
        "name": "ABC Color (PY)",
        "region_key": "south-america",
        "subdivision_key": "py",
        "country_key": "py",
        "subdivision_code": "PY",
        "country_code": "PY",
        "subdivision_flag_url": "https://flagcdn.com/w40/py.png",
        "country_flag_url": "https://flagcdn.com/w40/py.png",
        "source_logo": "https://www.abc.com.py/favicon.ico",
        "feed_url": "https://www.abc.com.py/arc/outboundfeeds/rss/nacionales/",
    },
    # --- Bolivia (BO) ---
    {
        "id": "radiofides_bo",
        "name": "Radio Fides (BO)",
        "region_key": "south-america",
        "subdivision_key": "bo",
        "country_key": "bo",
        "subdivision_code": "BO",
        "country_code": "BO",
        "subdivision_flag_url": "https://flagcdn.com/w40/bo.png",
        "country_flag_url": "https://flagcdn.com/w40/bo.png",
        "source_logo": "https://radiofides.com/es/favicon.ico",
        "feed_url": "https://radiofides.com/es/feed/",
    },
    {
        "id": "radiofides_bo_nacional",
        "name": "Radio Fides - Nacional (BO)",
        "region_key": "south-america",
        "subdivision_key": "bo",
        "country_key": "bo",
        "subdivision_code": "BO",
        "country_code": "BO",
        "subdivision_flag_url": "https://flagcdn.com/w40/bo.png",
        "country_flag_url": "https://flagcdn.com/w40/bo.png",
        "source_logo": "https://radiofides.com/es/favicon.ico",
        "feed_url": "https://radiofides.com/es/category/nacional/feed/",
    },
    {
        "id": "lapatria_bo",
        "name": "La Patria (BO)",
        "region_key": "south-america",
        "subdivision_key": "bo",
        "country_key": "bo",
        "subdivision_code": "BO",
        "country_code": "BO",
        "subdivision_flag_url": "https://flagcdn.com/w40/bo.png",
        "country_flag_url": "https://flagcdn.com/w40/bo.png",
        "source_logo": "https://lapatria.bo/favicon.ico",
        "feed_url": "https://lapatria.bo/feed/",
    },
    # --- Chile (CL) ---
    {
        "id": "la_tercera_cl",
        "name": "La Tercera (CL)",
        "region_key": "south-america",
        "subdivision_key": "cl",
        "country_key": "cl",
        "subdivision_code": "CL",
        "country_code": "CL",
        "subdivision_flag_url": "https://flagcdn.com/w40/cl.png",
        "country_flag_url": "https://flagcdn.com/w40/cl.png",
        "source_logo": "https://www.latercera.com/favicon.ico",
        "feed_url": "https://www.latercera.com/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "la_tercera_cl_nacional",
        "name": "La Tercera - Nacional (CL)",
        "region_key": "south-america",
        "subdivision_key": "cl",
        "country_key": "cl",
        "subdivision_code": "CL",
        "country_code": "CL",
        "subdivision_flag_url": "https://flagcdn.com/w40/cl.png",
        "country_flag_url": "https://flagcdn.com/w40/cl.png",
        "source_logo": "https://www.latercera.com/favicon.ico",
        "feed_url": "https://www.latercera.com/arc/outboundfeeds/rss/category/nacional/?outputType=xml",
    },
    {
        "id": "el_desconcierto_cl",
        "name": "El Desconcierto (CL)",
        "region_key": "south-america",
        "subdivision_key": "cl",
        "country_key": "cl",
        "subdivision_code": "CL",
        "country_code": "CL",
        "subdivision_flag_url": "https://flagcdn.com/w40/cl.png",
        "country_flag_url": "https://flagcdn.com/w40/cl.png",
        "source_logo": "https://eldesconcierto.cl/favicon.ico",
        "feed_url": "https://eldesconcierto.cl/feeds/rss.xml",
    },
    {
        "id": "ciper_cl",
        "name": "CIPER Chile",
        "region_key": "south-america",
        "subdivision_key": "cl",
        "country_key": "cl",
        "subdivision_code": "CL",
        "country_code": "CL",
        "subdivision_flag_url": "https://flagcdn.com/w40/cl.png",
        "country_flag_url": "https://flagcdn.com/w40/cl.png",
        "source_logo": "https://www.ciperchile.cl/favicon.ico",
        "feed_url": "https://www.ciperchile.cl/feed/",
    },
    # --- Colombia (CO) ---
    {
        "id": "el_espectador_co",
        "name": "El Espectador (CO)",
        "region_key": "south-america",
        "subdivision_key": "co",
        "country_key": "co",
        "subdivision_code": "CO",
        "country_code": "CO",
        "subdivision_flag_url": "https://flagcdn.com/w40/co.png",
        "country_flag_url": "https://flagcdn.com/w40/co.png",
        "source_logo": "https://www.elespectador.com/favicon.ico",
        "feed_url": "https://www.elespectador.com/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "semana_co",
        "name": "Semana (CO)",
        "region_key": "south-america",
        "subdivision_key": "co",
        "country_key": "co",
        "subdivision_code": "CO",
        "country_code": "CO",
        "subdivision_flag_url": "https://flagcdn.com/w40/co.png",
        "country_flag_url": "https://flagcdn.com/w40/co.png",
        "source_logo": "https://www.semana.com/favicon.ico",
        "feed_url": "https://www.semana.com/arc/outboundfeeds/rss/?outputType=xml",
    },
    # --- Peru (PE) ---
    {
        "id": "rpp_pe",
        "name": "RPP Noticias (PE)",
        "region_key": "south-america",
        "subdivision_key": "pe",
        "country_key": "pe",
        "subdivision_code": "PE",
        "country_code": "PE",
        "subdivision_flag_url": "https://flagcdn.com/w40/pe.png",
        "country_flag_url": "https://flagcdn.com/w40/pe.png",
        "source_logo": "https://rpp.pe/favicon.ico",
        "feed_url": "https://rpp.pe/feed",
    },
    {
        "id": "el_comercio_pe",
        "name": "El Comercio (PE)",
        "region_key": "south-america",
        "subdivision_key": "pe",
        "country_key": "pe",
        "subdivision_code": "PE",
        "country_code": "PE",
        "subdivision_flag_url": "https://flagcdn.com/w40/pe.png",
        "country_flag_url": "https://flagcdn.com/w40/pe.png",
        "source_logo": "https://elcomercio.pe/favicon.ico",
        "feed_url": "https://elcomercio.pe/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "gestion_pe",
        "name": "Gestión (PE)",
        "region_key": "south-america",
        "subdivision_key": "pe",
        "country_key": "pe",
        "subdivision_code": "PE",
        "country_code": "PE",
        "subdivision_flag_url": "https://flagcdn.com/w40/pe.png",
        "country_flag_url": "https://flagcdn.com/w40/pe.png",
        "source_logo": "https://gestion.pe/favicon.ico",
        "feed_url": "https://gestion.pe/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "andina_pe",
        "name": "Andina (PE)",
        "region_key": "south-america",
        "subdivision_key": "pe",
        "country_key": "pe",
        "subdivision_code": "PE",
        "country_code": "PE",
        "subdivision_flag_url": "https://flagcdn.com/w40/pe.png",
        "country_flag_url": "https://flagcdn.com/w40/pe.png",
        "source_logo": "https://andina.pe/favicon.ico",
        "feed_url": "https://andina.pe/agencia/rss.aspx",
    },
    # --- Ecuador (EC) ---
    {
        "id": "el_universo_ec",
        "name": "El Universo (EC)",
        "region_key": "south-america",
        "subdivision_key": "ec",
        "country_key": "ec",
        "subdivision_code": "EC",
        "country_code": "EC",
        "subdivision_flag_url": "https://flagcdn.com/w40/ec.png",
        "country_flag_url": "https://flagcdn.com/w40/ec.png",
        "source_logo": "https://www.eluniverso.com/favicon.ico",
        "feed_url": "https://www.eluniverso.com/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "el_comercio_ec",
        "name": "El Comercio (EC)",
        "region_key": "south-america",
        "subdivision_key": "ec",
        "country_key": "ec",
        "subdivision_code": "EC",
        "country_code": "EC",
        "subdivision_flag_url": "https://flagcdn.com/w40/ec.png",
        "country_flag_url": "https://flagcdn.com/w40/ec.png",
        "source_logo": "https://www.elcomercio.com/favicon.ico",
        "feed_url": "https://www.elcomercio.com/feed/",
    },
    # --- Venezuela (VE) ---
    {
        "id": "el_nacional_ve",
        "name": "El Nacional (VE)",
        "region_key": "south-america",
        "subdivision_key": "ve",
        "country_key": "ve",
        "subdivision_code": "VE",
        "country_code": "VE",
        "subdivision_flag_url": "https://flagcdn.com/w40/ve.png",
        "country_flag_url": "https://flagcdn.com/w40/ve.png",
        "source_logo": "https://www.elnacional.com/favicon.ico",
        "feed_url": "https://www.elnacional.com/feed/",
    },
    {
        "id": "runrunes_ve",
        "name": "Runrun.es (VE)",
        "region_key": "south-america",
        "subdivision_key": "ve",
        "country_key": "ve",
        "subdivision_code": "VE",
        "country_code": "VE",
        "subdivision_flag_url": "https://flagcdn.com/w40/ve.png",
        "country_flag_url": "https://flagcdn.com/w40/ve.png",
        "source_logo": "https://runrun.es/favicon.ico",
        "feed_url": "https://runrun.es/feed/",
    },
    {
        "id": "ultimas_noticias_ve",
        "name": "Últimas Noticias (VE)",
        "region_key": "south-america",
        "subdivision_key": "ve",
        "country_key": "ve",
        "subdivision_code": "VE",
        "country_code": "VE",
        "subdivision_flag_url": "https://flagcdn.com/w40/ve.png",
        "country_flag_url": "https://flagcdn.com/w40/ve.png",
        "source_logo": "https://ultimasnoticias.com.ve/favicon.ico",
        "feed_url": "https://ultimasnoticias.com.ve/feed/",
    },

    # --- Mexico (MX) - cleaned live launch feeds only ---
    {
        "id": "la_jornada_mx_estados",
        "name": "La Jornada - Estados (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.jornada.com.mx/favicon.ico",
        "feed_url": "https://www.jornada.com.mx/rss/estados.xml?v=1",
    },
    {
        "id": "la_jornada_mx_cdmx_capital",
        "name": "La Jornada - Capital (CDMX)",
        "region_key": "mexico",
        "subdivision_key": "cdmx",
        "country_key": "cdmx",
        "subdivision_code": "CDMX",
        "country_code": "CDMX",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.jornada.com.mx/favicon.ico",
        "feed_url": "https://www.jornada.com.mx/rss/capital.xml?v=1",
    },
    # La Jornada's Capital feed is stamped once a day, so when an edition is late everything
    # in it is over 24h old and CDMX was left with no headlines at all (15 Dec 2026). These two
    # city sections post all day, with a proper time on each story.
    {
        "id": "el_universal_mx_cdmx_metropoli",
        "name": "El Universal - Metrópoli (CDMX)",
        "region_key": "mexico",
        "subdivision_key": "cdmx",
        "country_key": "cdmx",
        "subdivision_code": "CDMX",
        "country_code": "CDMX",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.eluniversal.com.mx/favicon.ico",
        "feed_url": "https://www.eluniversal.com.mx/arc/outboundfeeds/rss/category/metropoli/?outputType=xml",
    },
    {
        "id": "reforma_mx_cdmx_ciudad",
        "name": "Reforma - Ciudad (CDMX)",
        "region_key": "mexico",
        "subdivision_key": "cdmx",
        "country_key": "cdmx",
        "subdivision_code": "CDMX",
        "country_code": "CDMX",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.reforma.com/favicon.ico",
        "feed_url": "https://www.reforma.com/rss/ciudad.xml",
    },
    {
        "id": "la_jornada_mx_politica",
        "name": "La Jornada - Política (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.jornada.com.mx/favicon.ico",
        "feed_url": "https://www.jornada.com.mx/rss/politica.xml?v=1",
    },
    {
        "id": "la_jornada_mx_economia",
        "name": "La Jornada - Economía (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.jornada.com.mx/favicon.ico",
        "feed_url": "https://www.jornada.com.mx/rss/economia.xml?v=1",
    },
    # --- National feeds (ALL Mexico) ---
    {
        "id": "el_financiero_mx",
        "name": "El Financiero (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.elfinanciero.com.mx/favicon.ico",
        "feed_url": "https://www.elfinanciero.com.mx/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "el_universal_mx",
        "name": "El Universal (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.eluniversal.com.mx/favicon.ico",
        "feed_url": "https://www.eluniversal.com.mx/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "excelsior_mx",
        "name": "Excélsior (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.excelsior.com.mx/favicon.ico",
        "feed_url": "https://www.excelsior.com.mx/rss/nacional",
    },
    {
        "id": "el_sol_de_mexico_mx",
        "name": "El Sol de México",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.elsoldemexico.com.mx/favicon.ico",
        "feed_url": "https://www.elsoldemexico.com.mx/rss.xml",
    },
    {
        "id": "expansion_mx",
        "name": "Expansión (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://expansion.mx/favicon.ico",
        "feed_url": "https://expansion.mx/rss",
    },
    {
        "id": "reforma_mx",
        "name": "Reforma (MX)",
        "region_key": "mexico",
        "subdivision_key": "all",
        "country_key": "all",
        "subdivision_code": "ALL",
        "country_code": "ALL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.reforma.com/favicon.ico",
        "feed_url": "https://www.reforma.com/rss/portada.xml",
    },
    # --- State feeds ---
    {
        "id": "informador_jalisco",
        "name": "El Informador (Jalisco)",
        "region_key": "mexico",
        "subdivision_key": "jalisco",
        "country_key": "jalisco",
        "subdivision_code": "JAL",
        "country_code": "JAL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.informador.mx/favicon.ico",
        "feed_url": "https://www.informador.mx/rss/jalisco.xml",
    },
    {
        "id": "el_norte_nuevo_leon",
        "name": "El Norte (Nuevo León)",
        "region_key": "mexico",
        "subdivision_key": "nuevo-leon",
        "country_key": "nuevo-leon",
        "subdivision_code": "NL",
        "country_code": "NL",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.elnorte.com/favicon.ico",
        "feed_url": "https://www.elnorte.com/rss/portada.xml",
    },
    {
        "id": "el_sol_de_toluca_edomex",
        "name": "El Sol de Toluca (Edomex)",
        "region_key": "mexico",
        "subdivision_key": "edomex",
        "country_key": "edomex",
        "subdivision_code": "MEX",
        "country_code": "MEX",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://oem.com.mx/elsoldetoluca/favicon.ico",
        "feed_url": "https://oem.com.mx/elsoldetoluca/rss",
    },
    {
        "id": "diario_de_yucatan",
        "name": "Diario de Yucatán",
        "region_key": "mexico",
        "subdivision_key": "yucatan",
        "country_key": "yucatan",
        "subdivision_code": "YUC",
        "country_code": "YUC",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.yucatan.com.mx/favicon.ico",
        "feed_url": "https://www.yucatan.com.mx/feed/",
    },
    # --- Guanajuato (GTO) ---
    {
        "id": "el_sol_del_bajio_gto",
        "name": "El Sol del Bajío (Guanajuato)",
        "region_key": "mexico",
        "subdivision_key": "guanajuato",
        "country_key": "guanajuato",
        "subdivision_code": "GTO",
        "country_code": "GTO",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://oem.com.mx/elsoldelbajio/favicon.ico",
        "feed_url": "https://oem.com.mx/elsoldelbajio/rss",
    },
    {
        "id": "am_leon_gto",
        "name": "AM León (Guanajuato)",
        "region_key": "mexico",
        "subdivision_key": "guanajuato",
        "country_key": "guanajuato",
        "subdivision_code": "GTO",
        "country_code": "GTO",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://www.am.com.mx/favicon.ico",
        "feed_url": "https://www.am.com.mx/feed/",
    },
    {
        "id": "huatulco_digital_mx",
        "name": "Huatulco Digital (Oaxaca)",
        "region_key": "mexico",
        "subdivision_key": "oaxaca",
        "country_key": "oaxaca",
        "subdivision_code": "OAX",
        "country_code": "OAX",
        "subdivision_flag_url": "https://flagcdn.com/w40/mx.png",
        "country_flag_url": "https://flagcdn.com/w40/mx.png",
        "source_logo": "https://huatulcodigital.com/wp-content/uploads/2025/11/cropped-LOGO-DIARIOS-ELECTRONICOS-scaled-1-32x32.png",
        "feed_url": "https://huatulcodigital.com/feed/",
        "request_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "es-MX,es;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
        },
    },

    # =====================================================================
    # --- Central America ---
    # =====================================================================

    # --- Guatemala (GT) ---
    {
        "id": "prensa_libre_gt",
        "name": "Prensa Libre (GT)",
        "region_key": "central-america",
        "subdivision_key": "gt",
        "country_key": "gt",
        "subdivision_code": "GT",
        "country_code": "GT",
        "subdivision_flag_url": "https://flagcdn.com/w40/gt.png",
        "country_flag_url": "https://flagcdn.com/w40/gt.png",
        "source_logo": "https://www.prensalibre.com/favicon.ico",
        "feed_url": "https://www.prensalibre.com/feed/",
    },
    {
        "id": "la_hora_gt",
        "name": "La Hora (GT)",
        "region_key": "central-america",
        "subdivision_key": "gt",
        "country_key": "gt",
        "subdivision_code": "GT",
        "country_code": "GT",
        "subdivision_flag_url": "https://flagcdn.com/w40/gt.png",
        "country_flag_url": "https://flagcdn.com/w40/gt.png",
        "source_logo": "https://lahora.gt/favicon.ico",
        "feed_url": "https://lahora.gt/feed/",
    },
    {
        "id": "republica_gt",
        "name": "República (GT)",
        "region_key": "central-america",
        "subdivision_key": "gt",
        "country_key": "gt",
        "subdivision_code": "GT",
        "country_code": "GT",
        "subdivision_flag_url": "https://flagcdn.com/w40/gt.png",
        "country_flag_url": "https://flagcdn.com/w40/gt.png",
        "source_logo": "https://republica.gt/favicon.ico",
        "feed_url": "https://republica.gt/feed",
    },
    {
        "id": "emisoras_unidas_gt",
        "name": "Emisoras Unidas (GT)",
        "region_key": "central-america",
        "subdivision_key": "gt",
        "country_key": "gt",
        "subdivision_code": "GT",
        "country_code": "GT",
        "subdivision_flag_url": "https://flagcdn.com/w40/gt.png",
        "country_flag_url": "https://flagcdn.com/w40/gt.png",
        "source_logo": "https://emisorasunidas.com/favicon.ico",
        "feed_url": "https://emisorasunidas.com/feed/",
    },

    # --- Costa Rica (CR) ---
    {
        "id": "la_nacion_cr",
        "name": "La Nación (CR)",
        "region_key": "central-america",
        "subdivision_key": "cr",
        "country_key": "cr",
        "subdivision_code": "CR",
        "country_code": "CR",
        "subdivision_flag_url": "https://flagcdn.com/w40/cr.png",
        "country_flag_url": "https://flagcdn.com/w40/cr.png",
        "source_logo": "https://www.nacion.com/favicon.ico",
        "feed_url": "https://www.nacion.com/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "delfino_cr",
        "name": "Delfino (CR)",
        "region_key": "central-america",
        "subdivision_key": "cr",
        "country_key": "cr",
        "subdivision_code": "CR",
        "country_code": "CR",
        "subdivision_flag_url": "https://flagcdn.com/w40/cr.png",
        "country_flag_url": "https://flagcdn.com/w40/cr.png",
        "source_logo": "https://delfino.cr/favicon.ico",
        "feed_url": "https://delfino.cr/feed",
    },
    {
        "id": "semanario_ucr_cr",
        "name": "Semanario Universidad (CR)",
        "region_key": "central-america",
        "subdivision_key": "cr",
        "country_key": "cr",
        "subdivision_code": "CR",
        "country_code": "CR",
        "subdivision_flag_url": "https://flagcdn.com/w40/cr.png",
        "country_flag_url": "https://flagcdn.com/w40/cr.png",
        "source_logo": "https://semanariouniversidad.com/favicon.ico",
        "feed_url": "https://semanariouniversidad.com/feed/",
    },
    {
        "id": "elmundo_cr",
        "name": "El Mundo (CR)",
        "region_key": "central-america",
        "subdivision_key": "cr",
        "country_key": "cr",
        "subdivision_code": "CR",
        "country_code": "CR",
        "subdivision_flag_url": "https://flagcdn.com/w40/cr.png",
        "country_flag_url": "https://flagcdn.com/w40/cr.png",
        "source_logo": "https://www.elmundo.cr/favicon.ico",
        "feed_url": "https://www.elmundo.cr/feed/",
    },
    {
        "id": "diarioextra_cr",
        "name": "Diario Extra (CR)",
        "region_key": "central-america",
        "subdivision_key": "cr",
        "country_key": "cr",
        "subdivision_code": "CR",
        "country_code": "CR",
        "subdivision_flag_url": "https://flagcdn.com/w40/cr.png",
        "country_flag_url": "https://flagcdn.com/w40/cr.png",
        "source_logo": "https://www.diarioextra.com/favicon.ico",
        "feed_url": "https://www.diarioextra.com/feed/",
    },

    # --- El Salvador (SV) ---
    {
        "id": "elsalvador_com_sv",
        "name": "ElSalvador.com (SV)",
        "region_key": "central-america",
        "subdivision_key": "sv",
        "country_key": "sv",
        "subdivision_code": "SV",
        "country_code": "SV",
        "subdivision_flag_url": "https://flagcdn.com/w40/sv.png",
        "country_flag_url": "https://flagcdn.com/w40/sv.png",
        "source_logo": "https://www.elsalvador.com/favicon.ico",
        "feed_url": "https://www.elsalvador.com/feed/",
    },
    {
        "id": "contrapunto_sv",
        "name": "Contrapunto (SV)",
        "region_key": "central-america",
        "subdivision_key": "sv",
        "country_key": "sv",
        "subdivision_code": "SV",
        "country_code": "SV",
        "subdivision_flag_url": "https://flagcdn.com/w40/sv.png",
        "country_flag_url": "https://flagcdn.com/w40/sv.png",
        "source_logo": "https://www.contrapunto.com.sv/favicon.ico",
        "feed_url": "https://www.contrapunto.com.sv/feed/",
    },
    {
        "id": "diario_co_latino_sv",
        "name": "Diario Co Latino (SV)",
        "region_key": "central-america",
        "subdivision_key": "sv",
        "country_key": "sv",
        "subdivision_code": "SV",
        "country_code": "SV",
        "subdivision_flag_url": "https://flagcdn.com/w40/sv.png",
        "country_flag_url": "https://flagcdn.com/w40/sv.png",
        "source_logo": "https://www.diariocolatino.com/favicon.ico",
        "feed_url": "https://www.diariocolatino.com/feed/",
    },

    # --- Honduras (HN) ---
    {
        "id": "conexihon_hn",
        "name": "Conexihon (HN)",
        "region_key": "central-america",
        "subdivision_key": "hn",
        "country_key": "hn",
        "subdivision_code": "HN",
        "country_code": "HN",
        "subdivision_flag_url": "https://flagcdn.com/w40/hn.png",
        "country_flag_url": "https://flagcdn.com/w40/hn.png",
        "source_logo": "https://www.conexihon.hn/favicon.ico",
        "feed_url": "https://www.conexihon.hn/feed/",
    },
    {
        "id": "criterio_hn",
        "name": "Criterio (HN)",
        "region_key": "central-america",
        "subdivision_key": "hn",
        "country_key": "hn",
        "subdivision_code": "HN",
        "country_code": "HN",
        "subdivision_flag_url": "https://flagcdn.com/w40/hn.png",
        "country_flag_url": "https://flagcdn.com/w40/hn.png",
        "source_logo": "https://criterio.hn/favicon.ico",
        "feed_url": "https://criterio.hn/feed/",
    },
    {
        "id": "hondudiario_hn",
        "name": "Hondudiario (HN)",
        "region_key": "central-america",
        "subdivision_key": "hn",
        "country_key": "hn",
        "subdivision_code": "HN",
        "country_code": "HN",
        "subdivision_flag_url": "https://flagcdn.com/w40/hn.png",
        "country_flag_url": "https://flagcdn.com/w40/hn.png",
        "source_logo": "https://hondudiario.com/favicon.ico",
        "feed_url": "https://hondudiario.com/feed/",
    },

    # --- Nicaragua (NI) ---
    {
        "id": "confidencial_ni",
        "name": "Confidencial (NI)",
        "region_key": "central-america",
        "subdivision_key": "ni",
        "country_key": "ni",
        "subdivision_code": "NI",
        "country_code": "NI",
        "subdivision_flag_url": "https://flagcdn.com/w40/ni.png",
        "country_flag_url": "https://flagcdn.com/w40/ni.png",
        "source_logo": "https://confidencial.digital/favicon.ico",
        "feed_url": "https://confidencial.digital/feed/",
    },
    {
        "id": "nicaragua_investiga_ni",
        "name": "Nicaragua Investiga (NI)",
        "region_key": "central-america",
        "subdivision_key": "ni",
        "country_key": "ni",
        "subdivision_code": "NI",
        "country_code": "NI",
        "subdivision_flag_url": "https://flagcdn.com/w40/ni.png",
        "country_flag_url": "https://flagcdn.com/w40/ni.png",
        "source_logo": "https://nicaraguainvestiga.com/favicon.ico",
        "feed_url": "https://nicaraguainvestiga.com/feed/",
    },

    # --- Panama (PA) ---
    {
        "id": "newsroom_pa",
        "name": "Newsroom Panama (PA)",
        "region_key": "central-america",
        "subdivision_key": "pa",
        "country_key": "pa",
        "subdivision_code": "PA",
        "country_code": "PA",
        "subdivision_flag_url": "https://flagcdn.com/w40/pa.png",
        "country_flag_url": "https://flagcdn.com/w40/pa.png",
        "source_logo": "https://newsroompanama.com/favicon.ico",
        "feed_url": "https://newsroompanama.com/feed",
    },

    # --- Belize (BZ) ---
    {
        "id": "breaking_belize_news_bz",
        "name": "Breaking Belize News (BZ)",
        "region_key": "central-america",
        "subdivision_key": "bz",
        "country_key": "bz",
        "subdivision_code": "BZ",
        "country_code": "BZ",
        "subdivision_flag_url": "https://flagcdn.com/w40/bz.png",
        "country_flag_url": "https://flagcdn.com/w40/bz.png",
        "source_logo": "https://www.breakingbelizenews.com/favicon.ico",
        "feed_url": "https://www.breakingbelizenews.com/feed/",
    },
    {
        "id": "amandala_bz",
        "name": "Amandala (BZ)",
        "region_key": "central-america",
        "subdivision_key": "bz",
        "country_key": "bz",
        "subdivision_code": "BZ",
        "country_code": "BZ",
        "subdivision_flag_url": "https://flagcdn.com/w40/bz.png",
        "country_flag_url": "https://flagcdn.com/w40/bz.png",
        "source_logo": "https://amandala.com.bz/news/favicon.ico",
        "feed_url": "https://amandala.com.bz/news/feed/",
    },
    {
        "id": "love_fm_bz",
        "name": "Love FM (BZ)",
        "region_key": "central-america",
        "subdivision_key": "bz",
        "country_key": "bz",
        "subdivision_code": "BZ",
        "country_code": "BZ",
        "subdivision_flag_url": "https://flagcdn.com/w40/bz.png",
        "country_flag_url": "https://flagcdn.com/w40/bz.png",
        "source_logo": "https://lovefm.com/favicon.ico",
        "feed_url": "https://lovefm.com/feed/",
    },
    # --- Spain (ES) ---
    {
        "id": "elpais_es",
        "name": "El País (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://elpais.com/favicon.ico",
        "feed_url": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada",
    },
    {
        "id": "elmundo_es",
        "name": "El Mundo (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.elmundo.es/favicon.ico",
        "feed_url": "https://e00-elmundo.uecdn.es/elmundo/rss/portada.xml",
    },
    {
        "id": "abc_es",
        "name": "ABC (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.abc.es/favicon.ico",
        "feed_url": "https://www.abc.es/rss/2.0/portada/",
    },
    {
        "id": "lavanguardia_es",
        "name": "La Vanguardia (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.lavanguardia.com/favicon.ico",
        "feed_url": "https://www.lavanguardia.com/rss/home.xml",
    },
    {
        "id": "elconfidencial_es",
        "name": "El Confidencial (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.elconfidencial.com/favicon.ico",
        "feed_url": "https://rss.elconfidencial.com/espana/",
    },
    {
        "id": "europapress_es",
        "name": "Europa Press (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.europapress.es/favicon.ico",
        "feed_url": "https://www.europapress.es/rss/rss.aspx",
    },
    {
        "id": "elperiodico_es",
        "name": "El Periódico (ES)",
        "region_key": "europe",
        "subdivision_key": "es",
        "country_key": "es",
        "subdivision_code": "ES",
        "country_code": "ES",
        "subdivision_flag_url": "https://flagcdn.com/w40/es.png",
        "country_flag_url": "https://flagcdn.com/w40/es.png",
        "source_logo": "https://www.elperiodico.com/favicon.ico",
        "feed_url": "https://www.elperiodico.com/es/rss/rss_portada.xml",
    },
    # --- France (FR) ---
    {
        "id": "lemonde_fr",
        "name": "Le Monde (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.lemonde.fr/favicon.ico",
        "feed_url": "https://www.lemonde.fr/rss/une.xml",
    },
    {
        "id": "20minutes_fr",
        "name": "20 Minutes (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.20minutes.fr/favicon.ico",
        "feed_url": "https://www.20minutes.fr/feeds/rss-une.xml",
    },
    {
        "id": "liberation_fr",
        "name": "Libération (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.liberation.fr/favicon.ico",
        "feed_url": "https://www.liberation.fr/arc/outboundfeeds/rss/?outputType=xml",
    },
    {
        "id": "franceinfo_fr",
        "name": "Franceinfo (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.francetvinfo.fr/favicon.ico",
        "feed_url": "https://www.francetvinfo.fr/titres.rss",
    },
    {
        "id": "ouestfrance_fr",
        "name": "Ouest-France (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.ouest-france.fr/favicon.ico",
        "feed_url": "https://www.ouest-france.fr/rss/une",
    },
    {
        "id": "ladepeche_fr",
        "name": "La Dépêche (FR)",
        "region_key": "europe",
        "subdivision_key": "fr",
        "country_key": "fr",
        "subdivision_code": "FR",
        "country_code": "FR",
        "subdivision_flag_url": "https://flagcdn.com/w40/fr.png",
        "country_flag_url": "https://flagcdn.com/w40/fr.png",
        "source_logo": "https://www.ladepeche.fr/favicon.ico",
        "feed_url": "https://www.ladepeche.fr/rss.xml",
    },
    # --- Italy (IT) ---
    {
        "id": "repubblica_it",
        "name": "La Repubblica (IT)",
        "region_key": "europe",
        "subdivision_key": "it",
        "country_key": "it",
        "subdivision_code": "IT",
        "country_code": "IT",
        "subdivision_flag_url": "https://flagcdn.com/w40/it.png",
        "country_flag_url": "https://flagcdn.com/w40/it.png",
        "source_logo": "https://www.repubblica.it/favicon.ico",
        "feed_url": "https://www.repubblica.it/rss/homepage/rss2.0.xml",
    },
    {
        "id": "ansa_it",
        "name": "ANSA (IT)",
        "region_key": "europe",
        "subdivision_key": "it",
        "country_key": "it",
        "subdivision_code": "IT",
        "country_code": "IT",
        "subdivision_flag_url": "https://flagcdn.com/w40/it.png",
        "country_flag_url": "https://flagcdn.com/w40/it.png",
        "source_logo": "https://www.ansa.it/favicon.ico",
        "feed_url": "https://www.ansa.it/sito/ansait_rss.xml",
    },
    {
        "id": "ilsole24ore_it",
        "name": "Il Sole 24 Ore (IT)",
        "region_key": "europe",
        "subdivision_key": "it",
        "country_key": "it",
        "subdivision_code": "IT",
        "country_code": "IT",
        "subdivision_flag_url": "https://flagcdn.com/w40/it.png",
        "country_flag_url": "https://flagcdn.com/w40/it.png",
        "source_logo": "https://www.ilsole24ore.com/favicon.ico",
        "feed_url": "https://www.ilsole24ore.com/rss/mondo.xml",
    },
    {
        "id": "ilfattoquotidiano_it",
        "name": "Il Fatto Quotidiano (IT)",
        "region_key": "europe",
        "subdivision_key": "it",
        "country_key": "it",
        "subdivision_code": "IT",
        "country_code": "IT",
        "subdivision_flag_url": "https://flagcdn.com/w40/it.png",
        "country_flag_url": "https://flagcdn.com/w40/it.png",
        "source_logo": "https://www.ilfattoquotidiano.it/favicon.ico",
        "feed_url": "https://www.ilfattoquotidiano.it/feed/",
    },
    {
        "id": "rainews_it",
        "name": "Rai News (IT)",
        "region_key": "europe",
        "subdivision_key": "it",
        "country_key": "it",
        "subdivision_code": "IT",
        "country_code": "IT",
        "subdivision_flag_url": "https://flagcdn.com/w40/it.png",
        "country_flag_url": "https://flagcdn.com/w40/it.png",
        "source_logo": "https://www.rainews.it/favicon.ico",
        "feed_url": "https://www.rainews.it/rss/tutti",
    },
    # --- Greece (GR) ---
    {
        "id": "naftemporiki_gr",
        "name": "Naftemporiki (GR)",
        "region_key": "europe",
        "subdivision_key": "gr",
        "country_key": "gr",
        "subdivision_code": "GR",
        "country_code": "GR",
        "subdivision_flag_url": "https://flagcdn.com/w40/gr.png",
        "country_flag_url": "https://flagcdn.com/w40/gr.png",
        "source_logo": "https://www.naftemporiki.gr/favicon.ico",
        "feed_url": "https://www.naftemporiki.gr/feed",
    },
    {
        "id": "protothema_gr",
        "name": "Proto Thema (GR)",
        "region_key": "europe",
        "subdivision_key": "gr",
        "country_key": "gr",
        "subdivision_code": "GR",
        "country_code": "GR",
        "subdivision_flag_url": "https://flagcdn.com/w40/gr.png",
        "country_flag_url": "https://flagcdn.com/w40/gr.png",
        "source_logo": "https://www.protothema.gr/favicon.ico",
        "feed_url": "https://www.protothema.gr/rss/",
    },
    {
        "id": "ingr_gr",
        "name": "in.gr (GR)",
        "region_key": "europe",
        "subdivision_key": "gr",
        "country_key": "gr",
        "subdivision_code": "GR",
        "country_code": "GR",
        "subdivision_flag_url": "https://flagcdn.com/w40/gr.png",
        "country_flag_url": "https://flagcdn.com/w40/gr.png",
        "source_logo": "https://www.in.gr/favicon.ico",
        "feed_url": "https://www.in.gr/feed/",
    },
    {
        "id": "iefimerida_gr",
        "name": "iefimerida (GR)",
        "region_key": "europe",
        "subdivision_key": "gr",
        "country_key": "gr",
        "subdivision_code": "GR",
        "country_code": "GR",
        "subdivision_flag_url": "https://flagcdn.com/w40/gr.png",
        "country_flag_url": "https://flagcdn.com/w40/gr.png",
        "source_logo": "https://www.iefimerida.gr/favicon.ico",
        "feed_url": "https://www.iefimerida.gr/rss.xml",
    },
    {
        "id": "tanea_gr",
        "name": "Ta Nea (GR)",
        "region_key": "europe",
        "subdivision_key": "gr",
        "country_key": "gr",
        "subdivision_code": "GR",
        "country_code": "GR",
        "subdivision_flag_url": "https://flagcdn.com/w40/gr.png",
        "country_flag_url": "https://flagcdn.com/w40/gr.png",
        "source_logo": "https://www.tanea.gr/favicon.ico",
        "feed_url": "https://www.tanea.gr/feed/",
    },
    # --- Portugal (PT) ---
    {
        "id": "publico_pt",
        "name": "Público (PT)",
        "region_key": "europe",
        "subdivision_key": "pt",
        "country_key": "pt",
        "subdivision_code": "PT",
        "country_code": "PT",
        "subdivision_flag_url": "https://flagcdn.com/w40/pt.png",
        "country_flag_url": "https://flagcdn.com/w40/pt.png",
        "source_logo": "https://www.publico.pt/favicon.ico",
        "feed_url": "https://feeds.feedburner.com/PublicoRSS",
    },
    {
        "id": "observador_pt",
        "name": "Observador (PT)",
        "region_key": "europe",
        "subdivision_key": "pt",
        "country_key": "pt",
        "subdivision_code": "PT",
        "country_code": "PT",
        "subdivision_flag_url": "https://flagcdn.com/w40/pt.png",
        "country_flag_url": "https://flagcdn.com/w40/pt.png",
        "source_logo": "https://observador.pt/favicon.ico",
        "feed_url": "https://observador.pt/feed/",
    },
    {
        "id": "cmjornal_pt",
        "name": "Correio da Manhã (PT)",
        "region_key": "europe",
        "subdivision_key": "pt",
        "country_key": "pt",
        "subdivision_code": "PT",
        "country_code": "PT",
        "subdivision_flag_url": "https://flagcdn.com/w40/pt.png",
        "country_flag_url": "https://flagcdn.com/w40/pt.png",
        "source_logo": "https://www.cmjornal.pt/favicon.ico",
        "feed_url": "https://www.cmjornal.pt/rss",
    },
    # --- Cyprus (CY) ---
    {
        "id": "philenews_cy",
        "name": "Philenews (CY)",
        "region_key": "europe",
        "subdivision_key": "cy",
        "country_key": "cy",
        "subdivision_code": "CY",
        "country_code": "CY",
        "subdivision_flag_url": "https://flagcdn.com/w40/cy.png",
        "country_flag_url": "https://flagcdn.com/w40/cy.png",
        "source_logo": "https://www.philenews.com/favicon.ico",
        "feed_url": "https://www.philenews.com/feed/",
    },
    {
        "id": "cyprusmail_cy",
        "name": "Cyprus Mail (CY)",
        "region_key": "europe",
        "subdivision_key": "cy",
        "country_key": "cy",
        "subdivision_code": "CY",
        "country_code": "CY",
        "subdivision_flag_url": "https://flagcdn.com/w40/cy.png",
        "country_flag_url": "https://flagcdn.com/w40/cy.png",
        "source_logo": "https://cyprus-mail.com/favicon.ico",
        "feed_url": "https://cyprus-mail.com/feed/",
    },
    {
        "id": "incyprus_cy",
        "name": "in-cyprus (CY)",
        "region_key": "europe",
        "subdivision_key": "cy",
        "country_key": "cy",
        "subdivision_code": "CY",
        "country_code": "CY",
        "subdivision_flag_url": "https://flagcdn.com/w40/cy.png",
        "country_flag_url": "https://flagcdn.com/w40/cy.png",
        "source_logo": "https://in-cyprus.philenews.com/favicon.ico",
        "feed_url": "https://in-cyprus.philenews.com/feed/",
    },
    {
        "id": "dialogos_cy",
        "name": "Dialogos (CY)",
        "region_key": "europe",
        "subdivision_key": "cy",
        "country_key": "cy",
        "subdivision_code": "CY",
        "country_code": "CY",
        "subdivision_flag_url": "https://flagcdn.com/w40/cy.png",
        "country_flag_url": "https://flagcdn.com/w40/cy.png",
        "source_logo": "https://dialogos.com.cy/favicon.ico",
        "feed_url": "https://dialogos.com.cy/feed/",
    },
    {
        "id": "politis_cy",
        "name": "Politis (CY)",
        "region_key": "europe",
        "subdivision_key": "cy",
        "country_key": "cy",
        "subdivision_code": "CY",
        "country_code": "CY",
        "subdivision_flag_url": "https://flagcdn.com/w40/cy.png",
        "country_flag_url": "https://flagcdn.com/w40/cy.png",
        "source_logo": "https://www.politis.com.cy/favicon.ico",
        "feed_url": "https://www.politis.com.cy/feed/",
    },
    # --- Croatia (HR) ---
    {
        "id": "vecernji_hr",
        "name": "Večernji list (HR)",
        "region_key": "europe",
        "subdivision_key": "hr",
        "country_key": "hr",
        "subdivision_code": "HR",
        "country_code": "HR",
        "subdivision_flag_url": "https://flagcdn.com/w40/hr.png",
        "country_flag_url": "https://flagcdn.com/w40/hr.png",
        "source_logo": "https://www.vecernji.hr/favicon.ico",
        "feed_url": "https://www.vecernji.hr/rss",
    },
    {
        "id": "indexhr_hr",
        "name": "Index.hr (HR)",
        "region_key": "europe",
        "subdivision_key": "hr",
        "country_key": "hr",
        "subdivision_code": "HR",
        "country_code": "HR",
        "subdivision_flag_url": "https://flagcdn.com/w40/hr.png",
        "country_flag_url": "https://flagcdn.com/w40/hr.png",
        "source_logo": "https://www.index.hr/favicon.ico",
        "feed_url": "https://www.index.hr/rss",
    },
    {
        "id": "24sata_hr",
        "name": "24sata (HR)",
        "region_key": "europe",
        "subdivision_key": "hr",
        "country_key": "hr",
        "subdivision_code": "HR",
        "country_code": "HR",
        "subdivision_flag_url": "https://flagcdn.com/w40/hr.png",
        "country_flag_url": "https://flagcdn.com/w40/hr.png",
        "source_logo": "https://www.24sata.hr/favicon.ico",
        "feed_url": "https://www.24sata.hr/feeds/najnovije.xml",
    },
    {
        "id": "nethr_hr",
        "name": "Net.hr (HR)",
        "region_key": "europe",
        "subdivision_key": "hr",
        "country_key": "hr",
        "subdivision_code": "HR",
        "country_code": "HR",
        "subdivision_flag_url": "https://flagcdn.com/w40/hr.png",
        "country_flag_url": "https://flagcdn.com/w40/hr.png",
        "source_logo": "https://net.hr/favicon.ico",
        "feed_url": "https://net.hr/feed/",
    },
    {
        "id": "dnevnik_hr",
        "name": "Dnevnik.hr (HR)",
        "region_key": "europe",
        "subdivision_key": "hr",
        "country_key": "hr",
        "subdivision_code": "HR",
        "country_code": "HR",
        "subdivision_flag_url": "https://flagcdn.com/w40/hr.png",
        "country_flag_url": "https://flagcdn.com/w40/hr.png",
        "source_logo": "https://dnevnik.hr/favicon.ico",
        "feed_url": "https://dnevnik.hr/rss/",
    },
    # --- Turkey (TR) ---
    {
        "id": "hurriyet_tr",
        "name": "Hürriyet (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.hurriyet.com.tr/favicon.ico",
        "feed_url": "https://www.hurriyet.com.tr/rss/anasayfa",
    },
    {
        "id": "sabah_tr",
        "name": "Sabah (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.sabah.com.tr/favicon.ico",
        "feed_url": "https://www.sabah.com.tr/rss/anasayfa.xml",
    },
    {
        "id": "haberturk_tr",
        "name": "Habertürk (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.haberturk.com/favicon.ico",
        "feed_url": "https://www.haberturk.com/rss",
    },
    {
        "id": "cumhuriyet_tr",
        "name": "Cumhuriyet (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.cumhuriyet.com.tr/favicon.ico",
        "feed_url": "https://www.cumhuriyet.com.tr/rss",
    },
    {
        "id": "aa_tr",
        "name": "Anadolu Agency (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.aa.com.tr/favicon.ico",
        "feed_url": "https://www.aa.com.tr/tr/rss/default?cat=guncel",
    },
    {
        "id": "diken_tr",
        "name": "Diken (TR)",
        "region_key": "europe",
        "subdivision_key": "tr",
        "country_key": "tr",
        "subdivision_code": "TR",
        "country_code": "TR",
        "subdivision_flag_url": "https://flagcdn.com/w40/tr.png",
        "country_flag_url": "https://flagcdn.com/w40/tr.png",
        "source_logo": "https://www.diken.com.tr/favicon.ico",
        "feed_url": "https://www.diken.com.tr/feed/",
    },
    # --- Malta (MT) ---
    {
        "id": "newsbook_mt",
        "name": "Newsbook (MT)",
        "region_key": "europe",
        "subdivision_key": "mt",
        "country_key": "mt",
        "subdivision_code": "MT",
        "country_code": "MT",
        "subdivision_flag_url": "https://flagcdn.com/w40/mt.png",
        "country_flag_url": "https://flagcdn.com/w40/mt.png",
        "source_logo": "https://newsbook.com.mt/favicon.ico",
        "feed_url": "https://newsbook.com.mt/feed/",
    },
    {
        "id": "lovinmalta_mt",
        "name": "Lovin Malta (MT)",
        "region_key": "europe",
        "subdivision_key": "mt",
        "country_key": "mt",
        "subdivision_code": "MT",
        "country_code": "MT",
        "subdivision_flag_url": "https://flagcdn.com/w40/mt.png",
        "country_flag_url": "https://flagcdn.com/w40/mt.png",
        "source_logo": "https://lovinmalta.com/favicon.ico",
        "feed_url": "https://lovinmalta.com/feed/",
    },
    {
        "id": "theshiftnews_mt",
        "name": "The Shift News (MT)",
        "region_key": "europe",
        "subdivision_key": "mt",
        "country_key": "mt",
        "subdivision_code": "MT",
        "country_code": "MT",
        "subdivision_flag_url": "https://flagcdn.com/w40/mt.png",
        "country_flag_url": "https://flagcdn.com/w40/mt.png",
        "source_logo": "https://theshiftnews.com/favicon.ico",
        "feed_url": "https://theshiftnews.com/feed/",
    },
    {
        "id": "tvmnews_mt",
        "name": "TVM News (MT)",
        "region_key": "europe",
        "subdivision_key": "mt",
        "country_key": "mt",
        "subdivision_code": "MT",
        "country_code": "MT",
        "subdivision_flag_url": "https://flagcdn.com/w40/mt.png",
        "country_flag_url": "https://flagcdn.com/w40/mt.png",
        "source_logo": "https://tvmnews.mt/favicon.ico",
        "feed_url": "https://tvmnews.mt/feed/",
    },
]

DEFAULT_REGION_KEY = "south-america"
LIVE_REGION_KEYS = {k for k, v in REGIONS.items() if v.get("status") == "live"}

REGION_ALIASES: Dict[str, str] = {}
for region_key, region_cfg in REGIONS.items():
    REGION_ALIASES[region_key] = region_key
    for alias in (region_cfg.get("aliases") or []):
        ak = (alias or "").strip().lower()
        if ak:
            REGION_ALIASES[ak] = region_key

# ----------------------------
# SQLite cache
# ----------------------------
# Render wipes the code folder on every deploy/restart, so in production
# CACHE_DB_PATH points at a persistent disk (e.g. /var/data/cache.db) and
# translations survive. Unset = next to this file, as before (local dev, staging).
_DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "cache.db")
DB_PATH = (os.getenv("CACHE_DB_PATH") or "").strip() or _DEFAULT_DB_PATH
try:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    with open(DB_PATH, "a"):
        pass
except OSError as _e:
    # e.g. CACHE_DB_PATH set before the disk is attached: don't crash, use the old spot.
    print(f"[cache] can't use {DB_PATH} ({_e}); falling back to {_DEFAULT_DB_PATH}", flush=True)
    DB_PATH = _DEFAULT_DB_PATH


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    """
    Connection that commits (or rolls back) on exit and is always closed.
    sqlite3's own `with conn:` only commits and never closes, which leaked
    one connection per call.
    """
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


_SUMMARY_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“‘'(])")
_SUMMARY_META_SUBJECT_RE = re.compile(
    r"\b(snippet|excerpt|the (provided |source )?text|the (provided |original )?(article|headline|item) (is|does|gives|offers|provides))\b",
    re.I,
)
_SUMMARY_META_LIMIT_RE = re.compile(
    r"\b(brief|short|truncated|cut off|cuts off|incomplete|repetitive|limited|little|only|no (further|additional|other|more)"
    r"|not (detail|specify|say|give|provide|include|explain|mention|elaborate|describe|offer|indicate|state|clarify|contain|identify|name|cover)"
    r"|does ?n[o']t|without (further|additional|specific)|uninformative|general overview|unclear|empty|lacks?)\b",
    re.I,
)
_SUMMARY_LEAD_RE = re.compile(
    r"^((according to|based on|per|as described in|as noted in|from) the (provided )?(snippet|excerpt|text)\s*,?\s*"
    r"|the (snippet|excerpt) (also )?(notes|says|reports|indicates|mentions|adds|states|explains|suggests) that\s+)",
    re.I,
)


def _clean_summary(summary: str) -> str:
    """Drop the translator's notes about its own input ("The snippet is brief...").

    The model sometimes ends a summary with a remark about the RSS snippet it was
    given. Readers don't need that, so remove those sentences and strip
    "According to the snippet," lead-ins. If nothing would be left, keep the original.
    """
    s = (summary or "").strip()
    if not s or not _SUMMARY_META_SUBJECT_RE.search(s):
        return s
    kept = []
    for sent in _SUMMARY_SENT_SPLIT_RE.split(s):
        t = sent.strip()
        if not t:
            continue
        if _SUMMARY_META_SUBJECT_RE.search(t) and _SUMMARY_META_LIMIT_RE.search(t):
            continue
        t = _SUMMARY_LEAD_RE.sub("", t)
        if t:
            t = t[0].upper() + t[1:]
        kept.append(t)
    out = " ".join(kept).strip()
    return out or s


def _init_db() -> None:
    with _db() as conn:
        # WAL lets the background worker write while requests read.
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS enrich_cache (
              link TEXT PRIMARY KEY,
              title_en TEXT,
              summary_en TEXT,
              ai_category TEXT DEFAULT '',
              created_utc TEXT NOT NULL
            )
            """
        )

        # Migration: add ai_category column if missing (existing DBs)
        try:
            conn.execute("ALTER TABLE enrich_cache ADD COLUMN ai_category TEXT DEFAULT ''")
        except Exception:
            pass  # column already exists

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cluster_enrich_cache (
              cluster_id TEXT PRIMARY KEY,
              title_en TEXT,
              summary_en TEXT,
              ai_category TEXT DEFAULT '',
              created_utc TEXT NOT NULL
            )
            """
        )

        # Migration: add ai_category column if missing (existing DBs)
        try:
            conn.execute("ALTER TABLE cluster_enrich_cache ADD COLUMN ai_category TEXT DEFAULT ''")
        except Exception:
            pass  # column already exists

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cluster_meta_cache (
              cluster_id TEXT PRIMARY KEY,
              keywords_json TEXT,
              entities_json TEXT,
              confidence REAL,
              created_utc TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS top_cache (
              cache_key TEXT PRIMARY KEY,
              payload_json TEXT NOT NULL,
              created_utc TEXT NOT NULL
            )
            """
        )

        conn.execute("CREATE INDEX IF NOT EXISTS idx_enrich_created ON enrich_cache(created_utc)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cluster_enrich_created ON cluster_enrich_cache(created_utc)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cluster_meta_created ON cluster_meta_cache(created_utc)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_top_cache_created ON top_cache(created_utc)")

        # One-off clean-ups, each run once per database.
        conn.execute("CREATE TABLE IF NOT EXISTS one_off_fixes (name TEXT PRIMARY KEY, done_utc TEXT NOT NULL)")
        fix = "2026-11-drop-greek-translations"
        if not conn.execute("SELECT 1 FROM one_off_fixes WHERE name = ?", (fix,)).fetchone():
            # Until the Greek-letters fix in _TOKEN_RE, unrelated stories from Greek-language
            # sites (in.gr worst) were grouped together and shared one translation, which was
            # then saved under each story's own link. Drop those so they are redone correctly.
            from urllib.parse import urlparse
            for src in SOURCES:
                if get_lang_for_subdivision(src.get("subdivision_key") or src.get("country_key")) != "el":
                    continue
                host = (urlparse(src.get("feed_url") or "").hostname or "").removeprefix("www.")
                if host:
                    conn.execute(
                        "DELETE FROM enrich_cache WHERE link LIKE ? OR link LIKE ?",
                        (f"%://{host}/%", f"%.{host}/%"),
                    )
            conn.execute("INSERT INTO one_off_fixes (name, done_utc) VALUES (?, ?)", (fix, datetime.now(timezone.utc).isoformat()))
        fix = "2026-11-strip-snippet-notes"
        if not conn.execute("SELECT 1 FROM one_off_fixes WHERE name = ?", (fix,)).fetchone():
            # Until the prompt was reworded, the translator often ended a summary with a
            # note about its input ("The snippet is brief..."). Clean the saved ones.
            for table, key in (("enrich_cache", "link"), ("cluster_enrich_cache", "cluster_id")):
                rows = conn.execute(
                    f"SELECT {key}, summary_en FROM {table} WHERE summary_en LIKE '%snippet%' OR summary_en LIKE '%excerpt%'"
                ).fetchall()
                for row in rows:
                    cleaned = _clean_summary(row["summary_en"] or "")
                    if cleaned != (row["summary_en"] or ""):
                        conn.execute(f"UPDATE {table} SET summary_en = ? WHERE {key} = ?", (cleaned, row[key]))
            conn.execute("INSERT INTO one_off_fixes (name, done_utc) VALUES (?, ?)", (fix, datetime.now(timezone.utc).isoformat()))
        conn.commit()


_last_prune_ts = 0.0


def _prune_cache() -> Dict[str, int]:
    """
    Now that the cache lives on a persistent disk it would otherwise grow forever.
    Drops translations older than CACHE_KEEP_DAYS (default 30; older stories are
    rarely shown and get re-translated on demand) and /top payloads older than 2 days.
    """
    global _last_prune_ts
    _last_prune_ts = time.time()
    keep_days = max(1, _env_int("CACHE_KEEP_DAYS", 30))
    now = datetime.now(timezone.utc)
    cutoffs = {
        "enrich_cache": (now - timedelta(days=keep_days)).isoformat(),
        "cluster_enrich_cache": (now - timedelta(days=keep_days)).isoformat(),
        "cluster_meta_cache": (now - timedelta(days=keep_days)).isoformat(),
        "top_cache": (now - timedelta(days=2)).isoformat(),
    }
    deleted: Dict[str, int] = {}
    try:
        with _db() as conn:
            for table, cutoff in cutoffs.items():
                cur = conn.execute(f"DELETE FROM {table} WHERE created_utc < ?", (cutoff,))
                deleted[table] = cur.rowcount
    except Exception:
        pass
    return deleted


_init_db()

# ----------------------------
# Helpers
# ----------------------------
_TAG_RE = re.compile(r"<[^>]+>")


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _strip_html(s: str) -> str:
    if not s:
        return ""
    s = _TAG_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# WordPress feeds (in.gr and others) end every summary with "The post <title> appeared
# first on <site>." Left in, those identical English words were the only words the
# grouping code could read in Greek stories, so unrelated stories were merged into one.
_WP_FOOTER_RE = re.compile(r"\s*\bThe post\b.*?\bappeared first on\b.*$", re.IGNORECASE | re.DOTALL)


def _clean_text_any(s: str, max_chars: int = 700) -> str:
    s = _strip_html(s)
    s = html_lib.unescape(s)  # e.g. "&#8211;" left over in some feeds
    s = _WP_FOOTER_RE.sub("", s).strip()
    if len(s) > max_chars:
        s = s[: max_chars - 1].rstrip() + "…"
    return s


def _range_to_since(range_str: str) -> datetime:
    r = (range_str or "24h").strip().lower()
    if r == "24h":
        delta = timedelta(hours=24)
    elif r == "3d":
        delta = timedelta(days=3)
    elif r == "7d":
        delta = timedelta(days=7)
    elif r == "30d":
        delta = timedelta(days=30)
    else:
        delta = timedelta(hours=24)
    return datetime.now(timezone.utc) - delta


def _parse_date(entry: Dict[str, Any]) -> Optional[datetime]:
    dt_struct = entry.get("published_parsed") or entry.get("updated_parsed")
    if dt_struct:
        try:
            return datetime(*dt_struct[:6], tzinfo=timezone.utc)
        except Exception:
            pass

    for key in ("published", "updated"):
        val = entry.get(key)
        if isinstance(val, str) and val.strip():
            try:
                parsed = feedparser._parse_date(val)
                if parsed:
                    return datetime(*parsed[:6], tzinfo=timezone.utc)
            except Exception:
                pass
            # Some feeds (UOL) write the date in Portuguese, e.g. "Seg, 09 Nov 2026 04:00:00 -0300",
            # which feedparser can't read, so every story came out undated.
            parsed_local = _parse_localized_rfc822(val)
            if parsed_local:
                return parsed_local

    return None


# Portuguese and Spanish month abbreviations -> English (only the ones that differ).
_LOCAL_MONTHS = {
    "fev": "Feb", "abr": "Apr", "mai": "May", "ago": "Aug", "set": "Sep", "sept": "Sep",
    "out": "Oct", "dez": "Dec", "ene": "Jan", "dic": "Dec",
}


def _parse_localized_rfc822(val: str) -> Optional[datetime]:
    """Read an RSS date whose day/month names are in Portuguese or Spanish."""
    s = re.sub(r"^[^\d,]{2,12},\s*", "", val.strip())  # drop the weekday ("Seg, ", "Lun, ", "Sáb, ")
    parts = s.split()
    if len(parts) < 4:
        return None
    month = parts[1].rstrip(".").lower()
    parts[1] = _LOCAL_MONTHS.get(month, month.capitalize())
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(" ".join(parts))
    except Exception:
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _matches_q(article: Dict[str, Any], q: str) -> bool:
    if not q:
        return True
    qn = q.strip().lower()
    if not qn:
        return True
    hay = " ".join(
        [
            str(article.get("title", "")),
            str(article.get("snippet_text", "")),
            str(article.get("source", "")),
            str(article.get("title_en", "")),
            str(article.get("summary_en", "")),
        ]
    ).lower()
    return qn in hay


def _strip_internal_fields(obj: Any) -> Any:
    if isinstance(obj, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in obj.items():
            if isinstance(k, str) and k.startswith("_"):
                continue
            cleaned[k] = _strip_internal_fields(v)
        return cleaned
    if isinstance(obj, list):
        return [_strip_internal_fields(x) for x in obj]
    return obj


def _normalize_region(region: Optional[str]) -> str:
    raw = (region or DEFAULT_REGION_KEY).strip().lower()
    if not raw:
        raw = DEFAULT_REGION_KEY

    resolved = REGION_ALIASES.get(raw)
    if not resolved or resolved not in REGIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid region. Use one of: {','.join(REGIONS.keys())}",
        )
    return resolved


def _require_live_region(region: str) -> str:
    r = _normalize_region(region)
    if r not in LIVE_REGION_KEYS:
        raise HTTPException(status_code=404, detail=f"Region '{r}' is not live yet.")
    return r


def _region_cfg(region: str) -> Dict[str, Any]:
    r = _normalize_region(region)
    cfg = REGIONS.get(r)
    if not cfg:
        raise HTTPException(status_code=400, detail=f"Invalid region '{r}'.")
    return cfg


def _region_subdivision_label(region: str) -> str:
    cfg = _region_cfg(region)
    return str(cfg.get("subdivision_label") or "Subdivision")


def _region_subdivision_meta(region: str) -> Dict[str, Dict[str, str]]:
    cfg = _region_cfg(region)
    subdivisions = cfg.get("subdivisions") or {}
    if subdivisions:
        return subdivisions

    countries = cfg.get("countries") or {}
    return countries


def _region_country_meta(region: str) -> Dict[str, Dict[str, str]]:
    # Backward compatibility wrapper
    return _region_subdivision_meta(region)


def _valid_subdivision_keys_for_region(region: str) -> set:
    meta = _region_subdivision_meta(region)
    return set(meta.keys())


def _valid_country_keys_for_region(region: str) -> set:
    # Backward compatibility wrapper
    return _valid_subdivision_keys_for_region(region)


def _default_subdivision_for_region(region: str) -> str:
    cfg = _region_cfg(region)
    default_subdivision = (cfg.get("default_subdivision") or "").strip().lower()
    valid = _valid_subdivision_keys_for_region(region)
    if default_subdivision and default_subdivision in valid:
        return default_subdivision

    default_country = (cfg.get("default_country") or "").strip().lower()
    if default_country and default_country in valid:
        return default_country

    if valid:
        return sorted(valid)[0]
    return ""


def _default_country_for_region(region: str) -> str:
    # Backward compatibility wrapper
    return _default_subdivision_for_region(region)


def _normalize_subdivision_for_region(region: str, subdivision: Optional[str]) -> str:
    r = _require_live_region(region)
    raw = (subdivision or "").strip().lower()
    if not raw:
        raw = _default_subdivision_for_region(r)

    valid = _valid_subdivision_keys_for_region(r)
    if raw not in valid:
        raise HTTPException(status_code=400, detail=f"Invalid subdivision for region '{r}'.")
    return raw


def _normalize_country_for_region(region: str, country: Optional[str]) -> str:
    # Backward compatibility wrapper
    return _normalize_subdivision_for_region(region, country)


def _resolve_subdivision_param(subdivision: Optional[str], country: Optional[str]) -> Optional[str]:
    raw_subdivision = (subdivision or "").strip()
    if raw_subdivision:
        return raw_subdivision
    raw_country = (country or "").strip()
    if raw_country:
        return raw_country
    return None


def _sources_for_region(region: str) -> List[Dict[str, Any]]:
    r = _normalize_region(region)
    return [s for s in SOURCES if (s.get("region_key") or "").strip().lower() == r]


# ----------------------------
# Robust feed fetch (timeout + UA)
# ----------------------------
DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


# gc.collect() frees Python objects, but glibc keeps the freed pages instead of
# returning them to the OS, so RSS creeps up until Render restarts the instance.
# malloc_trim(0) hands that free memory back. No-op where glibc isn't available.
try:
    import ctypes
    _malloc_trim = ctypes.CDLL("libc.so.6").malloc_trim
except Exception:
    _malloc_trim = None


def _release_memory() -> None:
    gc.collect()
    if _malloc_trim is not None:
        try:
            _malloc_trim(0)
        except Exception:
            pass


# Feeds larger than this are skipped (the biggest real feed is ~4 MB), so one
# oversized response can't push the 512Mi container over its memory limit.
_FEED_MAX_BYTES = int(os.getenv("FEED_MAX_BYTES", str(10 * 1024 * 1024)))


# In-memory feed cache: avoids re-fetching the same RSS URL within a short window.
# Stores only the fields we actually use from feedparser results to save memory.
_FEED_CACHE: Dict[str, Dict[str, Any]] = {}
_FEED_CACHE_LOCK = threading.Lock()
_FEED_CACHE_MAX = int(os.getenv("FEED_CACHE_MAX", "30"))

def _feed_cache_ttl_s() -> int:
    try:
        return int((os.getenv("FEED_CACHE_TTL_S") or "300").strip())
    except Exception:
        return 300  # 5 minutes default


def _slim_entry(entry: Any) -> Dict[str, Any]:
    """Extract only the fields _build_article / _parse_date / _extract_entry_categories use."""
    slim: Dict[str, Any] = {}
    for key in ("title", "link", "published", "updated",
                "published_parsed", "updated_parsed", "category", "categories", "tags"):
        val = entry.get(key)
        if val is not None:
            slim[key] = val
    # summary/description: cap at 800 chars to prevent huge RSS entries from blowing memory
    for key in ("summary", "description"):
        val = entry.get(key)
        if val:
            slim[key] = str(val)[:800]
    # content is a list of dicts; only keep the first value, capped at 800 chars
    content = entry.get("content")
    if isinstance(content, list) and content:
        text = (content[0].get("value", "") if isinstance(content[0], dict) else "")
        slim["content"] = [{"value": text[:800]}]
    return slim


def _slim_feed(parsed: Any) -> Dict[str, Any]:
    """Return a lightweight dict with only entries + debug metadata from a feedparser result."""
    return {
        "entries": [_slim_entry(e) for e in (parsed.entries or [])],
        "bozo": bool(getattr(parsed, "bozo", False)),
        "bozo_exception": getattr(parsed, "bozo_exception", None),
    }


class _SlimFeed:
    """Lightweight stand-in for feedparser.FeedParserDict so existing code
    that accesses .entries / .bozo / .bozo_exception keeps working."""
    __slots__ = ("entries", "bozo", "bozo_exception")

    def __init__(self, data: Dict[str, Any]):
        self.entries = data.get("entries", [])
        self.bozo = data.get("bozo", False)
        self.bozo_exception = data.get("bozo_exception")


def _fetch_feed(feed_url: str, timeout_s: int = 12, custom_headers: Optional[Dict[str, str]] = None, max_entries: Optional[int] = None) -> Any:
    ttl = _feed_cache_ttl_s()
    now = time.time()

    # Check cache first
    with _FEED_CACHE_LOCK:
        cached = _FEED_CACHE.get(feed_url)
        if cached and (now - cached["ts"]) < ttl:
            return _SlimFeed(cached["data"])

    headers = {
        "User-Agent": DEFAULT_UA,
        "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
    }
    if custom_headers:
        headers.update(custom_headers)

    req = urllib.request.Request(
        feed_url,
        headers=headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read(_FEED_MAX_BYTES + 1)
        if len(raw) > _FEED_MAX_BYTES:
            raise RuntimeError(f"feed larger than {_FEED_MAX_BYTES} bytes, skipped")

        # Decompress if gzip or brotli encoded
        content_encoding = resp.headers.get('Content-Encoding', '')
        if 'gzip' in content_encoding or (len(raw) > 2 and raw[:2] == b'\x1f\x8b'):
            import zlib
            try:
                # max_length stops a small compressed body expanding past the cap
                raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw, _FEED_MAX_BYTES + 1)
            except Exception:
                pass  # If decompression fails, try parsing as-is
        elif 'br' in content_encoding:
            try:
                import brotli
                raw = brotli.decompress(raw)
            except Exception:
                pass  # If decompression fails, try parsing as-is
        if len(raw) > _FEED_MAX_BYTES:
            raise RuntimeError(f"feed larger than {_FEED_MAX_BYTES} bytes once decompressed, skipped")

        parsed = feedparser.parse(raw)
        
        # Memory optimization: limit entries if requested
        # Also enforce a global max of 50 entries per feed regardless of source config
        entries = getattr(parsed, 'entries', None)
        if entries and len(entries) > 50:
            parsed.entries = parsed.entries[:50]
        
        if max_entries is not None and hasattr(parsed, 'entries'):
            parsed.entries = parsed.entries[:max_entries]
        
        slim_data = _slim_feed(parsed)
        # Discard the heavy feedparser object immediately
        del parsed
        del raw

        # Store slimmed data in cache
        with _FEED_CACHE_LOCK:
            _FEED_CACHE[feed_url] = {"ts": now, "data": slim_data}
            # Evict oldest entries if cache grows too large
            if len(_FEED_CACHE) > _FEED_CACHE_MAX:
                cutoff = now - ttl
                stale = [k for k, v in _FEED_CACHE.items() if v["ts"] < cutoff]
                for k in stale:
                    _FEED_CACHE.pop(k, None)
                # If still over limit after stale eviction, drop oldest
                if len(_FEED_CACHE) > _FEED_CACHE_MAX:
                    items = sorted(_FEED_CACHE.items(), key=lambda kv: kv[1]["ts"])
                    for k, _v in items[:len(_FEED_CACHE) - _FEED_CACHE_MAX]:
                        _FEED_CACHE.pop(k, None)
        _release_memory()
        return _SlimFeed(slim_data)
    except urllib.error.URLError as e:
        raise RuntimeError(f"URL error: {e}")
    except Exception as e:
        raise RuntimeError(f"Fetch failed: {e}")


# ----------------------------
# Cache helpers (link-based enrichment)
# ----------------------------
def _get_cached_enrich(link: str) -> Optional[Dict[str, Any]]:
    with _db() as conn:
        row = conn.execute(
            "SELECT title_en, summary_en, ai_category, created_utc FROM enrich_cache WHERE link = ?",
            (link,),
        ).fetchone()
        if not row:
            return None
        return {
            "title_en": row["title_en"],
            "summary_en": row["summary_en"],
            "ai_category": row["ai_category"] or "",
            "created_utc": row["created_utc"],
        }


def _set_cached_enrich(link: str, title_en: str, summary_en: str, ai_category: str = "") -> None:
    with _db() as conn:
        conn.execute(
            """
            INSERT INTO enrich_cache (link, title_en, summary_en, ai_category, created_utc)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(link) DO UPDATE SET
              title_en=excluded.title_en,
              summary_en=excluded.summary_en,
              ai_category=excluded.ai_category,
              created_utc=excluded.created_utc
            """,
            (link, title_en, summary_en, ai_category or "", _now_utc_iso()),
        )
        conn.commit()


# ----------------------------
# Cluster enrichment cache helpers
# ----------------------------
def _cluster_enrich_ttl_s() -> int:
    try:
        return int((os.getenv("CLUSTER_ENRICH_TTL_S") or "86400").strip())
    except Exception:
        return 86400


def _iso_is_fresh(created_utc: str, ttl_s: int) -> bool:
    if not created_utc:
        return False
    try:
        dt = datetime.fromisoformat(created_utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - dt.astimezone(timezone.utc)
        return age.total_seconds() <= float(ttl_s)
    except Exception:
        return False


def _parse_iso_utc(s: str) -> Optional[datetime]:
    raw = (s or "").strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _get_cached_cluster_enrich(cluster_id: str) -> Optional[Dict[str, Any]]:
    cid = (cluster_id or "").strip()
    if not cid:
        return None
    with _db() as conn:
        row = conn.execute(
            "SELECT title_en, summary_en, ai_category, created_utc FROM cluster_enrich_cache WHERE cluster_id = ?",
            (cid,),
        ).fetchone()
        if not row:
            return None
        return {"title_en": row["title_en"], "summary_en": row["summary_en"], "ai_category": row["ai_category"] or "", "created_utc": row["created_utc"]}


def _get_fresh_cluster_enrich(cluster_id: str) -> Optional[Dict[str, Any]]:
    cached = _get_cached_cluster_enrich(cluster_id)
    if not cached:
        return None
    if not cached.get("title_en") or not cached.get("summary_en"):
        return None
    if not _iso_is_fresh(cached.get("created_utc") or "", _cluster_enrich_ttl_s()):
        return None
    return cached


def _set_cached_cluster_enrich(cluster_id: str, title_en: str, summary_en: str, ai_category: str = "") -> None:
    cid = (cluster_id or "").strip()
    if not cid:
        return
    with _db() as conn:
        conn.execute(
            """
            INSERT INTO cluster_enrich_cache (cluster_id, title_en, summary_en, ai_category, created_utc)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cluster_id) DO UPDATE SET
              title_en=excluded.title_en,
              summary_en=excluded.summary_en,
              ai_category=excluded.ai_category,
              created_utc=excluded.created_utc
            """,
            (cid, title_en, summary_en, ai_category or "", _now_utc_iso()),
        )
        conn.commit()


# ----------------------------
# Cluster meta cache helpers
# ----------------------------
def _set_cluster_meta(cluster_id: str, keywords: List[str], entities: List[str], confidence: float) -> None:
    cid = (cluster_id or "").strip()
    if not cid:
        return
    try:
        keywords_json = json.dumps(keywords, ensure_ascii=False)
        entities_json = json.dumps(entities, ensure_ascii=False)
    except Exception:
        keywords_json = "[]"
        entities_json = "[]"

    conf = float(confidence)
    if conf < 0.0:
        conf = 0.0
    if conf > 1.0:
        conf = 1.0

    with _db() as conn:
        conn.execute(
            """
            INSERT INTO cluster_meta_cache (cluster_id, keywords_json, entities_json, confidence, created_utc)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(cluster_id) DO UPDATE SET
              keywords_json=excluded.keywords_json,
              entities_json=excluded.entities_json,
              confidence=excluded.confidence,
              created_utc=excluded.created_utc
            """,
            (cid, keywords_json, entities_json, conf, _now_utc_iso()),
        )
        conn.commit()


# ----------------------------
# /top payload cache
# ----------------------------
def _top_ttl_s() -> int:
    try:
        return int((os.getenv("TOP_TTL_S") or "120").strip())
    except Exception:
        return 120


def _top_cache_max_rows() -> int:
    try:
        return int((os.getenv("TOP_CACHE_MAX_ROWS") or "150").strip())
    except Exception:
        return 150


def _top_cache_key(region: str, subdivision: str, range: str, q: str, limit: int, sources: Optional[str] = None) -> str:
    rg = (region or "").strip().lower()
    sd = (subdivision or "").strip().lower()
    r = (range or "").strip().lower()
    qq = (q or "").strip().lower()
    lim = int(limit)
    src = (sources or "").strip()
    return f"top|region={rg}|subdivision={sd}|range={r}|q={qq}|limit={lim}|sources={src}"


def _top_stale_max_s() -> int:
    """How old a saved page may be and still be shown when the backend is too busy
    to build a fresh one (better a page from a few minutes ago than an empty one)."""
    try:
        return int((os.getenv("TOP_STALE_MAX_S") or "43200").strip())
    except Exception:
        return 43200


def _top_cache_get(cache_key: str, max_age_s: Optional[int] = None) -> Optional[Tuple[Dict[str, Any], int]]:
    """A saved /top page and its age in seconds, if it is younger than max_age_s
    (default: the normal TTL)."""
    ttl = _top_ttl_s()
    if ttl <= 0:
        return None
    if max_age_s is not None:
        ttl = max(ttl, int(max_age_s))

    with _db() as conn:
        row = conn.execute(
            "SELECT payload_json, created_utc FROM top_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()

    if not row:
        return None

    created = row["created_utc"] or ""
    if not _iso_is_fresh(created, ttl):
        return None

    try:
        payload = json.loads(row["payload_json"] or "{}")
    except Exception:
        return None

    try:
        dt = datetime.fromisoformat(created)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_s = int((datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds())
        if age_s < 0:
            age_s = 0
    except Exception:
        age_s = 0

    return payload, age_s


def _top_cache_set(cache_key: str, payload: Dict[str, Any]) -> None:
    ttl = _top_ttl_s()
    if ttl <= 0:
        return

    payload_json = json.dumps(payload, ensure_ascii=False)
    now = _now_utc_iso()

    with _db() as conn:
        conn.execute(
            """
            INSERT INTO top_cache (cache_key, payload_json, created_utc)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
              payload_json=excluded.payload_json,
              created_utc=excluded.created_utc
            """,
            (cache_key, payload_json, now),
        )
        conn.commit()

        max_rows = _top_cache_max_rows()
        if max_rows > 0:
            count_row = conn.execute("SELECT COUNT(*) AS n FROM top_cache").fetchone()
            n = int(count_row["n"]) if count_row and count_row["n"] is not None else 0
            if n > max_rows:
                to_delete = n - max_rows
                keys = conn.execute(
                    """
                    SELECT cache_key FROM top_cache
                    ORDER BY created_utc ASC
                    LIMIT ?
                    """,
                    (to_delete,),
                ).fetchall()
                for r in keys:
                    conn.execute("DELETE FROM top_cache WHERE cache_key = ?", (r["cache_key"],))
                conn.commit()


def _inject_cluster_cache_into_payload(payload: Dict[str, Any]) -> None:
    try:
        clusters = payload.get("clusters") or []
        if not isinstance(clusters, list):
            return

        for cobj in clusters:
            if not isinstance(cobj, dict):
                continue
            cid = (cobj.get("cluster_id") or "").strip()
            if not cid:
                continue
            best_item = cobj.get("best_item")
            if not isinstance(best_item, dict):
                continue

            if best_item.get("title_en") and best_item.get("summary_en"):
                continue

            cached_cluster = _get_fresh_cluster_enrich(cid)
            if not cached_cluster:
                continue

            best_item["title_en"] = cached_cluster.get("title_en") or ""
            best_item["summary_en"] = cached_cluster.get("summary_en") or ""
            best_item["ai_category"] = cached_cluster.get("ai_category") or ""
            best_item["has_cached_summary"] = True
    except Exception:
        return


# ----------------------------
# /news TTL cache
# ----------------------------
_NEWS_CACHE_LOCK = threading.Lock()
_NEWS_CACHE: Dict[str, Dict[str, Any]] = {}


def _news_ttl_s() -> int:
    try:
        return int((os.getenv("NEWS_TTL_S") or "120").strip())
    except Exception:
        return 120


def _news_cache_max_keys() -> int:
    try:
        return int((os.getenv("NEWS_CACHE_MAX_KEYS") or "20").strip())
    except Exception:
        return 20


def _news_cache_get(key: str) -> Optional[Tuple[Dict[str, Any], int]]:
    ttl = _news_ttl_s()
    if ttl <= 0:
        return None

    now = time.time()
    with _NEWS_CACHE_LOCK:
        entry = _NEWS_CACHE.get(key)
        if not entry:
            return None
        age = int(now - float(entry.get("ts", 0.0)))
        if age < 0:
            age = 0
        if age > ttl:
            _NEWS_CACHE.pop(key, None)
            return None

        # Return cached payload directly (no deepcopy — entries are
        # effectively read-only between cache refreshes)
        return entry.get("payload", {}), age


def _news_cache_set(key: str, payload: Dict[str, Any]) -> None:
    ttl = _news_ttl_s()
    if ttl <= 0:
        return

    now = time.time()
    with _NEWS_CACHE_LOCK:
        _NEWS_CACHE[key] = {"ts": now, "payload": payload}

        max_keys = _news_cache_max_keys()
        if max_keys > 0 and len(_NEWS_CACHE) > max_keys:
            items = list(_NEWS_CACHE.items())
            items.sort(key=lambda kv: float(kv[1].get("ts", 0.0)))
            for k, _v in items[: max(1, len(_NEWS_CACHE) - max_keys)]:
                _NEWS_CACHE.pop(k, None)


# ----------------------------
# Simple rate limit
# ----------------------------
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: Dict[str, List[float]] = {}


def _env_bool(key: str, default: bool = False) -> bool:
    v = (os.getenv(key) or "").strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
            return False
    return default


def _env_int(key: str, default: int) -> int:
    try:
        return int((os.getenv(key) or "").strip())
    except Exception:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float((os.getenv(key) or "").strip())
    except Exception:
        return default


def _backend_secret() -> str:
    return (os.getenv("BACKEND_SHARED_SECRET") or "").strip()


def _has_backend_key(req: Request) -> bool:
    secret = _backend_secret()
    if not secret:
        return False
    sent = (req.headers.get("x-backend-key") or "").strip()
    return bool(sent) and hmac.compare_digest(sent.encode("utf-8"), secret.encode("utf-8"))


def _require_backend_key(req: Request) -> None:
    """
    Paid / side-effecting endpoints (/enrich, /feedback) only accept calls from
    our own Next.js API routes once BACKEND_SHARED_SECRET is set (same value in
    Vercel and Render). Until it's set, behaviour is unchanged so deploys don't break.
    """
    if _backend_secret() and not _has_backend_key(req):
        raise HTTPException(status_code=403, detail="Forbidden")


def _client_ip(req: Request) -> str:
    # Behind Vercel, req.client is Vercel's server, so every visitor would share
    # one bucket. Trust the forwarded visitor IP only from a caller holding the secret.
    if _has_backend_key(req):
        fwd = (req.headers.get("x-client-ip") or "").strip()
        if fwd:
            return fwd[:64]
    try:
        if req.client and req.client.host:
            return str(req.client.host)
    except Exception:
        pass
    return "unknown"


def _rate_limit_check(req: Request) -> None:
    if not _env_bool("ENRICH_RATE_LIMIT_ENABLED", default=True):
        return

    rpm = _env_int("ENRICH_RPM", 30)
    window_s = _env_int("ENRICH_WINDOW_S", 60)

    if rpm <= 0:
        return
    if window_s <= 0:
        window_s = 60

    ip = _client_ip(req)
    now = time.time()
    cutoff = now - float(window_s)

    with _RATE_LOCK:
        bucket = _RATE_BUCKETS.get(ip) or []
        bucket = [t for t in bucket if t >= cutoff]

        if len(bucket) >= rpm:
            retry_after = 5
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded for /enrich. Try again in a few seconds.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)
        _RATE_BUCKETS[ip] = bucket

        # Periodic global cleanup: remove stale IPs to prevent unbounded growth
        if len(_RATE_BUCKETS) > 200:
            stale_ips = [k for k, v in _RATE_BUCKETS.items() if not v or max(v) < cutoff]
            for k in stale_ips:
                _RATE_BUCKETS.pop(k, None)


# ----------------------------
# Source category extraction + mapping
# ----------------------------
def _extract_entry_categories(entry: Dict[str, Any]) -> List[str]:
    cats: List[str] = []

    tags = entry.get("tags")
    if isinstance(tags, list):
        for t in tags:
            try:
                if isinstance(t, dict):
                    term = (t.get("term") or t.get("label") or "").strip()
                    if term:
                        cats.append(term)
                else:
                    s = str(t).strip()
                    if s:
                        cats.append(s)
            except Exception:
                continue

    cat = entry.get("category")
    if isinstance(cat, str) and cat.strip():
        cats.append(cat.strip())

    categories = entry.get("categories")
    if isinstance(categories, list):
        for c in categories:
            try:
                if isinstance(c, str) and c.strip():
                    cats.append(c.strip())
                elif isinstance(c, dict):
                    term = (c.get("term") or c.get("label") or "").strip()
                    if term:
                        cats.append(term)
                else:
                    s = str(c).strip()
                    if s:
                        cats.append(s)
            except Exception:
                continue

    seen = set()
    out: List[str] = []
    for c in cats:
        cc = c.strip()
        if not cc:
            continue
        key = cc.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(cc)
    return out


def _norm_cat(s: str) -> str:
    t = (s or "").strip().lower()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"\s+", " ", t)
    return t


def _map_source_category_to_topic(cat: str) -> Optional[str]:
    c = _norm_cat(cat)
    if not c:
        return None

    if any(x in c for x in ["conflicto", "guerra", "invasion", "invasión", "tension", "tensión"]):
        if any(
            x in c
            for x in [
                "medio oriente",
                "oriente medio",
                "israel",
                "gaza",
                "palest",
                "iran",
                "irán",
                "teheran",
                "teherán",
                "ucrania",
                "rusia",
                "otan",
                "onu",
                "china",
                "eeuu",
                "estados unidos",
                "union europea",
                "unión europea",
            ]
        ):
            return "World"
        return "World"

    if any(
        x in c
        for x in [
            "medio oriente",
            "oriente medio",
            "israel",
            "gaza",
            "palest",
            "iran",
            "irán",
            "ucrania",
            "rusia",
            "onu",
            "otan",
            "union europea",
            "unión europea",
            "eeuu",
            "estados unidos",
        ]
    ):
        return "World"

    if any(x in c for x in ["clima", "meteorolog", "meteorologí", "tiempo", "pronostico", "pronóstico", "inumet"]):
        return "Environment"

    if any(
        x in c
        for x in [
            "deporte",
            "deportes",
            "sports",
            "futbol",
            "fútbol",
            "futebol",
            "tenis",
            "rugby",
            "basquet",
            "básquet",
            "basket",
        ]
    ):
        return "Sports"

    if any(
        x in c
        for x in [
            "politica",
            "política",
            "gobierno",
            "parlamento",
            "elecciones",
            "estado",
            "congreso",
            "senado",
        ]
    ):
        return "Politics"

    if (
        "mercado" in c
        or "markets" in c
        or "bolsa" in c
        or "acciones" in c
        or "bonos" in c
        or "finanzas" in c
        or "trading" in c
    ):
        return "Markets"
    if "empresa" in c or "empresas" in c or "negocio" in c or "negocios" in c or "industria" in c or "corporat" in c:
        return "Business"
    if "econom" in c or "inflacion" in c or "inflación" in c or "pib" in c or "macro" in c:
        return "Economy"

    if any(x in c for x in ["internacional", "internacionales", "mundo", "world", "exterior", "global"]):
        return "World"

    if any(
        x in c
        for x in [
            "sociedad",
            "social",
            "comunidad",
            "local",
            "locales",
            "ciudad",
            "ciudades",
            "interes general",
            "interés general",
            "actualidad",
            "cotidiano",
        ]
    ):
        return "Society"

    if any(x in c for x in ["educacion", "educación", "escuela", "liceo", "universidad", "udelar", "ensenanza", "enseñanza"]):
        return "Education"

    if any(x in c for x in ["salud", "health", "hospital", "medicina", "covid", "dengue"]):
        return "Health"

    if any(x in c for x in ["ciencia", "science", "investigacion", "investigación", "laboratorio", "espacio", "astronomia", "astronomía"]):
        return "Science"

    if any(
        x in c
        for x in [
            "tecnologia",
            "tecnología",
            "technology",
            "tech",
            "ciberseguridad",
            "internet",
            "software",
            "inteligencia artificial",
            "inteligencia",
            "artificial",
            "ia",
            "ai",
        ]
    ):
        return "Technology"

    if any(x in c for x in ["energia", "energía", "petroleo", "petróleo", "gas", "ute", "ancap", "combustible", "renovable", "eolica", "eólica", "solar"]):
        return "Energy"

    if any(
        x in c
        for x in [
            "ambiente",
            "medio ambiente",
            "environment",
            "clima",
            "climate",
            "inundacion",
            "inundación",
            "sequia",
            "sequía",
            "contaminacion",
            "contaminación",
        ]
    ):
        return "Environment"

    if any(
        x in c
        for x in [
            "seguridad",
            "policial",
            "policiales",
            "policia",
            "policía",
            "crimen",
            "judicial",
            "tribunales",
            "narcotrafico",
            "narcotráfico",
            "delito",
            "delitos",
        ]
    ):
        return "Security"

    if any(x in c for x in ["cultura", "culture", "arte", "artes", "cine", "teatro", "musica", "música", "festival", "literatura"]):
        return "Culture"

    if any(x in c for x in ["nacional", "nacionales", "pais", "país", "uruguay", "argentina", "brasil", "paraguay", "bolivia", "mexico", "méxico"]):
        return "Society"

    return None


def _topic_from_source_categories(a: Dict[str, Any]) -> Optional[str]:
    cats = a.get("source_categories") or []
    if not isinstance(cats, list) or not cats:
        return None

    for c in cats:
        try:
            mapped = _map_source_category_to_topic(str(c))
            if mapped:
                return mapped
        except Exception:
            continue

    return None


# ----------------------------
# Shopping / affiliate filter
# ----------------------------
# Some outlets mix affiliate shopping posts (coupons, "X% off on Amazon") into
# their main RSS feeds. They aren't news, so they're dropped at ingestion.
# Primary signal: the outlet's shopping-section URL path. Backup: headline
# phrases that only show up in promo posts (kept narrow to avoid hitting real
# economic news about prices or discounts).
_SHOPPING_PATH_SEGMENTS = {
    "favorito",            # ABC (ES) shopping section
    "descubre-y-compra",   # El Universal (MX) coupons / promo codes
    "escaparate",          # El País (ES)
    "guide-shopping",      # Le Parisien (FR)
    "bons-plans",
    "codigos-descuento",
    "codigo-promocional",
    "cupones",
    "offerte",
    "guia-de-compras",     # G1 (BR) shopping guide
}

_SHOPPING_TITLE_RE = re.compile(
    r"\b(c[oó]digos?\s+(promocional(es)?|de\s+descuento)|cup[oó]n(es)?\s+(de\s+descuento\s+)?\w+.*\b20\d\d\b"
    r"|codice\s+sconto|code\s+promo|cupom\s+de\s+desconto"
    r"|(rebaja(d[oa]s?)?|descuentos?|sconto|r[ée]duction|desconto)\s+(de\s+)?(hasta\s+(un\s+)?)?-?\d{1,2}\s?%\s.*\bamazon"
    r"|\bamazon\b.*-?\d{1,2}\s?%\s*(de\s+descuento|dto|off)"
    r"|\bchollos?\b)",
    re.IGNORECASE,
)


def _is_shopping_promo(link: str, title: str) -> bool:
    try:
        from urllib.parse import urlparse

        segments = {s.lower() for s in urlparse(link).path.split("/") if s}
    except Exception:
        segments = set()
    if segments & _SHOPPING_PATH_SEGMENTS:
        return True
    return bool(_SHOPPING_TITLE_RE.search(title or ""))


# ----------------------------
# Routine forecast filter
# ----------------------------
# G1 (BR) publishes an automatic "Previsão do tempo hoje para <city> (UF)" post
# for dozens of cities every night. They aren't news, crowd real stories off
# Brazil's page and use up translation budget. They live in G1's
# /previsao-do-tempo/ section; real weather news (storm warnings etc.) is
# published under the normal news section and is kept.
_FORECAST_PATH_SEGMENTS = {"previsao-do-tempo"}

_FORECAST_TITLE_RE = re.compile(
    r"^previs[aã]o do tempo (hoje |amanh[aã] )?para .+\([A-Z]{2}\)",
    re.IGNORECASE,
)


def _is_routine_forecast(link: str, title: str) -> bool:
    try:
        from urllib.parse import urlparse

        segments = {s.lower() for s in urlparse(link).path.split("/") if s}
    except Exception:
        segments = set()
    if segments & _FORECAST_PATH_SEGMENTS:
        return True
    return bool(_FORECAST_TITLE_RE.search(title or ""))


# ----------------------------
# Article builder
# ----------------------------
def _build_article(source: Dict[str, Any], entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    link = (entry.get("link") or "").strip()
    title = (entry.get("title") or "").strip()
    if not link or not title:
        return None
    if _is_shopping_promo(link, title) or _is_routine_forecast(link, title):
        return None

    published_dt = _parse_date(entry)
    published_utc = published_dt.isoformat() if published_dt else None

    snippet = ""
    if entry.get("summary"):
        snippet = entry["summary"]
    elif entry.get("description"):
        snippet = entry["description"]
    elif entry.get("content") and isinstance(entry["content"], list) and entry["content"]:
        snippet = entry["content"][0].get("value", "") or ""

    snippet_text = _clean_text_any(snippet, max_chars=700)

    source_categories = _extract_entry_categories(entry)
    source_category_primary = source_categories[0] if source_categories else None

    article: Dict[str, Any] = {
        "title": title,
        "link": link,
        "published": entry.get("published") or entry.get("updated") or (published_dt.isoformat() if published_dt else ""),
        "published_utc": published_utc,
        "source": source["name"],
        "region_key": source.get("region_key"),
        "subdivision_key": source.get("subdivision_key") or source.get("country_key"),
        "country_key": source.get("country_key") or source.get("subdivision_key"),  # compatibility
        "subdivision_code": source.get("subdivision_code") or source.get("country_code"),
        "country_code": source.get("country_code") or source.get("subdivision_code"),  # compatibility
        "subdivision_flag_url": source.get("subdivision_flag_url") or source.get("country_flag_url"),
        "country_flag_url": source.get("country_flag_url") or source.get("subdivision_flag_url"),  # compatibility
        "source_logo": source.get("source_logo"),
        "snippet_text": snippet_text,
        "has_cached_summary": False,
        "source_categories": source_categories,
        "source_category_primary": source_category_primary,
        "lang": get_lang_for_subdivision(source.get("subdivision_key") or source.get("country_key")),
    }

    cached = _get_cached_enrich(link)
    if cached and cached.get("summary_en"):
        article["title_en"] = cached.get("title_en") or ""
        article["summary_en"] = cached.get("summary_en") or ""
        article["ai_category"] = cached.get("ai_category") or ""
        article["has_cached_summary"] = True

    return article


# ----------------------------
# Deduplication
# ----------------------------
_NON_WORD = re.compile(r"[^a-z0-9\s]")


def _norm_title(s: str) -> str:
    s = (s or "").strip().lower()
    s = _NON_WORD.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _day_bucket(published_utc: Optional[str]) -> str:
    if not published_utc:
        return "unknown"
    try:
        dt = datetime.fromisoformat(published_utc)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).date().isoformat()
    except Exception:
        return "unknown"


def _sig(article: Dict[str, Any]) -> str:
    sk = (article.get("subdivision_key") or article.get("country_key") or "").lower() or "x"
    day = _day_bucket(article.get("published_utc"))
    nt = _norm_title(article.get("title") or "")
    raw = f"{sk}|{day}|{nt[:180]}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _quality_score(a: Dict[str, Any]) -> Tuple[int, int, str]:
    has_en = 1 if (a.get("title_en") and a.get("summary_en")) else 0
    has_cached = 1 if a.get("has_cached_summary") else 0
    snip_len = len((a.get("snippet_text") or "").strip())
    has_snip = 1 if snip_len >= 60 else 0
    pu = a.get("published_utc") or ""
    return (has_en * 3 + has_cached * 2 + has_snip, snip_len, pu)


def _dedupe(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    best: Dict[str, Dict[str, Any]] = {}
    counts: Dict[str, int] = {}

    for a in items:
        s = _sig(a)
        counts[s] = counts.get(s, 0) + 1
        if s not in best:
            best[s] = a
            continue
        if _quality_score(a) > _quality_score(best[s]):
            best[s] = a

    out = list(best.values())
    for a in out:
        s = _sig(a)
        c = counts.get(s, 1)
        if c > 1:
            a["duplicates_count"] = c
    return out


# ----------------------------
# Smarter clustering v2
# ----------------------------
_STOPWORDS = set(
    [
        "de", "la", "el", "los", "las", "y", "o", "u", "a", "en", "por", "para", "con", "sin",
        "del", "al", "un", "una", "unos", "unas", "que", "se", "su", "sus", "ya", "como", "más",
        "menos", "también", "pero", "tras", "ante", "sobre", "entre", "desde", "hasta",
        "de", "da", "do", "das", "dos", "e", "ou", "a", "o", "os", "as", "em", "por", "para",
        "com", "sem", "um", "uma", "uns", "umas", "que", "se", "sua", "suas", "seu", "seus",
        "como", "mais", "menos", "tambem", "mas", "entre", "desde", "ate",
        "the", "and", "or", "to", "in", "on", "for", "with", "without", "of", "a", "an", "as",
        "is", "are", "was", "were", "be", "been", "by", "from", "at", "this", "that", "these", "those",
        # Greek, Turkish and Croatian, written the way _norm_for_tokens leaves them
        # (lower case, accents removed). Words of 1-2 letters are already skipped.
        "και", "του", "της", "την", "τον", "των", "τους", "τις", "στο", "στη", "στην", "στον",
        "στα", "στις", "στους", "για", "απο", "που", "ενα", "μια", "ενας", "ειναι", "δεν",
        "μετα", "οτι", "οπως", "αλλα", "οταν", "ακομη", "ακομα", "πως", "οποιος", "οποια",
        "bir", "icin", "ile", "olan", "gibi", "daha", "ama", "sonra", "kadar", "olarak", "her",
        "cok", "veya", "ise", "bu", "kao", "koji", "koja", "koje", "nije", "ali", "kako", "ili",
        "nakon", "prije", "sto", "biti", "bio", "bila", "bilo", "jos", "samo",
    ]
)

# Letters and digits of any alphabet (Latin, Greek, Cyrillic...). The old pattern only
# knew Latin letters, so Greek headlines produced no words at all.
_TOKEN_RE = re.compile(r"[^\W_]+")
_ENTITY_SEQ_RE = re.compile(
    r"\b([A-ZÁÉÍÓÚÜÑÇ][\wÁÉÍÓÚÜÑÇáéíóúüñçãõâêîôûàèìòù\-]+(?:\s+[A-ZÁÉÍÓÚÜÑÇ][\wÁÉÍÓÚÜÑÇáéíóúüñçãõâêîôûàèìòù\-]+){1,4})\b"
)


def _norm_for_tokens(s: str) -> str:
    t = (s or "").strip()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.lower()
    return t


def _tokens_from_text(s: str) -> List[str]:
    t = _norm_for_tokens(s)
    toks = _TOKEN_RE.findall(t)
    out: List[str] = []
    for tok in toks:
        tok = tok.strip().lower()
        if not tok:
            continue
        if len(tok) <= 2:
            continue
        if tok in _STOPWORDS:
            continue
        out.append(tok)
    return out


def _top_keywords(article: Dict[str, Any], max_k: int = 8) -> List[str]:
    raw = " ".join(
        [
            str(article.get("title") or ""),
            str(article.get("snippet_text") or ""),
            str(article.get("title_en") or ""),
            str(article.get("summary_en") or ""),
        ]
    )
    toks = _tokens_from_text(raw)
    if not toks:
        return []

    title_toks = _tokens_from_text(str(article.get("title") or ""))
    counts: Dict[str, float] = {}
    for tok in toks:
        counts[tok] = counts.get(tok, 0.0) + 1.0
    for tok in title_toks:
        counts[tok] = counts.get(tok, 0.0) + 1.5

    for ban in ["hoy", "ayer", "video", "fotos", "foto", "ultimas", "ultimo", "último", "últimas", "ahora", "nuevo", "nueva", "news"]:
        b = _norm_for_tokens(ban)
        counts.pop(b, None)

    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    out = [k for k, _v in ranked[:max_k]]
    return out


def _extract_entities(title: str, max_e: int = 6) -> List[str]:
    s = (title or "").strip()
    if not s:
        return []
    found = _ENTITY_SEQ_RE.findall(s)
    seen = set()
    out: List[str] = []
    for ent in found:
        ent = ent.strip()
        if not ent:
            continue
        key = ent.lower()
        if key in seen:
            continue
        seen.add(key)
        if len(ent) < 4:
            continue
        out.append(ent)
        if len(out) >= max_e:
            break
    return out


def _jaccard(a: List[str], b: List[str]) -> float:
    sa = set(a or [])
    sb = set(b or [])
    if not sa or not sb:
        return 0.0
    inter = len(sa.intersection(sb))
    union = len(sa.union(sb))
    if union <= 0:
        return 0.0
    return float(inter) / float(union)


def _cluster_bucket_key(article: Dict[str, Any]) -> str:
    sk = (article.get("subdivision_key") or article.get("country_key") or "").strip().lower() or "x"
    day = _day_bucket(article.get("published_utc"))
    kws = _top_keywords(article, max_k=6)
    kw_part = "|".join(sorted(kws))[:220]
    raw = f"{sk}|{day}|{kw_part}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _cluster_id_v2(subdivision_key: str, day: str, keywords: List[str], entities: List[str]) -> str:
    sk = (subdivision_key or "x").strip().lower()
    dy = (day or "unknown").strip().lower()
    kw_part = "|".join(sorted(keywords or []))[:240]
    ent_part = "|".join((entities or [])[:2])[:120]
    raw = f"v2|{sk}|{dy}|{kw_part}|{ent_part}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _cluster_confidence(items: List[Dict[str, Any]], rep_keywords: List[str]) -> float:
    if not items:
        return 0.0

    rep = rep_keywords or []
    sims: List[float] = []
    unique_sources = set()
    snip_good = 0

    for it in items:
        unique_sources.add((it.get("source") or "").strip().lower())
        kws = _top_keywords(it, max_k=8)
        sims.append(_jaccard(rep, kws))
        if len((it.get("snippet_text") or "").strip()) >= 60:
            snip_good += 1

    avg_sim = sum(sims) / float(len(sims)) if sims else 0.0
    src_boost = min(0.20, 0.08 * max(0, len(unique_sources) - 1))
    snip_boost = min(0.15, 0.05 * snip_good)

    conf = avg_sim + src_boost + snip_boost
    if conf < 0.0:
        conf = 0.0
    if conf > 1.0:
        conf = 1.0
    return conf


def _cluster_items_v2(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for a in raw:
        bkey = _cluster_bucket_key(a)
        buckets.setdefault(bkey, []).append(a)

    clusters_out: List[Dict[str, Any]] = []
    sim_threshold = _env_float("CLUSTER_SIM_THRESHOLD", 0.62)

    for _bkey, items in buckets.items():
        if not items:
            continue

        for it in items:
            it["_kws"] = _top_keywords(it, max_k=10)

        n = len(items)
        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(x: int, y: int) -> None:
            rx = find(x)
            ry = find(y)
            if rx != ry:
                parent[ry] = rx

        for i in range(n):
            for j in range(i + 1, n):
                si = _jaccard(items[i].get("_kws") or [], items[j].get("_kws") or [])
                if si >= float(sim_threshold):
                    union(i, j)

        groups: Dict[int, List[Dict[str, Any]]] = {}
        for idx in range(n):
            root = find(idx)
            groups.setdefault(root, []).append(items[idx])

        for gitems in groups.values():
            best = gitems[0]
            for it in gitems[1:]:
                if _quality_score(it) > _quality_score(best):
                    best = it
                elif _quality_score(it) == _quality_score(best):
                    if float(it.get("rank_score") or 0.0) > float(best.get("rank_score") or 0.0):
                        best = it

            sk = (best.get("subdivision_key") or best.get("country_key") or "").strip().lower() or "x"
            dy = _day_bucket(best.get("published_utc"))
            rep_keywords = _top_keywords(best, max_k=10)
            rep_entities = _extract_entities(str(best.get("title") or ""), max_e=6)
            cid = _cluster_id_v2(sk, dy, rep_keywords, rep_entities)

            for it in gitems:
                it["cluster_id"] = cid

            seen_sources: Dict[str, Dict[str, Any]] = {}
            for it in gitems:
                sname = (it.get("source") or "").strip() or "Unknown"
                if sname not in seen_sources:
                    seen_sources[sname] = {
                        "source": sname,
                        "link": it.get("link") or "",
                        "published_utc": it.get("published_utc") or "",
                    }
            sources_list = list(seen_sources.values())

            conf = _cluster_confidence(gitems, rep_keywords)

            try:
                _set_cluster_meta(cid, rep_keywords, rep_entities, conf)
            except Exception:
                pass

            best_out = dict(best)
            best_out["cluster_id"] = cid
            best_out["cluster_confidence"] = conf
            best_out["cluster_keywords"] = rep_keywords
            best_out["cluster_entities"] = rep_entities

            best_out = _strip_internal_fields(best_out)

            clusters_out.append(
                {
                    "cluster_id": cid,
                    "topic": best.get("topic") or "General",
                    "duplicates_count": len(gitems),
                    "sources_count": len(sources_list),
                    "sources": sources_list,
                    "best_item": best_out,
                    "cluster_confidence": conf,
                    "cluster_keywords": rep_keywords,
                    "cluster_entities": rep_entities,
                }
            )

    _release_memory()
    return clusters_out


# ----------------------------
# Topic labeling v5
# ----------------------------
GENERAL_LABEL = "General"
MIN_SCORE = 4.0
MIN_MARGIN = 1.25
STRONG_WIN_SCORE = 8.5
SPORTS_MIN_SCORE = 6.0
SPORTS_REQUIRE_ANCHOR = True
_SCORE_PATTERN = re.compile(r"\b\d{1,2}\s*[-–:]\s*\d{1,2}\b")

CATEGORY_RULES: Dict[str, Dict[str, Dict[str, float]]] = {
    "Politics": {
        "strong": {
            "presidente": 4.0,
            "gobierno": 3.5,
            "parlamento": 3.5,
            "senado": 3.5,
            "diputados": 3.5,
            "ministerio": 3.0,
            "elecciones": 4.0,
            "plebiscito": 4.0,
            "referendum": 4.0,
            "decreto": 3.0,
            "oposicion": 2.5,
            "fiscalia": 3.0,
            "corte": 2.5,
            "tribunal": 2.5,
            "justicia": 2.5,
        },
        "keywords": {
            "partido": 1.5,
            "campana": 1.5,
            "coalicion": 1.5,
            "intendente": 1.5,
            "alcalde": 1.5,
            "canciller": 1.5,
            "ley": 1.5,
            "proyecto": 1.0,
            "plenario": 1.5,
            "comision": 1.0,
            "diputado": 1.5,
            "senador": 1.5,
        },
        "negative": {},
    },
    "Economy": {
        "strong": {
            "inflacion": 4.0,
            "pib": 3.5,
            "recesion": 4.0,
            "tasa de interes": 4.0,
            "banco central": 4.0,
            "deuda": 3.0,
            "fmi": 3.5,
            "imf": 3.5,
            "desempleo": 3.5,
        },
        "keywords": {
            "crecimiento": 2.0,
            "exportaciones": 2.0,
            "importaciones": 2.0,
            "salarios": 2.0,
            "empleo": 2.0,
            "impuestos": 2.0,
            "arancel": 1.5,
            "dolar": 1.5,
            "usd": 1.0,
            "peso": 1.0,
            "real": 1.0,
            "costo de vida": 2.5,
            "ipc": 2.5,
            "tarifas": 2.0,
        },
        "negative": {},
    },
    "Business": {
        "strong": {
            "empresa": 3.0,
            "inversion": 3.0,
            "inversiones": 3.0,
            "fusion": 3.5,
            "fusiones": 3.5,
            "adquisicion": 3.5,
            "ganancias": 3.0,
            "resultados": 2.5,
            "restructuracion": 3.0,
            "ipo": 3.5,
        },
        "keywords": {
            "accionistas": 2.0,
            "startup": 2.0,
            "fintech": 2.5,
            "banco": 1.0,
            "industria": 1.5,
            "planta": 1.5,
            "empleador": 1.5,
            "contrato": 1.2,
        },
        "negative": {},
    },
    "Markets": {
        "strong": {
            "bolsa": 4.0,
            "acciones": 3.0,
            "bonos": 3.0,
            "wall street": 4.0,
            "nasdaq": 4.0,
            "dow jones": 4.0,
            "sp 500": 4.0,
            "s&p 500": 4.0,
            "tipo de cambio": 4.0,
        },
        "keywords": {
            "mercados": 2.0,
            "riesgo pais": 3.5,
            "dolar blue": 3.0,
            "cotizacion": 2.0,
            "cotización": 2.0,
            "bitcoin": 2.5,
            "btc": 1.5,
            "ethereum": 2.0,
            "etf": 2.0,
        },
        "negative": {},
    },
    "World": {
        "strong": {
            "onu": 3.0,
            "guerra": 3.5,
            "conflicto": 3.0,
            "ucrania": 4.0,
            "israel": 4.0,
            "gaza": 4.0,
            "china": 3.0,
            "eeuu": 3.0,
            "estados unidos": 3.0,
            "union europea": 3.0,
            "otan": 3.5,
        },
        "keywords": {
            "diplomacia": 2.0,
            "cumbre": 2.0,
            "sanciones": 2.0,
            "embajada": 2.0,
            "consulado": 2.0,
        },
        "negative": {},
    },
    "Society": {
        "strong": {
            "policia": 3.5,
            "policía": 3.5,
            "crimen": 3.5,
            "homicidio": 4.0,
            "asesinato": 4.0,
            "violencia": 3.0,
            "accidente": 3.0,
            "incendio": 3.0,
            "bomberos": 3.0,
            "tragedia": 3.0,
            "transito": 2.5,
            "tránsito": 2.5,
        },
        "keywords": {
            "barrio": 1.5,
            "vecinos": 1.5,
            "protesta": 2.0,
            "manifestacion": 2.0,
            "manifestación": 2.0,
            "sindicato": 2.0,
            "paro": 2.0,
            "huelga": 2.0,
            "educacion": 1.0,
            "educación": 1.0,
        },
        "negative": {},
    },
    "Education": {
        "strong": {
            "escuela": 3.5,
            "liceo": 3.5,
            "universidad": 3.5,
            "udelar": 3.5,
            "docentes": 3.0,
            "clases": 2.5,
            "inscripciones": 3.0,
        },
        "keywords": {
            "alumnos": 2.0,
            "estudiantes": 2.0,
            "facultad": 2.0,
            "beca": 2.0,
            "examen": 2.0,
        },
        "negative": {},
    },
    "Health": {
        "strong": {
            "vacuna": 4.0,
            "dengue": 4.0,
            "brote": 3.5,
            "outbreak": 3.5,
            "virus": 3.0,
            "epidemia": 3.0,
            "hospital": 3.0,
            "covid": 3.5,
            "gripe": 3.0,
        },
        "keywords": {
            "salud": 2.0,
            "medicos": 2.0,
            "médicos": 2.0,
            "pacientes": 2.0,
            "tratamiento": 2.0,
            "clinica": 2.0,
            "clínica": 2.0,
        },
        "negative": {},
    },
    "Science": {
        "strong": {
            "investigacion": 3.5,
            "investigación": 3.5,
            "cientific": 3.0,
            "ciencia": 3.0,
            "estudio": 2.5,
            "laboratorio": 3.0,
        },
        "keywords": {
            "astronomia": 3.0,
            "astronomía": 3.0,
            "espacio": 2.0,
            "nasa": 3.0,
            "descubrimiento": 3.0,
        },
        "negative": {},
    },
    "Technology": {
        "strong": {
            "inteligencia artificial": 4.0,
            "ciberseguridad": 4.0,
            "data breach": 4.0,
            "hackeo": 3.5,
            "software": 2.5,
            "cloud": 2.5,
        },
        "keywords": {
            "ia": 2.0,
            "ai": 2.0,
            "datos": 1.5,
            "algoritmo": 2.0,
            "plataforma": 1.5,
            "chip": 2.0,
            "robot": 2.0,
            "app": 2.0,
        },
        "negative": {},
    },
    "Energy": {
        "strong": {
            "petroleo": 4.0,
            "petróleo": 4.0,
            "gas": 3.0,
            "energia": 3.0,
            "energía": 3.0,
            "combustible": 3.0,
            "ute": 3.5,
            "ancap": 3.5,
        },
        "keywords": {
            "renovable": 2.5,
            "eolica": 2.5,
            "eólica": 2.5,
            "solar": 2.0,
            "tarifa": 2.0,
        },
        "negative": {},
    },
    "Environment": {
        "strong": {
            "clima": 3.0,
            "sequía": 4.0,
            "sequia": 4.0,
            "inundacion": 4.0,
            "inundación": 4.0,
            "incendios forestales": 4.0,
            "contaminacion": 3.5,
            "contaminación": 3.5,
        },
        "keywords": {
            "medio ambiente": 3.0,
            "fauna": 2.5,
            "bosque": 2.5,
            "rio": 1.5,
            "río": 1.5,
            "agua": 1.5,
        },
        "negative": {},
    },
    "Security": {
        "strong": {
            "narcotrafico": 4.0,
            "narcotráfico": 4.0,
            "trafico de drogas": 4.0,
            "tráfico de drogas": 4.0,
            "contrabando": 3.5,
            "operativo": 3.0,
            "allanamiento": 3.5,
            "detenido": 3.0,
        },
        "keywords": {
            "seguridad": 2.0,
            "guardia": 2.0,
            "carcel": 3.0,
            "cárcel": 3.0,
            "penitenciaria": 3.0,
            "penitenciaría": 3.0,
        },
        "negative": {},
    },
    "Culture": {
        "strong": {
            "cine": 3.0,
            "musica": 3.0,
            "música": 3.0,
            "teatro": 3.0,
            "festival": 3.0,
            "literatura": 3.0,
            "arte": 2.5,
        },
        "keywords": {
            "museo": 2.0,
            "exposicion": 2.0,
            "exposición": 2.0,
            "concierto": 2.5,
            "tv": 1.5,
            "pelicula": 2.0,
            "película": 2.0,
        },
        "negative": {},
    },
    "Sports": {
        "strong": {
            "futbol": 4.0,
            "futebol": 4.0,
            "basquet": 3.5,
            "basket": 3.5,
            "baloncesto": 3.5,
            "tenis": 3.0,
            "rugby": 3.0,
            "golf": 3.0,
            "nba": 4.0,
            "nfl": 4.0,
            "mlb": 4.0,
            "nhl": 4.0,
            "copa libertadores": 5.0,
            "sudamericana": 4.0,
            "eliminatorias": 4.0,
            "gran premio": 3.5,
            "formula 1": 4.0,
            "motogp": 4.0,
            "penarol": 3.5,
            "peñarol": 3.5,
            "nacional": 1.0,
        },
        "keywords": {
            "partido": 1.0,
            "liga": 1.0,
            "copa": 1.0,
            "torneo": 1.0,
            "campeonato": 1.5,
            "seleccion": 2.0,
            "selecao": 2.0,
            "gol": 2.0,
            "entrenador": 2.0,
            "jugador": 2.0,
            "fixture": 2.5,
            "referee": 2.0,
            "coach": 2.0,
            "player": 2.0,
        },
        "negative": {
            "parlamento": 2.0,
            "senado": 2.0,
            "diputados": 2.0,
            "ministerio": 2.0,
            "banco central": 2.0,
            "inflacion": 2.0,
            "decreto": 2.0,
            "impuestos": 2.0,
            "fiscalia": 2.0,
            "justicia": 2.0,
        },
    },
}

SPORTS_ANCHORS = [
    "futbol", "futebol", "basquet", "basket", "baloncesto", "tenis", "rugby", "golf",
    "nba", "nfl", "mlb", "nhl", "formula 1", "motogp", "copa libertadores", "sudamericana",
    "eliminatorias", "gol", "entrenador", "jugador", "fixture", "penarol", "peñarol",
    "boca", "river", "flamengo", "gremio", "grêmio", "palmeiras",
]

NON_SPORTS_DOMINATORS = [
    "presidente", "gobierno", "parlamento", "senado", "diputados", "ministerio",
    "banco central", "inflacion", "pib", "deuda", "impuestos", "decreto", "fiscalia", "justicia",
]


def _norm_text_for_topic(text: str) -> str:
    if not text:
        return ""
    t = text.lower().strip()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"\s+", " ", t)
    return t


def _count_phrase_hits(text: str, phrase: str) -> int:
    if not phrase:
        return 0
    if " " in phrase:
        return 1 if phrase in text else 0
    return len(re.findall(rf"\b{re.escape(phrase)}\b", text))


def _score_category(text: str, rules: Dict[str, Dict[str, float]]) -> Tuple[float, List[str]]:
    score = 0.0
    matched: List[str] = []

    for phrase, w in (rules.get("strong") or {}).items():
        hits = _count_phrase_hits(text, phrase)
        if hits:
            score += w * hits
            matched.append(f"+{phrase}")

    for phrase, w in (rules.get("keywords") or {}).items():
        hits = _count_phrase_hits(text, phrase)
        if hits:
            score += w * hits
            matched.append(f"+{phrase}")

    for phrase, pen in (rules.get("negative") or {}).items():
        hits = _count_phrase_hits(text, phrase)
        if hits:
            score -= abs(pen) * hits
            matched.append(f"-{phrase}")

    distinct_positive = len([m for m in matched if m.startswith("+")])
    if distinct_positive >= 3:
        score += 1.0
    elif distinct_positive == 2:
        score += 0.5

    return score, matched


def _topic_label(a: Dict[str, Any]) -> str:
    # Prefer AI-assigned category (from enrichment) over source categories
    ai_cat = (a.get("ai_category") or "").strip()
    if ai_cat and ai_cat != "General":
        if _env_bool("TOPIC_DEBUG", default=False):
            a["_topic_debug"] = {
                "method": "ai_category",
                "ai_category": ai_cat,
            }
        return ai_cat

    source_topic = _topic_from_source_categories(a)
    if source_topic:
        if _env_bool("TOPIC_DEBUG", default=False):
            a["_topic_debug"] = {
                "method": "source_category",
                "source_categories": a.get("source_categories") or [],
                "picked": source_topic,
            }
        return source_topic

    raw = " ".join(
        [
            str(a.get("title_en") or ""),
            str(a.get("summary_en") or ""),
            str(a.get("title") or ""),
            str(a.get("snippet_text") or ""),
        ]
    )
    text = _norm_text_for_topic(raw)
    if not text:
        return GENERAL_LABEL

    scores: Dict[str, float] = {}
    debug_hits: Dict[str, List[str]] = {}

    for label, rules in CATEGORY_RULES.items():
        s, matched = _score_category(text, rules)
        scores[label] = s
        debug_hits[label] = matched

    if "Sports" in scores:
        sports_score = scores.get("Sports") or 0.0
        has_anchor = any(anchor in text for anchor in SPORTS_ANCHORS) or bool(_SCORE_PATTERN.search(text))
        dominators_hit = sum(1 for d in NON_SPORTS_DOMINATORS if d in text)

        if SPORTS_REQUIRE_ANCHOR and not has_anchor:
            scores["Sports"] = -999.0
        else:
            if dominators_hit >= 2 and sports_score < (SPORTS_MIN_SCORE + 3.0):
                scores["Sports"] = -999.0
            elif sports_score < SPORTS_MIN_SCORE:
                scores["Sports"] = -999.0

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_label, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else -999.0

    if _env_bool("TOPIC_DEBUG", default=False):
        a["_topic_debug"] = {
            "method": "scoring_fallback",
            "best": {"label": best_label, "score": best_score},
            "second_score": second_score,
            "scores": scores,
            "hits": debug_hits,
        }

    if best_score < MIN_SCORE:
        return GENERAL_LABEL

    if (best_score - second_score) < MIN_MARGIN and best_score < STRONG_WIN_SCORE:
        return GENERAL_LABEL

    return best_label


# ----------------------------
# Ranking v2
# ----------------------------
def _rank_weights() -> Dict[str, float]:
    return {
        "recency_weight": _env_float("RANK_RECENCY_W", 5.0),
        "recency_tau_hours": _env_float("RANK_RECENCY_TAU_H", 10.0),
        "duplicates_weight": _env_float("RANK_DUP_W", 0.8),
        "snippet_weight": _env_float("RANK_SNIP_W", 0.8),
        "cached_weight": _env_float("RANK_CACHED_W", 0.5),
        "mercopress_boost": _env_float("RANK_MP_BOOST", 0.6),
    }


def _rank_score_and_factors(a: Dict[str, Any]) -> Tuple[float, Dict[str, Any]]:
    now = datetime.now(timezone.utc)

    pu = a.get("published_utc") or ""
    if pu:
        try:
            dt = datetime.fromisoformat(pu)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_hours = max(0.0, (now - dt.astimezone(timezone.utc)).total_seconds() / 3600.0)
        except Exception:
            age_hours = 6.0
    else:
        age_hours = 6.0

    w = _rank_weights()

    tau = max(1e-6, float(w["recency_tau_hours"]))
    recency_raw = math.exp(-age_hours / tau)
    recency_term = recency_raw * float(w["recency_weight"])

    dup = int(a.get("duplicates_count") or 1)
    dup_raw = math.log1p(max(1, dup))
    dup_term = dup_raw * float(w["duplicates_weight"])

    snip_len = len((a.get("snippet_text") or "").strip())
    snip_raw = min(1.0, snip_len / 220.0)
    snip_term = snip_raw * float(w["snippet_weight"])

    has_cached = 1.0 if a.get("has_cached_summary") else 0.0
    cached_term = has_cached * float(w["cached_weight"])

    subdivision_key = (a.get("subdivision_key") or a.get("country_key") or "").lower()
    is_mercopress = subdivision_key == "mp"
    mp_term = float(w["mercopress_boost"]) if is_mercopress else 0.0

    score = float(recency_term + dup_term + snip_term + cached_term + mp_term)

    factors: Dict[str, Any] = {
        "age_hours": round(float(age_hours), 3),
        "recency_raw": round(float(recency_raw), 6),
        "recency_term": round(float(recency_term), 6),
        "dup_count": int(dup),
        "dup_raw": round(float(dup_raw), 6),
        "dup_term": round(float(dup_term), 6),
        "snippet_len": int(snip_len),
        "snippet_raw": round(float(snip_raw), 6),
        "snippet_term": round(float(snip_term), 6),
        "has_cached_summary": bool(a.get("has_cached_summary")),
        "cached_term": round(float(cached_term), 6),
        "is_mercopress": bool(is_mercopress),
        "mp_term": round(float(mp_term), 6),
        "weights": {
            "recency_weight": w["recency_weight"],
            "recency_tau_hours": w["recency_tau_hours"],
            "duplicates_weight": w["duplicates_weight"],
            "snippet_weight": w["snippet_weight"],
            "cached_weight": w["cached_weight"],
            "mercopress_boost": w["mercopress_boost"],
        },
    }

    return score, factors


def _cluster_rank_weights() -> Dict[str, float]:
    return {
        "recency_weight": _env_float("CLUSTER_RANK_RECENCY_W", 4.6),
        "recency_tau_hours": _env_float("CLUSTER_RANK_RECENCY_TAU_H", 14.0),
        "duplicates_weight": _env_float("CLUSTER_RANK_DUP_W", 1.65),
        "sources_weight": _env_float("CLUSTER_RANK_SOURCES_W", 1.05),
        "confidence_weight": _env_float("CLUSTER_RANK_CONF_W", 2.2),
        "snippet_weight": _env_float("CLUSTER_RANK_SNIP_W", 0.45),
        "cached_weight": _env_float("CLUSTER_RANK_CACHED_W", 0.35),
        "mercopress_penalty_all": _env_float("CLUSTER_RANK_MP_PENALTY_ALL", 0.35),
        "mercopress_boost_mp": _env_float("CLUSTER_RANK_MP_BOOST_MP", 0.35),
    }


def _cluster_rank_score_and_factors(cobj: Dict[str, Any], subdivision_context: str) -> Tuple[float, Dict[str, Any]]:
    best = cobj.get("best_item") or {}
    now = datetime.now(timezone.utc)

    pu = (best.get("published_utc") or "").strip()
    dt = _parse_iso_utc(pu)
    if dt is None:
        age_hours = 6.0
    else:
        age_hours = max(0.0, (now - dt).total_seconds() / 3600.0)

    w = _cluster_rank_weights()

    tau = max(1e-6, float(w["recency_tau_hours"]))
    recency_raw = math.exp(-age_hours / tau)
    recency_term = recency_raw * float(w["recency_weight"])

    dup_count = max(1, int(cobj.get("duplicates_count") or 1))
    dup_raw = math.log1p(float(dup_count))
    dup_term = dup_raw * float(w["duplicates_weight"])

    sources_count = max(1, int(cobj.get("sources_count") or 1))
    sources_raw = math.log1p(float(sources_count))
    sources_term = sources_raw * float(w["sources_weight"])

    confidence = float(cobj.get("cluster_confidence") or 0.0)
    if confidence < 0.0:
        confidence = 0.0
    if confidence > 1.0:
        confidence = 1.0
    confidence_term = confidence * float(w["confidence_weight"])

    snip_len = len((best.get("snippet_text") or "").strip())
    snip_raw = min(1.0, snip_len / 220.0)
    snip_term = snip_raw * float(w["snippet_weight"])

    has_cached = 1.0 if best.get("has_cached_summary") else 0.0
    cached_term = has_cached * float(w["cached_weight"])

    subdivision_context_norm = (subdivision_context or "").strip().lower()
    is_mercopress = (best.get("subdivision_key") or best.get("country_key") or "").strip().lower() == "mp"

    mp_term = 0.0
    if is_mercopress and subdivision_context_norm == "all":
        mp_term = -abs(float(w["mercopress_penalty_all"]))
    elif is_mercopress and subdivision_context_norm == "mp":
        mp_term = abs(float(w["mercopress_boost_mp"]))

    score = float(
        recency_term
        + dup_term
        + sources_term
        + confidence_term
        + snip_term
        + cached_term
        + mp_term
    )

    factors: Dict[str, Any] = {
        "age_hours": round(float(age_hours), 3),
        "recency_raw": round(float(recency_raw), 6),
        "recency_term": round(float(recency_term), 6),
        "duplicates_count": int(dup_count),
        "duplicates_raw": round(float(dup_raw), 6),
        "duplicates_term": round(float(dup_term), 6),
        "sources_count": int(sources_count),
        "sources_raw": round(float(sources_raw), 6),
        "sources_term": round(float(sources_term), 6),
        "cluster_confidence": round(float(confidence), 6),
        "confidence_term": round(float(confidence_term), 6),
        "snippet_len": int(snip_len),
        "snippet_raw": round(float(snip_raw), 6),
        "snippet_term": round(float(snip_term), 6),
        "has_cached_summary": bool(best.get("has_cached_summary")),
        "cached_term": round(float(cached_term), 6),
        "is_mercopress": bool(is_mercopress),
        "subdivision_context": subdivision_context_norm,
        "country_context": subdivision_context_norm,  # compatibility
        "mp_term": round(float(mp_term), 6),
        "weights": {
            "recency_weight": w["recency_weight"],
            "recency_tau_hours": w["recency_tau_hours"],
            "duplicates_weight": w["duplicates_weight"],
            "sources_weight": w["sources_weight"],
            "confidence_weight": w["confidence_weight"],
            "snippet_weight": w["snippet_weight"],
            "cached_weight": w["cached_weight"],
            "mercopress_penalty_all": w["mercopress_penalty_all"],
            "mercopress_boost_mp": w["mercopress_boost_mp"],
        },
    }

    return score, factors


# ----------------------------
# OpenAI client
# ----------------------------
# AI Client (OpenAI legacy or Venice AI)
# ----------------------------
def _get_ai_client(base_url: Optional[str] = None, api_key: Optional[str] = None):
    """Get an OpenAI-compatible client. Defaults to Venice if USE_VENICE is set."""
    try:
        from openai import OpenAI  # type: ignore
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OpenAI package not installed in backend venv: {e}")

    # Venice mode: read from env
    use_venice = (os.getenv("USE_VENICE") or "").strip().lower() in ("1", "true", "yes")
    if base_url is None and api_key is None and use_venice:
        base_url = (os.getenv("VENICE_BASE_URL") or "https://api.venice.ai/api/v1").strip()
        api_key = (os.getenv("VENICE_API_KEY") or "").strip()
        if not api_key:
            raise HTTPException(status_code=500, detail="VENICE_API_KEY not set in backend environment.")
        return OpenAI(base_url=base_url, api_key=api_key)

    # Fallback to OpenAI
    if base_url is None:
        api_key = (api_key or os.getenv("GRAEME_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
        if not api_key:
            raise HTTPException(status_code=500, detail="GRAEME_OPENAI_API_KEY / OPENAI_API_KEY not set in backend environment.")
        return OpenAI(api_key=api_key)

    return OpenAI(base_url=base_url, api_key=api_key)


# Legacy alias for backward compat
def _get_openai_client(base_url: Optional[str] = None, api_key: Optional[str] = None):
    """Backwards-compatible wrapper: returns Venice if enabled, else OpenAI."""
    return _get_ai_client(base_url=base_url, api_key=api_key)


# ----------------------------
# Headline translation
# ----------------------------
# Claude (Anthropic API) translates when ANTHROPIC_API_KEY is set; otherwise the
# old Venice/OpenAI path above is used, so deploying without the key changes nothing.
# Claude Haiku 5.5 was chosen in a backtest on 176 real headlines in 8 languages
# (Nov 2026): better than Venice and about $12/month at ~3,100 headlines a day.
CLAUDE_TRANSLATE_MODEL_DEFAULT = "claude-haiku-5-5"

_anthropic_client = None
_anthropic_client_lock = threading.Lock()
_translator_stats_lock = threading.Lock()
_translator_stats: Dict[str, Any] = {
    "since_utc": None, "calls": 0, "failed_calls": 0, "headlines": 0,
    "input_tokens": 0, "output_tokens": 0, "last_error": None, "last_error_utc": None,
}


def _translate_provider() -> str:
    return "claude" if (os.getenv("ANTHROPIC_API_KEY") or "").strip() else "legacy"


def _get_anthropic_client():
    global _anthropic_client
    with _anthropic_client_lock:
        if _anthropic_client is None:
            import anthropic  # type: ignore

            _anthropic_client = anthropic.Anthropic(
                api_key=(os.getenv("ANTHROPIC_API_KEY") or "").strip(),
                timeout=90.0,
                max_retries=2,  # retries 429/5xx/overloaded with backoff
            )
        return _anthropic_client


def _translator_note(ok: bool, headlines: int = 0, usage: Any = None, error: Optional[str] = None) -> None:
    with _translator_stats_lock:
        s = _translator_stats
        if not s["since_utc"]:
            s["since_utc"] = _now_utc_iso()
        s["calls"] += 1
        if ok:
            s["headlines"] += headlines
        else:
            s["failed_calls"] += 1
            s["last_error"] = (error or "")[:300]
            s["last_error_utc"] = _now_utc_iso()
        if usage is not None:
            s["input_tokens"] += int(getattr(usage, "input_tokens", 0) or 0)
            s["output_tokens"] += int(getattr(usage, "output_tokens", 0) or 0)


def _translator_status() -> Dict[str, Any]:
    provider = _translate_provider()
    with _translator_stats_lock:
        out = dict(_translator_stats)
    out["provider"] = provider
    out["model"] = (
        (os.getenv("CLAUDE_TRANSLATE_MODEL") or CLAUDE_TRANSLATE_MODEL_DEFAULT).strip()
        if provider == "claude"
        else (os.getenv("DEFAULT_VENICE_MODEL") or os.getenv("OPENAI_MODEL") or "").strip()
    )
    return out


def _translate_system_prompt(categories: List[str]) -> str:
    return (
        "You translate news headlines into English, write a short English summary, "
        "and classify each article into exactly one category.\n"
        "Return STRICT JSON only.\n"
        "Output shape:\n"
        '{ "items": [ {"id": "...", "title_en": "...", "summary_en": "...", "category": "..."}, ... ] }\n'
        "Rules:\n"
        "- Return one entry per input item, with the item's id copied exactly.\n"
        "- title_en: natural English headline.\n"
        "- summary_en: 1–2 sentences, neutral, based ONLY on provided title + snippet. "
        "Write it as a news brief about the story itself. Never mention the snippet, the excerpt, "
        "the headline or the source text, and never comment on what they leave out.\n"
        "- If the snippet adds nothing beyond the title: one plain sentence restating the main fact.\n"
        "- If the piece is satire, humour, an opinion column or a reader's letter, say so in the summary "
        "(e.g. 'A satirical column imagines...', 'An opinion piece argues...').\n"
        f"- category: exactly one of: {', '.join(categories)}\n"
        "- Choose category based on actual article content, NOT the source's own label.\n"
        "- No HTML, no markdown, no backticks.\n"
    )


def _translate_headlines(items: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Translate one batch of headlines.

    items: dicts with link, source, title, snippet (snippet already cleaned).
    Returns one dict per input item, in the same order, with title_en,
    summary_en and category ("" where the model gave nothing or an unknown
    category). Raises on an API or parsing failure.

    Each headline is sent with a short id ("1", "2", ...) and matched back by
    that id, not by its web address, which models sometimes alter.
    """
    from ai import VALID_CATEGORIES

    if not items:
        return []
    payload = [
        {
            "id": str(n),
            "link": (it.get("link") or "").strip(),
            "source": (it.get("source") or "").strip(),
            "title": (it.get("title") or "").strip(),
            "snippet": (it.get("snippet") or "").strip(),
        }
        for n, it in enumerate(items, start=1)
    ]
    system = _translate_system_prompt(VALID_CATEGORIES)

    if _translate_provider() == "claude":
        model = (os.getenv("CLAUDE_TRANSLATE_MODEL") or CLAUDE_TRANSLATE_MODEL_DEFAULT).strip()
        effort = (os.getenv("CLAUDE_TRANSLATE_EFFORT") or "low").strip()
        schema = {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "title_en": {"type": "string"},
                            "summary_en": {"type": "string"},
                            "category": {"type": "string", "enum": list(VALID_CATEGORIES)},
                        },
                        "required": ["id", "title_en", "summary_en", "category"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["items"],
            "additionalProperties": False,
        }
        usage = None
        try:
            resp = _get_anthropic_client().messages.create(
                model=model,
                max_tokens=8000,
                system=system,
                messages=[{"role": "user", "content": json.dumps({"items": payload}, ensure_ascii=False)}],
                thinking={"type": "adaptive"},
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
            usage = getattr(resp, "usage", None)
            if resp.stop_reason not in ("end_turn", "stop_sequence"):
                raise RuntimeError(f"Claude stopped early ({resp.stop_reason})")
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            data = json.loads(text)
        except Exception as e:
            _translator_note(False, usage=usage, error=f"{type(e).__name__}: {e}")
            raise
    else:
        client = _get_openai_client()
        use_venice = (os.getenv("USE_VENICE") or "").strip().lower() in ("1", "true", "yes")
        if use_venice:
            model = (os.getenv("DEFAULT_VENICE_MODEL") or "mistral-small-3-2-24b-instruct").strip()
        else:
            model = (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip()
        usage = None
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps({"items": payload})},
                ],
                response_format={"type": "json_object"},
            )
            data = json.loads((resp.choices[0].message.content or "").strip())
        except Exception as e:
            _translator_note(False, error=f"{type(e).__name__}: {e}")
            raise

    valid_lower = {c.lower(): c for c in VALID_CATEGORIES}
    by_id: Dict[str, Dict[str, Any]] = {}
    by_link: Dict[str, Dict[str, Any]] = {}
    for obj in (data.get("items") or []) if isinstance(data, dict) else []:
        if not isinstance(obj, dict):
            continue
        oid = str(obj.get("id") or "").strip()
        if oid and oid not in by_id:
            by_id[oid] = obj
        olink = str(obj.get("link") or "").strip()
        if olink and olink not in by_link:
            by_link[olink] = obj

    out: List[Dict[str, str]] = []
    done = 0
    for p in payload:
        obj = by_id.get(p["id"]) or by_link.get(p["link"]) or {}
        title_en = str(obj.get("title_en") or "").strip()
        summary_en = _clean_summary(str(obj.get("summary_en") or ""))
        category = valid_lower.get(str(obj.get("category") or "").strip().lower(), "")
        if title_en and summary_en:
            done += 1
        out.append({"title_en": title_en, "summary_en": summary_en, "category": category})
    _translator_note(True, headlines=done, usage=usage)
    return out


# ----------------------------
# API Models
# ----------------------------
class EnrichItem(BaseModel):
    title: str
    link: str
    source: str
    snippet: str = ""
    cluster_id: Optional[str] = None


class EnrichRequest(BaseModel):
    items: List[EnrichItem] = Field(default_factory=list)


# ----------------------------
# Routes
# ----------------------------
@app.get("/")
def read_root():
    return {"message": "News Aggregator API is running"}


@app.get("/healthz")
def healthz():
    cached_translations = None
    try:
        with _db() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM enrich_cache").fetchone()
            cached_translations = int(row["n"]) if row else 0
        db_ok = True
    except Exception:
        db_ok = False

    return {
        "ok": True,
        "service": "news-aggregator-backend",
        "utc": _now_utc_iso(),
        "db_ok": db_ok,
        # Lets the daily report confirm translations are kept across deploys.
        "cache_persistent": DB_PATH != _DEFAULT_DB_PATH,
        "cached_translations": cached_translations,
        # True once freed memory is being handed back to the OS (Linux only).
        "memory_trim": _malloc_trim is not None,
    }


@app.get("/regions")
def get_regions():
    regions = []
    for key, meta in REGIONS.items():
        source_count = sum(1 for s in SOURCES if (s.get("region_key") or "").lower() == key)
        subdivisions_meta = _region_subdivision_meta(key)
        regions.append(
            {
                "key": meta["key"],
                "name": meta["name"],
                "status": meta["status"],
                "subdivision_label": meta.get("subdivision_label") or "Subdivision",
                "default_subdivision": meta.get("default_subdivision") or meta.get("default_country"),
                "default_country": meta.get("default_country") or meta.get("default_subdivision"),  # compatibility
                "subdivisions_count": len(subdivisions_meta),
                "countries_count": len(subdivisions_meta),  # compatibility
                "source_count": source_count,
            }
        )
    return {"regions": regions}


@app.get("/subdivisions")
def get_subdivisions(region: str = DEFAULT_REGION_KEY):
    r = _normalize_region(region)
    meta = _region_subdivision_meta(r)

    counts: Dict[str, int] = {k: 0 for k in meta.keys()}
    for s in SOURCES:
        sk_region = (s.get("region_key") or "").lower()
        if sk_region != r:
            continue
        sk = (s.get("subdivision_key") or s.get("country_key") or "").lower()
        if sk in counts:
            counts[sk] += 1

    subdivisions = []
    for key, info in meta.items():
        entry: Dict[str, Any] = {
            "key": key,
            "code": info["code"],
            "name": info["name"],
            "flag_url": info["flag_url"],
            "source_count": counts.get(key, 0),
        }
        if info.get("status"):
            entry["status"] = info["status"]
        subdivisions.append(entry)

    # Sort subdivisions alphabetically by name ("All …" entries stay at top)
    subdivisions.sort(key=lambda s: ("" if s["name"].startswith("All ") else s["name"]))

    return {
        "region": r,
        "subdivision_label": _region_subdivision_label(r),
        "default_subdivision": _default_subdivision_for_region(r),
        "subdivisions": subdivisions,
    }


@app.get("/countries")
def get_countries(region: str = DEFAULT_REGION_KEY):
    # Backward-compatible endpoint backed by canonical subdivisions
    r = _normalize_region(region)
    meta = _region_subdivision_meta(r)

    counts: Dict[str, int] = {k: 0 for k in meta.keys()}
    for s in SOURCES:
        sk_region = (s.get("region_key") or "").lower()
        if sk_region != r:
            continue
        ck = (s.get("subdivision_key") or s.get("country_key") or "").lower()
        if ck in counts:
            counts[ck] += 1

    countries = []
    for key, info in meta.items():
        countries.append(
            {
                "key": key,
                "code": info["code"],
                "name": info["name"],
                "flag_url": info["flag_url"],
                "source_count": counts.get(key, 0),
            }
        )

    return {
        "region": r,
        "subdivision_label": _region_subdivision_label(r),
        "default_subdivision": _default_subdivision_for_region(r),
        "countries": countries,
    }


@app.get("/debug-sources")
def debug_sources(request: Request, region: Optional[str] = None):
    # Fetches every feed on demand, so it's not public: needs the backend key,
    # or DEBUG_ENDPOINTS_ENABLED=1 (e.g. for local dev).
    if not (_has_backend_key(request) or _env_bool("DEBUG_ENDPOINTS_ENABLED", default=False)):
        raise HTTPException(status_code=404, detail="Not Found")

    normalized_region = None
    if region is not None and region.strip():
        normalized_region = _normalize_region(region)

    out = []
    for s in SOURCES:
        s_region = (s.get("region_key") or "").lower()
        if normalized_region and s_region != normalized_region:
            continue

        try:
            feed = _fetch_feed(s["feed_url"])
            entries_found = len(feed.entries or [])
            bozo = bool(getattr(feed, "bozo", False))
            bozo_exc = getattr(feed, "bozo_exception", None)
            out.append(
                {
                    "region_key": s.get("region_key"),
                    "source": s["name"],
                    "source_id": s.get("id"),
                    "feed": s["feed_url"],
                    "entries_found": entries_found,
                    "ok": True,
                    "error": str(bozo_exc) if bozo_exc else None,
                    "status": 200,
                    "bozo": bozo,
                    "subdivision_key": s.get("subdivision_key") or s.get("country_key"),
                    "country_key": s.get("country_key") or s.get("subdivision_key"),
                    "subdivision_code": s.get("subdivision_code") or s.get("country_code"),
                    "country_code": s.get("country_code") or s.get("subdivision_code"),
                }
            )
        except Exception as e:
            out.append(
                {
                    "region_key": s.get("region_key"),
                    "source": s["name"],
                    "source_id": s.get("id"),
                    "feed": s["feed_url"],
                    "entries_found": 0,
                    "ok": False,
                    "error": str(e),
                    "status": None,
                    "bozo": True,
                    "subdivision_key": s.get("subdivision_key") or s.get("country_key"),
                    "country_key": s.get("country_key") or s.get("subdivision_key"),
                    "subdivision_code": s.get("subdivision_code") or s.get("country_code"),
                    "country_code": s.get("country_code") or s.get("subdivision_code"),
                }
            )
    return out


@app.get("/uy-news")
def get_uruguay_news(range: str = "24h", q: str = "", limit: int = 50):
    return get_news(region="south-america", subdivision="uy", range=range, q=q, limit=limit)


def _collect_items(region: str, subdivision: str, range: str, q: str, scan_cap: int = 999999, source_ids: Optional[set] = None) -> List[Dict[str, Any]]:
    from concurrent.futures import ThreadPoolExecutor

    r = _require_live_region(region)
    s_key = _normalize_subdivision_for_region(r, subdivision)
    since = _range_to_since(range)

    # Filter sources first
    matched_sources = []
    for source in _sources_for_region(r):
        source_subdivision_key = (source.get("subdivision_key") or source.get("country_key") or "").lower()

        if r == "mexico":
            if s_key == "all":
                pass  # include all Mexico feeds regardless of subdivision
            else:
                if source_subdivision_key != s_key:
                    continue
        elif r == "central-america":
            if s_key == "all":
                pass  # include all Central America feeds regardless of subdivision
            else:
                if source_subdivision_key != s_key:
                    continue
        else:
            if source_subdivision_key != s_key:
                continue

        matched_sources.append(source)

    # Filter by source_ids if specified
    if source_ids:
        matched_sources = [s for s in matched_sources if s.get("id") in source_ids]

    # Fetch all feeds concurrently (up to 10 at a time)
    def _fetch_source(source):
        try:
            custom_headers = source.get("request_headers")
            # Memory optimization: limit entries for large feeds (El Pais)
            max_entries = source.get("max_entries")
            feed = _fetch_feed(source["feed_url"], custom_headers=custom_headers, max_entries=max_entries)
            return (source, feed)
        except Exception:
            return (source, None)

    # Reduce default workers from 5 to 2 to lower peak memory on 512Mi containers
    with ThreadPoolExecutor(max_workers=min(_env_int("FEED_FETCH_MAX_WORKERS", 2), max(1, len(matched_sources)))) as pool:
        futures = [pool.submit(_fetch_source, s) for s in matched_sources]
        # Read the feeds in their configured order, not the order they finished downloading.
        # scan_cap cuts the list off, so finish order made the same page pick different
        # headlines from one request to the next.
        feed_results = [f.result() for f in futures]

    # Process fetched feeds into articles
    items: List[Dict[str, Any]] = []
    for source, feed in feed_results:
        if feed is None:
            continue
        for entry in (feed.entries or []):
            article = _build_article(source, entry)
            if not article:
                continue

            pub_utc = article.get("published_utc")
            if pub_utc:
                try:
                    pub_dt = datetime.fromisoformat(pub_utc)
                    if pub_dt.tzinfo is None:
                        pub_dt = pub_dt.replace(tzinfo=timezone.utc)
                    if pub_dt < since:
                        continue
                except Exception:
                    pass

            if not _matches_q(article, q):
                continue

            items.append(article)
            if len(items) >= scan_cap:
                return items

    return items


def _hard_cap_limit(region_key: str, subdivision_key: str, lim: int) -> int:
    return max(1, min(lim, 200))


@app.get("/news")
def get_news(
    region: str = DEFAULT_REGION_KEY,
    country: Optional[str] = None,
    subdivision: Optional[str] = None,
    range: str = "24h",
    q: str = "",
    limit: int = 50,
):
    r = _require_live_region(region)
    selected_subdivision = _normalize_subdivision_for_region(r, _resolve_subdivision_param(subdivision, country))

    try:
        lim = int(limit)
    except Exception:
        lim = 50

    lim = _hard_cap_limit(r, selected_subdivision, lim)

    cache_key = f"region={r}|subdivision={selected_subdivision}|range={range}|q={q}|limit={lim}"
    cached = _news_cache_get(cache_key)
    if cached:
        payload, age_s = cached
        payload["cache_hit"] = True
        payload["cache_age_s"] = age_s
        payload["cache_ttl_s"] = _news_ttl_s()
        return payload

    scan_cap = min(2000, max(200, lim * 10))
    items = _collect_items(region=r, subdivision=selected_subdivision, range=range, q=q, scan_cap=scan_cap)
    items = _dedupe(items)
    _release_memory()

    for a in items:
        a["cluster_id"] = _sig(a)
        a["topic"] = _topic_label(a)
        score, factors = _rank_score_and_factors(a)
        a["rank_score"] = score
        a["rank_factors"] = factors

    items.sort(
        key=lambda a: (float(a.get("rank_score") or 0.0), a.get("published_utc") or ""),
        reverse=True,
    )

    items = items[:lim]
    resp = {
        "region": r,
        "subdivision_label": _region_subdivision_label(r),
        "subdivision": selected_subdivision,
        "country": selected_subdivision,  # compatibility
        "range": range,
        "q": q,
        "limit": lim,
        "count": len(items),
        "articles": items,
    }
    _news_cache_set(cache_key, resp)

    resp["cache_hit"] = False
    resp["cache_age_s"] = 0
    resp["cache_ttl_s"] = _news_ttl_s()
    return resp


@app.get("/clusters")
def get_clusters(
    region: str = DEFAULT_REGION_KEY,
    country: Optional[str] = None,
    subdivision: Optional[str] = None,
    range: str = "24h",
    q: str = "",
    limit: int = 50,
    sources: Optional[str] = None,  # comma-separated list of source IDs
):
    r = _require_live_region(region)
    selected_subdivision = _normalize_subdivision_for_region(r, _resolve_subdivision_param(subdivision, country))

    # Parse source filter
    source_ids = set()
    if sources:
        source_ids = set(s.strip() for s in sources.split(",") if s.strip())

    try:
        lim = int(limit)
    except Exception:
        lim = 50

    lim = _hard_cap_limit(r, selected_subdivision, lim)

    scan_cap = min(3000, max(300, lim * 12))
    raw = _collect_items(region=r, subdivision=selected_subdivision, range=range, q=q, scan_cap=scan_cap, source_ids=source_ids if source_ids else None)

    for it in raw:
        it["topic"] = _topic_label(it)
        score, factors = _rank_score_and_factors(it)
        it["rank_score"] = score
        it["rank_factors"] = factors

    clusters = _cluster_items_v2(raw)
    _release_memory()

    for cobj in clusters:
        cid = (cobj.get("cluster_id") or "").strip()
        best = cobj.get("best_item")
        if not isinstance(best, dict):
            continue

        cached_cluster = _get_fresh_cluster_enrich(cid)
        if cached_cluster:
            best["title_en"] = cached_cluster.get("title_en") or ""
            best["summary_en"] = cached_cluster.get("summary_en") or ""
            best["ai_category"] = cached_cluster.get("ai_category") or ""
            best["has_cached_summary"] = True

        cscore, cfactors = _cluster_rank_score_and_factors(cobj, subdivision_context=selected_subdivision)
        cobj["cluster_rank_score"] = cscore
        cobj["cluster_rank_factors"] = cfactors
        best["cluster_rank_score"] = cscore

        cobj["best_item"] = _strip_internal_fields(best)

    clusters.sort(
        key=lambda cobj: (
            float(cobj.get("cluster_rank_score") or 0.0),
            ((cobj.get("best_item") or {}).get("published_utc") or ""),
        ),
        reverse=True,
    )

    clusters = clusters[:lim]
    payload = {
        "region": r,
        "subdivision_label": _region_subdivision_label(r),
        "subdivision": selected_subdivision,
        "country": selected_subdivision,  # compatibility
        "range": range,
        "q": q,
        "limit": lim,
        "count": len(clusters),
        "clusters": clusters,
    }
    payload = _strip_internal_fields(payload)
    return payload


@app.get("/sources")
def get_sources(region: str = DEFAULT_REGION_KEY):
    """Return all sources for a region with their enabled/disabled status."""
    r = _require_live_region(region)
    result = []
    for src in _sources_for_region(r):
        result.append({
            "id": src.get("id"),
            "name": src.get("name"),
            "region_key": src.get("region_key"),
            "subdivision_key": src.get("subdivision_key"),
            "source_logo": src.get("source_logo"),
            "subdivision_flag_url": src.get("subdivision_flag_url"),
            "country_flag_url": src.get("country_flag_url"),
        })
    return {"region": r, "sources": result}


def _build_top_clusters(
    region_key: str,
    subdivision_key: str,
    range: str,
    q: str,
    lim: int,
    source_ids: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """The stories a /top page shows, best first, with any saved translations attached.

    The page (/top) and the background translator both call this, so they always agree
    on which stories are on a page and what each story's cluster_id is. When they built
    the list differently, the translator could translate a story under one id while the
    page showed it under another, leaving it grey for hours.
    """
    scan_cap = min(3000, max(300, lim * 14))
    raw = _collect_items(region=region_key, subdivision=subdivision_key, range=range, q=q, scan_cap=scan_cap, source_ids=source_ids)

    for it in raw:
        it["topic"] = _topic_label(it)
        score, factors = _rank_score_and_factors(it)
        it["rank_score"] = score
        it["rank_factors"] = factors

    clusters = _cluster_items_v2(raw)
    del raw
    _release_memory()

    for cobj in clusters:
        cid = (cobj.get("cluster_id") or "").strip()
        best = cobj.get("best_item")
        if not isinstance(best, dict):
            continue

        cached_cluster = _get_fresh_cluster_enrich(cid)
        if cached_cluster:
            best["title_en"] = cached_cluster.get("title_en") or ""
            best["summary_en"] = cached_cluster.get("summary_en") or ""
            best["ai_category"] = cached_cluster.get("ai_category") or ""
            best["has_cached_summary"] = True

        cscore, cfactors = _cluster_rank_score_and_factors(cobj, subdivision_context=subdivision_key)
        cobj["cluster_rank_score"] = cscore
        cobj["cluster_rank_factors"] = cfactors
        best["cluster_rank_score"] = cscore

        cobj["best_item"] = _strip_internal_fields(best)

    clusters.sort(
        key=lambda cobj: (
            float(cobj.get("cluster_rank_score") or 0.0),
            ((cobj.get("best_item") or {}).get("published_utc") or ""),
        ),
        reverse=True,
    )
    return clusters[:lim]


# At most this many /top pages are built from scratch at the same time (the
# background translator's builds count too). Each build downloads and sorts a
# region's feeds. When ~30 region and country pages were asked for within a few
# seconds, the builds all ran side by side and pushed the 512Mi container over
# its memory limit. A request that can't get a slot in time gets the last saved
# copy of that page (the background translator re-saves every page every ~10 min),
# marked cache_stale. Only when no copy younger than TOP_STALE_MAX_S exists does it
# get a 503. The site shows "We couldn't load headlines" on a 503, so this matters:
# the translator's own builds hold a slot, and requests that arrived mid-cycle
# used to wait 15s and then get an empty page.
_TOP_BUILD_SLOTS = threading.BoundedSemaphore(max(1, _env_int("TOP_BUILD_CONCURRENCY", 2)))
_TOP_BUILD_WAIT_S = max(1, _env_int("TOP_BUILD_WAIT_S", 15))
# With an older copy in hand, don't keep the visitor waiting as long for a fresh one.
_TOP_BUILD_WAIT_STALE_S = max(1, _env_int("TOP_BUILD_WAIT_STALE_S", 5))


def _top_cached_response(cache_key: str, max_age_s: Optional[int] = None) -> Optional[Dict[str, Any]]:
    cached = _top_cache_get(cache_key, max_age_s=max_age_s)
    if not cached:
        return None
    payload, age_s = cached

    _inject_cluster_cache_into_payload(payload)

    payload["cache_hit"] = True
    payload["cache_age_s"] = age_s
    payload["cache_ttl_s"] = _top_ttl_s()
    payload["cache_stale"] = age_s > _top_ttl_s()

    return _strip_internal_fields(payload)


@app.get("/top")
def get_top(
    region: str = DEFAULT_REGION_KEY,
    country: Optional[str] = None,
    subdivision: Optional[str] = None,
    range: str = "24h",
    q: str = "",
    limit: int = 30,
    sources: Optional[str] = None,  # comma-separated list of source IDs
):
    r = _require_live_region(region)
    selected_subdivision = _normalize_subdivision_for_region(r, _resolve_subdivision_param(subdivision, country))

    # Parse source filter
    source_ids = set()
    if sources:
        source_ids = set(s.strip() for s in sources.split(",") if s.strip())

    try:
        lim = int(limit)
    except Exception:
        lim = 30

    lim = _hard_cap_limit(r, selected_subdivision, lim)

    cache_key = _top_cache_key(r, selected_subdivision, range, q, lim, sources)
    cached_payload = _top_cached_response(cache_key)
    if cached_payload is not None:
        return cached_payload

    stale_payload = _top_cached_response(cache_key, max_age_s=_top_stale_max_s())
    wait_s = _TOP_BUILD_WAIT_STALE_S if stale_payload is not None else _TOP_BUILD_WAIT_S
    if not _TOP_BUILD_SLOTS.acquire(timeout=wait_s):
        if stale_payload is not None:
            return stale_payload
        raise HTTPException(status_code=503, detail="Busy building other pages, try again shortly")
    try:
        # Another request may have built this page while we waited for a slot.
        cached_payload = _top_cached_response(cache_key)
        if cached_payload is not None:
            return cached_payload
        clusters = _build_top_clusters(r, selected_subdivision, range, q, lim, source_ids=source_ids or None)
        payload = {
            "region": r,
            "subdivision_label": _region_subdivision_label(r),
            "subdivision": selected_subdivision,
            "country": selected_subdivision,  # compatibility
            "range": range,
            "q": q,
            "limit": lim,
            "count": len(clusters),
            "clusters": clusters,
        }
        # Saved before the slot is handed back, so a request waiting for it finds this page.
        _top_cache_set(cache_key, payload)
    finally:
        _TOP_BUILD_SLOTS.release()

    payload["cache_hit"] = False
    payload["cache_age_s"] = 0
    payload["cache_ttl_s"] = _top_ttl_s()

    payload = _strip_internal_fields(payload)
    return payload


# Story ids that /cluster/{id} recently couldn't find, so a crawler asking for the
# same old story again doesn't repeat the search. Bounded: oldest entries go first.
_CLUSTER_MISS_TTL_S = max(0, _env_int("CLUSTER_MISS_TTL_S", 600))
_CLUSTER_MISS_MAX = max(1, _env_int("CLUSTER_MISS_MAX", 2000))
_CLUSTER_MISSES: Dict[str, float] = {}
_CLUSTER_MISSES_LOCK = threading.Lock()


def _cluster_recently_missed(cid: str) -> bool:
    with _CLUSTER_MISSES_LOCK:
        expires = _CLUSTER_MISSES.get(cid)
        if expires is None:
            return False
        if expires < time.time():
            _CLUSTER_MISSES.pop(cid, None)
            return False
        return True


def _remember_cluster_miss(cid: str) -> None:
    if _CLUSTER_MISS_TTL_S <= 0:
        return
    with _CLUSTER_MISSES_LOCK:
        _CLUSTER_MISSES.pop(cid, None)
        _CLUSTER_MISSES[cid] = time.time() + _CLUSTER_MISS_TTL_S
        while len(_CLUSTER_MISSES) > _CLUSTER_MISS_MAX:
            _CLUSTER_MISSES.pop(next(iter(_CLUSTER_MISSES)))


@app.get("/cluster/{cluster_id}")
def get_cluster_by_id(cluster_id: str):
    """Look up a single story (cluster) by its ID, for the article pages.

    1. The cached /top pages: SQLite finds the few pages that mention the id, so
       only those are read into memory (it used to load every cached page at once).
    2. The saved translation, as a minimal stub, for stories no longer on any page.

    There used to be a step between them that re-downloaded and re-sorted every
    feed in every region over 30 days to find one story. Crawlers asking for old
    stories set it off over and over, and it ran the 512Mi container out of
    memory several times a day. It could only ever find Mexico and Central
    America stories still in their feeds, so it is gone.
    """
    cid = (cluster_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="cluster_id required")
    if len(cid) > 128:
        raise HTTPException(status_code=404, detail="Cluster not found")
    if _cluster_recently_missed(cid):
        raise HTTPException(status_code=404, detail="Cluster not found")

    # --- 1: cached /top pages that contain this id ---
    lookup_failed = False
    try:
        with _db() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM top_cache WHERE instr(payload_json, ?) > 0 ORDER BY created_utc DESC LIMIT 5",
                (cid,),
            ).fetchall()
        for (payload_json,) in rows:
            try:
                payload = json.loads(payload_json)
                for cobj in (payload.get("clusters") or []):
                    if cobj.get("cluster_id") == cid:
                        # Inject latest translations
                        best = cobj.get("best_item")
                        if isinstance(best, dict):
                            cached_enrich = _get_cached_cluster_enrich(cid)
                            if cached_enrich:
                                best["title_en"] = cached_enrich.get("title_en") or best.get("title_en", "")
                                best["summary_en"] = cached_enrich.get("summary_en") or best.get("summary_en", "")
                        return {"found": True, "source": "cache", "cluster": cobj}
            except Exception:
                continue
    except Exception:
        lookup_failed = True

    # --- 2: saved translation only, as a minimal stub ---
    cached_enrich = _get_cached_cluster_enrich(cid)
    if cached_enrich:
        return {
            "found": True,
            "source": "enrich_cache_only",
            "cluster": {
                "cluster_id": cid,
                "best_item": {
                    "title_en": cached_enrich.get("title_en", ""),
                    "summary_en": cached_enrich.get("summary_en", ""),
                },
            },
        }

    if lookup_failed:
        # Couldn't read the cache (e.g. database busy): say so rather than "not
        # found", which the article page would cache for a day.
        raise HTTPException(status_code=503, detail="Story lookup failed, try again shortly")

    _remember_cluster_miss(cid)
    raise HTTPException(status_code=404, detail="Cluster not found")


@app.post("/enrich")
def enrich_items(req: EnrichRequest, request: Request):
    _require_backend_key(request)
    _rate_limit_check(request)

    if not req.items:
        return {"items": []}

    # Hard caps so one request can't trigger an oversized (expensive) AI call.
    # Mirrors the Next.js /api/enrich limits.
    max_items = max(1, _env_int("ENRICH_MAX_ITEMS", 12))
    req.items = req.items[:max_items]
    for it in req.items:
        it.title = (it.title or "")[:280]
        it.link = (it.link or "")[:2048]
        it.source = (it.source or "")[:120]
        it.snippet = (it.snippet or "")[:1200]
        it.cluster_id = (it.cluster_id or "")[:128] or None

    cached_out = []
    to_do: List[EnrichItem] = []

    for it in req.items:
        link = (it.link or "").strip()
        cid = (it.cluster_id or "").strip()

        if cid:
            cc = _get_fresh_cluster_enrich(cid)
            if cc:
                title_en = cc.get("title_en") or ""
                summary_en = cc.get("summary_en") or ""

                if link and title_en and summary_en:
                    try:
                        _set_cached_enrich(link, title_en, summary_en)
                    except Exception:
                        pass

                cached_out.append(
                    {
                        "link": link,
                        "title_en": title_en,
                        "summary_en": summary_en,
                        "cached": True,
                    }
                )
                continue

        if link:
            cached = _get_cached_enrich(link)
            if cached and cached.get("summary_en"):
                cached_out.append(
                    {
                        "link": link,
                        "title_en": cached.get("title_en") or "",
                        "summary_en": cached.get("summary_en") or "",
                        "cached": True,
                    }
                )
                continue

        to_do.append(it)

    if not to_do:
        return {"items": cached_out}

    batch = [
        {
            "link": (it.link or "").strip(),
            "source": (it.source or "").strip(),
            "title": (it.title or "").strip(),
            "snippet": _clean_text_any((it.snippet or "").strip(), max_chars=700),
        }
        for it in to_do
    ]
    try:
        results = _translate_headlines(batch)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Enrichment failed: {e}")

    out_items = []
    for it, res in zip(to_do, results):
        link = (it.link or "").strip()
        cid = (it.cluster_id or "").strip()
        title_en, summary_en, ai_category = res["title_en"], res["summary_en"], res["category"]
        if not link:
            continue

        if title_en and summary_en:
            _set_cached_enrich(link, title_en, summary_en, ai_category=ai_category)
            if cid:
                try:
                    _set_cached_cluster_enrich(cid, title_en, summary_en, ai_category=ai_category)
                except Exception:
                    pass

        out_items.append({"link": link, "title_en": title_en, "summary_en": summary_en, "category": ai_category, "cached": False})

    return {"items": cached_out + out_items}


# ----------------------------
# Background Pre-Enrichment Worker
# ----------------------------
_worker_lock = threading.Lock()
_worker_running = False
_worker_last_run_utc: Optional[str] = None
_worker_last_ok_utc: Optional[str] = None
_worker_last_error: Optional[str] = None
_worker_last_stats: Optional[Dict[str, Any]] = None
_worker_thread: Optional[threading.Thread] = None
# Per region: which non-default subdivision the next pre-enrich cycle starts from.
_worker_subdiv_cursor: Dict[str, int] = {}
# Per region: how many headlines it queued for translation last cycle (its recent demand).
_worker_region_demand: Dict[str, int] = {}


def _env_list(key: str, default_csv: str) -> List[str]:
    v = (os.getenv(key) or "").strip()
    if not v:
        v = default_csv
    parts = [p.strip().lower() for p in v.split(",") if p.strip()]
    return parts


def _enrich_internal_clusters(items: List[Dict[str, str]]) -> int:
    if not items:
        return 0

    todo = []
    for it in items:
        cid = (it.get("cluster_id") or "").strip()
        link = (it.get("link") or "").strip()

        if cid:
            cc = _get_fresh_cluster_enrich(cid)
            if cc:
                try:
                    if link and cc.get("title_en") and cc.get("summary_en"):
                        _set_cached_enrich(link, cc.get("title_en") or "", cc.get("summary_en") or "", ai_category=cc.get("ai_category") or "")
                except Exception:
                    pass
                continue

        if link:
            cached = _get_cached_enrich(link)
            if cached and cached.get("summary_en"):
                continue

        todo.append(it)

    if not todo:
        return 0

    batch = [
        {
            "link": (it.get("link") or "").strip(),
            "source": (it.get("source") or "").strip(),
            "title": (it.get("title") or "").strip(),
            "snippet": _clean_text_any((it.get("snippet") or "").strip(), max_chars=700),
        }
        for it in todo
    ]
    try:
        results = _translate_headlines(batch)
    except Exception:
        return 0  # the reason is kept in /worker-status -> translator.last_error

    enriched = 0
    for it, res in zip(todo, results):
        link = (it.get("link") or "").strip()
        cid = (it.get("cluster_id") or "").strip()
        title_en, summary_en, ai_category = res["title_en"], res["summary_en"], res["category"]
        if not link or not title_en or not summary_en:
            continue

        try:
            _set_cached_enrich(link, title_en, summary_en, ai_category=ai_category)
        except Exception:
            pass

        if cid:
            try:
                _set_cached_cluster_enrich(cid, title_en, summary_en, ai_category=ai_category)
            except Exception:
                pass

        enriched += 1

    return enriched


def _worker_loop() -> None:
    global _worker_running, _worker_last_run_utc, _worker_last_ok_utc, _worker_last_error, _worker_last_stats

    enabled = _env_bool("PRE_ENRICH_ENABLED", default=False)
    interval_s = _env_int("PRE_ENRICH_INTERVAL_S", _env_int("PRE_ENRICH_INTERVAL_SECONDS", 180))
    startup_delay_s = _env_int("PRE_ENRICH_STARTUP_DELAY_S", _env_int("PRE_ENRICH_STARTUP_DELAY_SECONDS", 3))

    regions = _env_list("PRE_ENRICH_REGIONS", DEFAULT_REGION_KEY)
    if not regions:
        regions = [DEFAULT_REGION_KEY]

    ranges = _env_list("PRE_ENRICH_RANGES", "24h")
    if not ranges:
        ranges = ["24h"]

    subdivisions = _env_list("PRE_ENRICH_SUBDIVISIONS", "")
    if not subdivisions:
        subdivisions = _env_list("PRE_ENRICH_COUNTRIES", "uy,ar,br,py,bo,cl,co,pe,ec,ve,cdmx,jalisco,nuevo-leon,edomex,yucatan,guanajuato,oaxaca,gt,cr,sv,hn,ni,pa,bz,es,fr")
    if not subdivisions:
        subdivisions = ["uy", "ar", "br", "py", "bo", "mp", "all", "cdmx", "oaxaca"]

    scan_limit = _env_int("PRE_ENRICH_SCAN_LIMIT", _env_int("PRE_ENRICH_MAX_ITEMS_PER_RUN", 60))
    max_new_per_bucket = _env_int("PRE_ENRICH_MAX_NEW_PER_BUCKET", 15)
    # Increased default from 40 to 100 to ensure all 4 regions get coverage
    max_new_total = _env_int("PRE_ENRICH_MAX_NEW_TOTAL", _env_int("PRE_ENRICH_MAX_ITEMS_PER_RUN", 40))
    batch_size = _env_int("PRE_ENRICH_BATCH_SIZE", 10)

    if startup_delay_s > 0:
        time.sleep(startup_delay_s)

    while True:
        # Daily cache tidy-up (first pass right after startup).
        if time.time() - _last_prune_ts > 86400:
            _prune_cache()

        enabled = _env_bool("PRE_ENRICH_ENABLED", default=False)
        interval_s = _env_int("PRE_ENRICH_INTERVAL_S", _env_int("PRE_ENRICH_INTERVAL_SECONDS", interval_s))

        if not enabled:
            time.sleep(max(3, interval_s))
            continue

        with _worker_lock:
            _worker_running = True
            _worker_last_run_utc = _now_utc_iso()
            _worker_last_error = None

        stats: Dict[str, Any] = {
            "enabled": enabled,
            "interval_s": interval_s,
            "startup_delay_s": startup_delay_s,
            "regions": regions,
            "ranges": ranges,
            "subdivisions": subdivisions,
            "countries": subdivisions,  # compatibility
            "scan_limit": scan_limit,
            "max_new_per_bucket": max_new_per_bucket,
            "max_new_total": max_new_total,
            "batch_size": batch_size,
            "enriched_count": 0,
            "buckets": {},
            "mode": "cluster_v2_region_aware_subdivision",
        }

        try:
            total_enriched = 0
            total_queued = 0

            # --- Round-robin budget: divide max_new_total evenly across active regions ---
            # Each region gets at most its fair share so one large region (e.g. South America
            # with 10+ country buckets) can't consume the whole budget before others are touched.
            active_regions = []
            for rk_raw in regions:
                try:
                    rk = _normalize_region(rk_raw)
                except Exception:
                    continue
                if rk in LIVE_REGION_KEYS:
                    active_regions.append(rk)

            # Regions that needed least last cycle go first, and each region gets an equal
            # share of whatever budget is still left. So when Mexico and Central America are
            # already translated, their unused share passes on to the busier regions (South
            # America, Europe) instead of being wasted. Ties keep the configured order.
            active_regions.sort(key=lambda rk: _worker_region_demand.get(rk, 0))
            stats["region_order"] = list(active_regions)
            stats["region_budget"] = {}

            for region_idx, region_key in enumerate(active_regions):
                regions_left = len(active_regions) - region_idx
                region_max = max(0, max_new_total - total_queued) // regions_left
                if region_idx == len(active_regions) - 1:
                    region_max = max(0, max_new_total - total_queued)
                stats["region_budget"][region_key] = region_max

                region_subdivisions = [k for k in subdivisions if k in _valid_subdivision_keys_for_region(region_key)]

                # The region's default page (what most visitors open) goes first but may use at
                # most half the region's budget. The other subdivisions take turns: each cycle
                # starts just after the one where the last cycle ran out of budget, so the ones
                # late in the list (e.g. Chile, Peru, Cyprus, Turkey) aren't starved forever.
                default_sub = _default_subdivision_for_region(region_key)
                others = [k for k in region_subdivisions if k != default_sub]
                rotate_start = _worker_subdiv_cursor.get(region_key, 0) % len(others) if others else 0
                others = others[rotate_start:] + others[:rotate_start]
                region_subdivisions = ([default_sub] if default_sub in region_subdivisions else []) + others
                stats.setdefault("order", {})[region_key] = region_subdivisions
                others_visited = 0
                region_queued = 0

                for subdivision_key in region_subdivisions:
                    if subdivision_key not in _valid_subdivision_keys_for_region(region_key):
                        continue
                    if subdivision_key != default_sub:
                        others_visited += 1

                    for r in ranges:
                        bucket_key = f"{region_key}:{subdivision_key}:{r}"
                        bucket_scanned = 0
                        bucket_cached = 0
                        bucket_queued = 0
                        bucket_enriched = 0

                        # Build the page exactly as visitors get it (the site asks for the
                        # top 30), so the stories translated here are the ones shown there.
                        page_limit = _hard_cap_limit(region_key, subdivision_key, 30)
                        with _TOP_BUILD_SLOTS:
                            clusters = _build_top_clusters(region_key, subdivision_key, r, "", page_limit)
                        top_clusters = clusters[: int(scan_limit)]
                        bucket_scanned = len(top_clusters)

                        candidates: List[Dict[str, str]] = []
                        for cobj in top_clusters:
                            cid = (cobj.get("cluster_id") or "").strip()
                            best = cobj.get("best_item") or {}
                            link = (best.get("link") or "").strip()

                            if cid and _get_fresh_cluster_enrich(cid):
                                bucket_cached += 1
                                continue

                            if best.get("title_en") and best.get("summary_en"):
                                bucket_cached += 1
                                continue

                            candidates.append(
                                {
                                    "cluster_id": cid,
                                    "title": best.get("title") or "",
                                    "link": link,
                                    "source": best.get("source") or "",
                                    "snippet": best.get("snippet_text") or "",
                                }
                            )

                        if candidates:
                            remaining = max(0, region_max - region_queued)
                            take = min(max_new_per_bucket, remaining)
                            if subdivision_key == default_sub:
                                take = min(take, max(1, region_max // 2))
                            candidates = candidates[:take]
                        else:
                            candidates = []

                        bucket_queued = len(candidates)
                        total_queued += bucket_queued
                        region_queued += bucket_queued

                        if candidates:
                            for i in range(0, len(candidates), max(1, batch_size)):
                                chunk = candidates[i: i + max(1, batch_size)]
                                # candidates is already capped to the region's budget, so
                                # translate them all (breaking early here used to drop
                                # everything after the first batch of 10).
                                ecount = _enrich_internal_clusters(chunk)
                                bucket_enriched += ecount
                                total_enriched += ecount

                        stats["buckets"][bucket_key] = {
                            "scanned": bucket_scanned,
                            "already_cached": bucket_cached,
                            "queued": bucket_queued,
                            "enriched": bucket_enriched,
                        }
                        stats["enriched_count"] = total_enriched

                        # --- Warm the /top response cache ---
                        # Re-use the clusters we already computed, inject
                        # freshly enriched translations, build the same
                        # payload shape that /top returns, and write it
                        # to top_cache so the next user request is instant.
                        try:
                            warm_limit = page_limit
                            warm_clusters = clusters[: warm_limit]
                            for wc in warm_clusters:
                                wc_best = wc.get("best_item")
                                if not isinstance(wc_best, dict):
                                    continue
                                wc_cid = (wc.get("cluster_id") or "").strip()
                                if wc_cid:
                                    wc_cached = _get_fresh_cluster_enrich(wc_cid)
                                    if wc_cached:
                                        wc_best["title_en"] = wc_cached.get("title_en") or ""
                                        wc_best["summary_en"] = wc_cached.get("summary_en") or ""
                                        wc_best["ai_category"] = wc_cached.get("ai_category") or ""
                                        wc_best["has_cached_summary"] = True
                                wc["best_item"] = _strip_internal_fields(wc_best)

                            warm_payload = {
                                "region": region_key,
                                "subdivision_label": _region_subdivision_label(region_key),
                                "subdivision": subdivision_key,
                                "country": subdivision_key,
                                "range": r,
                                "q": "",
                                "limit": warm_limit,
                                "count": len(warm_clusters),
                                "clusters": warm_clusters,
                            }
                            warm_key = _top_cache_key(region_key, subdivision_key, r, "", warm_limit)
                            _top_cache_set(warm_key, warm_payload)
                        except Exception:
                            pass  # cache warming is best-effort

                        if region_queued >= region_max:
                            break

                        # Brief pause between subdivisions to spread memory pressure
                        # Free intermediate objects from this subdivision
                        del clusters
                        _release_memory()

                        _subdiv_stagger_s = _env_int("PRE_ENRICH_SUBDIV_STAGGER_S", 5)
                        if _subdiv_stagger_s > 0:
                            time.sleep(_subdiv_stagger_s)

                    if region_queued >= region_max:
                        break
                if others:
                    _worker_subdiv_cursor[region_key] = (rotate_start + others_visited) % len(others)
                _worker_region_demand[region_key] = region_queued
                # Free intermediate objects from this region before starting the next
                # Also flush stale entries from in-memory caches
                now_ts = time.time()
                feed_ttl = _feed_cache_ttl_s()
                with _FEED_CACHE_LOCK:
                    stale_feeds = [k for k, v in _FEED_CACHE.items() if (now_ts - v["ts"]) > feed_ttl]
                    for k in stale_feeds:
                        _FEED_CACHE.pop(k, None)
                with _NEWS_CACHE_LOCK:
                    news_ttl = _news_ttl_s()
                    stale_news = [k for k, v in _NEWS_CACHE.items() if (now_ts - float(v.get("ts", 0))) > news_ttl]
                    for k in stale_news:
                        _NEWS_CACHE.pop(k, None)
                _release_memory()

                # Stagger regions: pause between each to keep peak memory lower
                _region_stagger_s = _env_int("PRE_ENRICH_REGION_STAGGER_S", 30)
                if _region_stagger_s > 0:
                    time.sleep(_region_stagger_s)

                # Note: no global bail here — each region has its own budget slice.
                # The loop naturally ends after all active_regions are processed.

            with _worker_lock:
                _worker_last_ok_utc = _now_utc_iso()
                _worker_last_stats = stats

        except Exception as e:
            with _worker_lock:
                _worker_last_error = str(e)
                _worker_last_stats = stats

        finally:
            with _worker_lock:
                _worker_running = False

        time.sleep(max(3, interval_s))


@app.get("/worker-status")
def worker_status():
    global _worker_thread
    with _worker_lock:
        return {
            "enabled": _env_bool("PRE_ENRICH_ENABLED", default=False),
            "running": _worker_running,
            "thread_alive": bool(_worker_thread and _worker_thread.is_alive()),
            "last_run_utc": _worker_last_run_utc,
            "last_ok_utc": _worker_last_ok_utc,
            "last_error": _worker_last_error,
            "last_stats": _worker_last_stats,
            "translator": _translator_status(),
        }


# ----------------------------
# Social auto-posting (Bluesky, Telegram)
#
# Every few hours, post one translated story to RPN's own Bluesky account and
# Telegram channel, each linking to the story's page on the site. Regions take
# turns. Stories come from the pages the background translator already built
# (top_cache), so posting never triggers extra feed reads or translations.
#
# Off unless SOCIAL_POST_ENABLED=1. Each channel switches on when its
# credentials are set. SOCIAL_DRY_RUN=1 writes the posts to /social-status
# without sending them.
# ----------------------------

SOCIAL_SITE_URL = (os.getenv("PUBLIC_SITE_URL") or "https://regionalpulsenews.com").rstrip("/")
SOCIAL_REGION_ORDER = ["south-america", "mexico", "europe", "central-america"]
_social_lock = threading.Lock()
_social_thread: Optional[threading.Thread] = None
_social_state: Dict[str, Any] = {"last_check_utc": None, "last_error": None, "dry_run_posts": []}


def _init_social_db() -> None:
    with _db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS social_posts (
              cluster_id TEXT NOT NULL,
              channel TEXT NOT NULL,
              region TEXT NOT NULL,
              subdivision TEXT NOT NULL,
              title TEXT NOT NULL,
              ok INTEGER NOT NULL,
              detail TEXT,
              posted_utc TEXT NOT NULL,
              PRIMARY KEY (cluster_id, channel)
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_social_posted ON social_posts(posted_utc)")


_init_social_db()


def _social_channels() -> List[str]:
    out = []
    if (os.getenv("BLUESKY_HANDLE") or "").strip() and (os.getenv("BLUESKY_APP_PASSWORD") or "").strip():
        out.append("bluesky")
    if (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip() and (os.getenv("TELEGRAM_CHAT_ID") or "").strip():
        out.append("telegram")
    return out


def _social_slug(title: str) -> str:
    """Same rule as the site's storySlug(), so links match the story pages."""
    return re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:80]


def _social_hashtag(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode("ascii")
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", plain) if w)


def _social_flag(code: str) -> str:
    code = (code or "").upper()
    if len(code) != 2 or not code.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in code)


def _social_place(region: str, subdivision: str) -> Dict[str, str]:
    """Display name, flag and hashtags for a story's country (or Mexican state)."""
    meta = _region_subdivision_meta(region).get(subdivision) or {}
    name = meta.get("name") or _region_cfg(region).get("name") or region
    if region == "mexico":
        state = "Mexico City" if subdivision == "cdmx" else name
        return {"label": f"{state}, Mexico", "flag": _social_flag("MX"), "tags": ["Mexico", _social_hashtag(state)]}
    return {"label": name, "flag": _social_flag(meta.get("code") or ""), "tags": [_social_hashtag(name)]}


def _social_story_url(region: str, cluster_id: str, title: str, channel: str) -> str:
    from urllib.parse import quote

    return (
        f"{SOCIAL_SITE_URL}/article/{quote(region, safe='')}/{quote(cluster_id, safe='')}/{_social_slug(title)}"
        f"?utm_source={channel}&utm_medium=social"
    )


def _social_trim(text: str, max_chars: int) -> str:
    text = (text or "").strip()
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:.-")
    return cut + "…"


_SOCIAL_SKIP_RE = re.compile(
    r"\b(snippet|excerpt|opinion|column|op-ed|editorial|satir\w*|reader'?s letter|letter to the editor|live blog|horoscopes?|lottery|draw results?)\b", re.I
)


def _social_pick_story(region: str, max_age_h: float = 12.0, exclude: Optional[set] = None) -> Optional[Dict[str, Any]]:
    """Best translated story in this region that hasn't been posted yet.

    Reads the region's pages from top_cache (built by the translator within the
    last 3 hours). Prefers stories several outlets covered and countries that
    haven't had a post in the last day.
    """
    now = datetime.now(timezone.utc)
    fresh_cutoff = (now - timedelta(hours=3)).isoformat()
    with _db() as conn:
        rows = conn.execute(
            "SELECT payload_json FROM top_cache WHERE cache_key LIKE ? AND created_utc > ? ORDER BY created_utc DESC",
            (f"top|region={region}|subdivision=%|range=24h|q=|%", fresh_cutoff),
        ).fetchall()
        posted = {r["cluster_id"] for r in conn.execute("SELECT DISTINCT cluster_id FROM social_posts").fetchall()}
        recent_places = {
            r["subdivision"]
            for r in conn.execute(
                "SELECT DISTINCT subdivision FROM social_posts WHERE region = ? AND posted_utc > ?",
                (region, (now - timedelta(hours=24)).isoformat()),
            ).fetchall()
        }
        recent_titles = {
            _norm_title(r["title"])
            for r in conn.execute(
                "SELECT title FROM social_posts WHERE posted_utc > ?", ((now - timedelta(days=3)).isoformat(),)
            ).fetchall()
        }

    seen: set = set()
    candidates: List[Tuple[Tuple, Dict[str, Any]]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except Exception:
            continue
        _inject_cluster_cache_into_payload(payload)
        for cobj in payload.get("clusters") or []:
            cid = (cobj.get("cluster_id") or "").strip()
            best = cobj.get("best_item") or {}
            title = (best.get("title_en") or "").strip()
            summary = _clean_summary(best.get("summary_en") or "")
            sub = (best.get("subdivision_key") or payload.get("subdivision") or "").strip()
            if not cid or cid in seen or cid in posted or cid in (exclude or set()):
                continue
            if not title or not summary or not sub or sub == "all":
                continue
            seen.add(cid)
            # Skip opinion pieces, lotteries and the like, and summaries still talking about their input.
            if _SOCIAL_SKIP_RE.search(title) or _SOCIAL_SKIP_RE.search(summary):
                continue
            if _norm_title(title) in recent_titles:
                continue
            published = _parse_iso_utc(best.get("published_utc") or "")
            if not published or (now - published) > timedelta(hours=max_age_h):
                continue
            sources = int(cobj.get("sources_count") or 1)
            key = (sub not in recent_places, min(sources, 3), float(cobj.get("cluster_rank_score") or 0.0))
            candidates.append(
                (
                    key,
                    {
                        "cluster_id": cid,
                        "region": region,
                        "subdivision": sub,
                        "title": title,
                        "summary": summary,
                        "source": (best.get("source") or "").strip(),
                        "sources_count": sources,
                    },
                )
            )
    if not candidates:
        return None
    candidates.sort(key=lambda kv: kv[0], reverse=True)
    return candidates[0][1]


def _social_compose_bluesky(story: Dict[str, Any]) -> Dict[str, Any]:
    """Bluesky post record: text with hashtag facets, plus a link card to the story page."""
    place = _social_place(story["region"], story["subdivision"])
    head = f"{place['flag']} {place['label']}: ".lstrip()
    more = f" + {story['sources_count'] - 1} more" if story["sources_count"] > 1 else ""
    tags = [t for t in place["tags"] if t]
    tail = f"\n\nvia {story['source']}{more} · translated by AI\n" + " ".join(f"#{t}" for t in tags)
    # Bluesky allows 300 characters; keep a margin for emoji counting differences.
    title = _social_trim(story["title"], 280 - len(head) - len(tail))
    text = head + title + tail

    # Hashtags sit at the very end, so walk back from there to get each one's byte range.
    facets = []
    pos = len(text.encode("utf-8")) - len(" ".join(f"#{t}" for t in tags).encode("utf-8"))
    for t in tags:
        n = len(f"#{t}".encode("utf-8"))
        facets.append(
            {
                "index": {"byteStart": pos, "byteEnd": pos + n},
                "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": t}],
            }
        )
        pos += n + 1

    url = _social_story_url(story["region"], story["cluster_id"], story["title"], "bluesky")
    return {
        "$type": "app.bsky.feed.post",
        "text": text,
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "langs": ["en"],
        "facets": facets,
        "embed": {
            "$type": "app.bsky.embed.external",
            "external": {
                "uri": url,
                "title": _social_trim(story["title"], 300),
                "description": _social_trim(story["summary"], 300),
            },
        },
    }


def _social_compose_telegram(story: Dict[str, Any]) -> str:
    place = _social_place(story["region"], story["subdivision"])
    more = f" + {story['sources_count'] - 1} more" if story["sources_count"] > 1 else ""
    url = _social_story_url(story["region"], story["cluster_id"], story["title"], "telegram")
    esc = html_lib.escape
    return (
        f"{place['flag']} <b>{esc(place['label'])}</b>\n"
        f"<a href=\"{esc(url, quote=True)}\">{esc(story['title'])}</a>\n\n"
        f"{esc(_social_trim(story['summary'], 600))}\n\n"
        f"<i>via {esc(story['source'])}{esc(more)} · translated by AI</i>"
    )


def _social_http_json(url: str, body: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "RegionalPulseNews/1.0", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None


def _social_post_bluesky(record: Dict[str, Any]) -> str:
    service = (os.getenv("BLUESKY_SERVICE") or "https://bsky.social").rstrip("/")
    session = _social_http_json(
        f"{service}/xrpc/com.atproto.server.createSession",
        {"identifier": os.getenv("BLUESKY_HANDLE", "").strip(), "password": os.getenv("BLUESKY_APP_PASSWORD", "").strip()},
    )
    out = _social_http_json(
        f"{service}/xrpc/com.atproto.repo.createRecord",
        {"repo": session["did"], "collection": "app.bsky.feed.post", "record": record},
        headers={"Authorization": f"Bearer {session['accessJwt']}"},
    )
    return out.get("uri") or ""


def _social_post_telegram(html_text: str) -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    out = _social_http_json(
        f"https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(), "text": html_text, "parse_mode": "HTML"},
    )
    if not out.get("ok"):
        raise RuntimeError(str(out)[:300])
    return str((out.get("result") or {}).get("message_id") or "")


def _social_post_once(dry_run: bool) -> Optional[Dict[str, Any]]:
    """Post the next story (next region in turn). Returns what was posted, or None."""
    channels = _social_channels()
    if not channels:
        return None

    if dry_run:
        last_region = ((_social_state["dry_run_posts"] or [{}])[0].get("story") or {}).get("region")
    else:
        with _db() as conn:
            row = conn.execute("SELECT region FROM social_posts ORDER BY posted_utc DESC LIMIT 1").fetchone()
        last_region = row["region"] if row else None
    start = 0
    if last_region in SOCIAL_REGION_ORDER:
        start = SOCIAL_REGION_ORDER.index(last_region) + 1

    story = None
    for i in range(len(SOCIAL_REGION_ORDER)):
        region = SOCIAL_REGION_ORDER[(start + i) % len(SOCIAL_REGION_ORDER)]
        if region in LIVE_REGION_KEYS:
            exclude = {(e.get("story") or {}).get("cluster_id") for e in _social_state["dry_run_posts"]} if dry_run else None
            story = _social_pick_story(region, exclude=exclude)
        if story:
            break
    if not story:
        return None

    results: Dict[str, Any] = {}
    for ch in channels:
        try:
            if ch == "bluesky":
                payload: Any = _social_compose_bluesky(story)
                ref = "dry-run" if dry_run else _social_post_bluesky(payload)
            else:
                payload = _social_compose_telegram(story)
                ref = "dry-run" if dry_run else _social_post_telegram(payload)
            results[ch] = {"ok": True, "ref": ref, "post": payload if dry_run else None}
        except Exception as e:
            results[ch] = {"ok": False, "error": str(e)[:300]}

    entry = {"story": story, "results": results, "at_utc": _now_utc_iso()}
    if dry_run:
        _social_state["dry_run_posts"] = ([entry] + _social_state["dry_run_posts"])[:5]
        return entry

    with _db() as conn:
        for ch, res in results.items():
            conn.execute(
                "INSERT OR REPLACE INTO social_posts (cluster_id, channel, region, subdivision, title, ok, detail, posted_utc)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    story["cluster_id"], ch, story["region"], story["subdivision"], story["title"],
                    1 if res["ok"] else 0, res.get("ref") or res.get("error") or "", entry["at_utc"],
                ),
            )
    return entry


def _social_loop() -> None:
    time.sleep(120)  # let the translator warm the pages after a restart
    while True:
        interval_s = max(1800, _env_int("SOCIAL_POST_INTERVAL_S", 3 * 3600))
        dry_run = _env_bool("SOCIAL_DRY_RUN", default=False)
        try:
            with _social_lock:
                _social_state["last_check_utc"] = _now_utc_iso()
                if dry_run:
                    last_utc = (_social_state["dry_run_posts"] or [{}])[0].get("at_utc")
                else:
                    with _db() as conn:
                        row = conn.execute("SELECT MAX(posted_utc) AS t FROM social_posts").fetchone()
                    last_utc = row["t"] if row else None
                last_dt = _parse_iso_utc(last_utc or "")
                due = not last_dt or (datetime.now(timezone.utc) - last_dt).total_seconds() >= interval_s
                if due:
                    _social_post_once(dry_run)
                _social_state["last_error"] = None
        except Exception as e:
            _social_state["last_error"] = f"{type(e).__name__}: {e}"[:300]
        time.sleep(300)


@app.get("/social-status")
def social_status():
    with _db() as conn:
        recent = [
            dict(r)
            for r in conn.execute(
                "SELECT cluster_id, channel, region, subdivision, title, ok, detail, posted_utc"
                " FROM social_posts ORDER BY posted_utc DESC LIMIT 12"
            ).fetchall()
        ]
    return {
        "enabled": _env_bool("SOCIAL_POST_ENABLED", default=False),
        "dry_run": _env_bool("SOCIAL_DRY_RUN", default=False),
        "channels": _social_channels(),
        "interval_s": max(1800, _env_int("SOCIAL_POST_INTERVAL_S", 3 * 3600)),
        "thread_alive": bool(_social_thread and _social_thread.is_alive()),
        "last_check_utc": _social_state["last_check_utc"],
        "last_error": _social_state["last_error"],
        "recent_posts": recent,
        "dry_run_posts": _social_state["dry_run_posts"],
    }


# ----------------------------
# Feedback / Contact form
# ----------------------------

class FeedbackRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=1, max_length=5000)


def _send_feedback_email(name: str, email: str, message: str) -> None:
    """Send feedback via SMTP to the configured inbox."""
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart

    smtp_user = os.getenv("FEEDBACK_EMAIL", "").strip()
    smtp_pass = os.getenv("FEEDBACK_EMAIL_APP_PASSWORD", "").strip()
    smtp_to = os.getenv("FEEDBACK_EMAIL_TO", smtp_user).strip()

    if not smtp_user or not smtp_pass:
        raise RuntimeError("Feedback email not configured on server")

    msg = MIMEMultipart()
    msg["From"] = smtp_user
    msg["To"] = smtp_to
    msg["Subject"] = f"[Regional Pulse News] Feedback from {name}"
    msg["Reply-To"] = email

    body = (
        f"Name: {name}\n"
        f"Email: {email}\n"
        f"---\n\n"
        f"{message}\n"
    )
    msg.attach(MIMEText(body, "plain"))

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, [smtp_to], msg.as_string())


@app.post("/feedback")
def submit_feedback(req: FeedbackRequest, request: Request):
    _require_backend_key(request)
    try:
        _send_feedback_email(req.name, req.email, req.message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send feedback: {e}")
    return {"ok": True, "message": "Feedback received. Thank you!"}


@app.on_event("startup")
def _start_worker():
    global _worker_thread
    if _worker_thread and _worker_thread.is_alive():
        return
    t = threading.Thread(target=_worker_loop, daemon=True, name="pre_enrich_worker")
    _worker_thread = t
    t.start()


@app.on_event("startup")
def _start_social_poster():
    global _social_thread
    if not _env_bool("SOCIAL_POST_ENABLED", default=False):
        return
    if _social_thread and _social_thread.is_alive():
        return
    _social_thread = threading.Thread(target=_social_loop, daemon=True, name="social_poster")
    _social_thread.start()