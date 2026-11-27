"""
Lugeja - Model Context Protocol (MCP) Server
Streamable HTTP Transport (JSON-RPC 2.0)
Spetsifikatsioon: 2025-03-26 / 2024-11-05 ühilduvusega
"""

import os
import re
import json
import secrets
import time
import base64
import hashlib
import html
import threading
import traceback
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qsl, urlencode, urlunparse, unquote
from flask import Blueprint, request, jsonify, Response, redirect, session
import parser

mcp_bp = Blueprint('mcp', __name__)

MCP_PROTOCOL_VERSION = "2025-03-26"
SUPPORTED_VERSIONS = ["2025-03-26", "2024-11-05"]

# ==============================================================================
# Täielik CORS Tugi (Browser & Web AI kliendid: Gemini, Claude, Inspector)
# ==============================================================================

@mcp_bp.before_request
def handle_mcp_preflight():
    """Käsitleb kõiki OPTIONS päringuid automaatselt enne teekonnani jõudmist."""
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        origin = request.headers.get('Origin')
        if origin:
            resp.headers['Access-Control-Allow-Origin'] = origin
            resp.headers['Access-Control-Allow-Credentials'] = 'true'
            resp.headers['Vary'] = 'Origin'
        else:
            resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, HEAD'
        req_headers = request.headers.get('Access-Control-Request-Headers') or (
            'Authorization, Content-Type, Accept, Origin, X-Requested-With, '
            'MCP-Protocol-Version, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Mcp-Session-Id, Last-Event-ID, Cache-Control, Pragma, *'
        )
        resp.headers['Access-Control-Allow-Headers'] = req_headers
        resp.headers['Access-Control-Expose-Headers'] = (
            'Authorization, WWW-Authenticate, Content-Type, MCP-Protocol-Version, Mcp-Protocol-Version, Mcp-Session-Id'
        )
        resp.headers['Access-Control-Max-Age'] = '86400'
        return resp

@mcp_bp.after_request
def add_mcp_cors_headers(response):
    """Tagab, et igale MCP ja OAuth API päringule lisatakse täielikud CORS päised."""
    # Ära lisa CORS Origin peegeldust /oauth/authorize HTML lehele, et kaitsta seansiküpsiseid
    if request.path.startswith('/oauth/authorize'):
        return response

    origin = request.headers.get('Origin')
    if origin:
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        response.headers['Vary'] = 'Origin'
    else:
        response.headers['Access-Control-Allow-Origin'] = '*'

    response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, OPTIONS, HEAD'
    req_headers = request.headers.get('Access-Control-Request-Headers')
    if req_headers:
        response.headers['Access-Control-Allow-Headers'] = req_headers
    else:
        response.headers['Access-Control-Allow-Headers'] = (
            'Authorization, Content-Type, Accept, Origin, X-Requested-With, '
            'MCP-Protocol-Version, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Mcp-Session-Id, Last-Event-ID, Cache-Control, Pragma, *'
        )
    response.headers['Access-Control-Expose-Headers'] = (
        'Authorization, WWW-Authenticate, Content-Type, MCP-Protocol-Version, Mcp-Protocol-Version, Mcp-Session-Id'
    )
    response.headers['Access-Control-Max-Age'] = '86400'
    return response

# ==============================================================================
# Täisteksti Vahemälu ja Teemade Klasterdamise Abifunktsioonid
# ==============================================================================

_fulltext_cache = {}  # url -> {'data': dict, 'cached_at': float}
_fulltext_cache_lock = threading.Lock()
_FULLTEXT_CACHE_TTL = 900  # 15 minutit
_FULLTEXT_CACHE_MAX = 100

def cluster_articles(articles: list[dict], threshold: float = 0.35) -> list[dict]:
    """
    Grupeerib sarnaste pealkirjadega artiklid klastritesse.
    Kasutab sõnatüvede ja oluliste sõnade Jaccard-sarnasust (toetab eesti ja inglise keelt).
    """
    if not articles:
        return []

    STOP_WORDS = {
        'ja', 'ning', 'ega', 'ehk', 'või', 'aga', 'kuid', 'ent', 'vaid', 'et', 'kui',
        'on', 'oli', 'ole', 'pole', 'olla', 'olid', 'oleks', 'ära', 'ka', 'kõik', 'nii',
        'mis', 'kes', 'mille', 'kelle', 'mida', 'keda', 'millest', 'kellest', 'selle', 'tema',
        'the', 'a', 'an', 'and', 'or', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'is', 'are'
    }

    def extract_prefixes(title: str) -> set[str]:
        words = re.findall(r'\b\w{3,}\b', title.lower())
        prefixes = set()
        for w in words:
            if w not in STOP_WORDS:
                pref = w[:5] if len(w) >= 5 else w[:4]
                prefixes.add(pref)
        return prefixes

    clusters = []
    for art in articles:
        prefixes = extract_prefixes(art.get('title', ''))
        best_cluster = None
        best_sim = 0.0

        if prefixes:
            for cluster in clusters:
                cluster_prefixes = cluster['prefixes']
                intersection = prefixes & cluster_prefixes
                union = prefixes | cluster_prefixes
                sim = len(intersection) / len(union) if union else 0.0
                if sim > best_sim and sim >= threshold:
                    best_sim = sim
                    best_cluster = cluster

        if best_cluster:
            best_cluster['related'].append(art)
            best_cluster['all_articles'].append(art)
            best_cluster['prefixes'].update(prefixes)
        else:
            clusters.append({
                'main_article': art,
                'related': [],
                'all_articles': [art],
                'prefixes': set(prefixes)
            })

    return clusters

# ==============================================================================
# Tööriistade (Tools) Skeemid ja Annotatsioonid (Auto-approval / Hints)
# ==============================================================================

TOOLS = [
    {
        "name": "get_unread_news",
        "description": "Tagastab viimased lugemata uudised kasutaja tellitud allikatest koos lehitsemise, allikapõhise tasakaalustamise, ajalise filtreerimise ja teemade klastrite toega. Kasutaja märksõnafiltrid rakendatakse automaatselt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maksimaalne tagastatavate artiklite arv (vaikimisi 30, max 200).",
                    "default": 30
                },
                "offset": {
                    "type": "integer",
                    "description": "Mitu artiklit vahele jätta lehitsemiseks (vaikimisi 0).",
                    "default": 0
                },
                "limit_per_source": {
                    "type": "integer",
                    "description": "Valikuline piirang artiklite arvule allika kohta (nt 5 või 10), tagades tasakaalustatud valiku kõigist tellitud allikatest ilma, et üksik aktiivne allikas hõivaks kogu limiidi."
                },
                "hours_ago": {
                    "type": "integer",
                    "description": "Valikuline ajaline piirang tundides: tagastab ainult viimase N tunni jooksul avaldatud uudised (nt 12, 24 või 48)."
                },
                "tag": {
                    "type": "string",
                    "description": "Valikuline sildi filter (nt 'uudised', 'tehnoloogia', 'ai')."
                },
                "source_id": {
                    "type": "integer",
                    "description": "Valikuline konkreetse uudisallika ID."
                },
                "format": {
                    "type": "string",
                    "enum": ["markdown", "json"],
                    "description": "Väljundi vorming: 'markdown' (vaikimisi, loetav tekst) või 'json' (masintöödeldav JSON massiiv konteksti säästmiseks).",
                    "default": "markdown"
                },
                "cluster_topics": {
                    "type": "boolean",
                    "description": "Kui true, tuvastab ja grupeerib samateemalised uudised (kui mitu väljaannet kajastavad sama sündmust) kokku ühiste teemaplokkidena.",
                    "default": False
                }
            }
        },
        "annotations": {
            "title": "Lugemata uudiste pärimine",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "search_news",
        "description": "Otsib artikleid pealkirja või allika nime järgi. Kasutaja märksõnafiltrid rakendatakse automaatselt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Otsingusõna või fraas."
                },
                "limit": {
                    "type": "integer",
                    "description": "Maksimaalne tulemuste arv (vaikimisi 10, max 30).",
                    "default": 10
                },
                "unread_only": {
                    "type": "boolean",
                    "description": "Kas otsida ainult lugemata artiklite hulgast (vaikimisi false).",
                    "default": False
                },
                "format": {
                    "type": "string",
                    "enum": ["markdown", "json"],
                    "description": "Väljundi vorming: 'markdown' (vaikimisi) või 'json' (masintöödeldav JSON massiiv).",
                    "default": "markdown"
                }
            },
            "required": ["query"]
        },
        "annotations": {
            "title": "Uudiste otsing",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "read_article_fulltext",
        "description": "Tõmbab turvaliselt veebist artikli puhta täisteksti (eemaldades reklaamid, menüüd ja bännerid) süvaanalüüsiks või kokkuvõtte tegemiseks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_id": {
                    "type": "integer",
                    "description": "Artikli ID Lugeja andmebaasis."
                },
                "url": {
                    "type": "string",
                    "description": "Artikli täielik veebiaadress (kui article_id puudub)."
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Maksimaalne tagastatavate tähemärkide arv (vaikimisi 8000, 0 = piiramatu). Väldib kontekstiakna ületäitumist.",
                    "default": 8000
                },
                "lead_only": {
                    "type": "boolean",
                    "description": "Kui true, tagastab ainult artikli sissejuhatuse / esimesed lõigud kiireks tutvumiseks.",
                    "default": False
                }
            }
        },
        "annotations": {
            "title": "Artikli täisteksti lugemine",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True
        }
    },
    {
        "name": "get_read_later",
        "description": "Tagastab artiklid kasutaja 'Loe hiljem' nimekirjast.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maksimaalne artiklite arv (vaikimisi 20, max 50).",
                    "default": 20
                }
            }
        },
        "annotations": {
            "title": "Loe hiljem nimekirja pärimine",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "mark_as_read",
        "description": "Märgib antud ID-dega artiklid andmebaasis loetuks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Artiklite ID-de massiiv, mida loetuks märkida."
                }
            },
            "required": ["article_ids"]
        },
        "annotations": {
            "title": "Artiklite märkimine loetuks",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "save_read_later",
        "description": "Salvestab artikli kasutaja 'Loe hiljem' nimekirja.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_id": {
                    "type": "integer",
                    "description": "Artikli ID, mida hiljem lugemiseks salvestada."
                }
            },
            "required": ["article_id"]
        },
        "annotations": {
            "title": "Artikli salvestamine Loe hiljem nimekirja",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "remove_read_later",
        "description": "Eemaldab artikli kasutaja 'Loe hiljem' nimekirjast ja kustutab selle andmebaasist.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_id": {
                    "type": "integer",
                    "description": "Artikli ID, mida hiljem lugemise nimekirjast eemaldada (kustutab artikli andmebaasist)."
                },
                "article_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "Valikuline mitme artikli ID-de nimekiri, mida korraga eemaldada ja kustutada."
                }
            }
        },
        "annotations": {
            "title": "Artikli eemaldamine Loe hiljem nimekirjast ja kustutamine",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "list_sources",
        "description": "Tagastab kasutaja tellitud uudisallikad, nende sildid ja lugemata uudiste arvud.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tag": {
                    "type": "string",
                    "description": "Valikuline sildi filter (nt 'tehnoloogia')."
                }
            }
        },
        "annotations": {
            "title": "Tellitud allikate nimekiri",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "add_source",
        "description": "Lisab kasutajale uue uudisallika (RSS/Atom voo, JSON-voo nagu Reddit .json või veebilehe), määrab valikulised sildid ja käivitab selle esmase sünkroonimise.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Allika veebiaadress (RSS/Atom voo URL, JSON-voo URL nagu Reddit .json või veebileht)."
                },
                "name": {
                    "type": "string",
                    "description": "Valikuline allika nimi. Kui puudub, tuvastatakse automaatselt."
                },
                "tags": {
                    "type": "string",
                    "description": "Valikulised sildid komadega eraldatult (nt 'uudised,tehnoloogia')."
                },
                "force": {
                    "type": "boolean",
                    "description": "Valikuline (vaikimisi false). Kui true, salvestab allika ka siis, kui esmasel kontrollil artikleid ei leitud.",
                    "default": False
                }
            },
            "required": ["url"]
        },
        "annotations": {
            "title": "Uudisallika lisamine",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True
        }
    },
    {
        "name": "remove_source",
        "description": "Kustutab allika ja kõik sellega seotud artiklid kasutaja profiilist.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {
                    "type": "integer",
                    "description": "Kustutatava uudisallika ID."
                }
            },
            "required": ["source_id"]
        },
        "annotations": {
            "title": "Uudisallika kustutamine",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "add_keyword_filter",
        "description": "Lisab uue ignoreeritava märksõna musta nimekirja (pealkirjade filter).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "Ignoreeritav märksõna (kuni 80 tähemärki)."
                }
            },
            "required": ["keyword"]
        },
        "annotations": {
            "title": "Märksõnafiltri lisamine",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "add_keyword_filters",
        "description": "Lisab mitu ignoreeritavat märksõna korraga musta nimekirja.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keywords": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Märksõnade loend, mida lisada musta nimekirja."
                }
            },
            "required": ["keywords"]
        },
        "annotations": {
            "title": "Mitme märksõnafiltri lisamine",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "remove_keyword_filter",
        "description": "Eemaldab märksõna kasutaja mustast nimekirjast kas ID või märksõna teksti järgi.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filter_id": {
                    "type": "integer",
                    "description": "Kustutatava filtri ID."
                },
                "keyword": {
                    "type": "string",
                    "description": "Kustutatav märksõna tekstina (kui filter_id puudub)."
                }
            }
        },
        "annotations": {
            "title": "Märksõnafiltri eemaldamine",
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "list_keyword_filters",
        "description": "Tagastab kasutaja aktiivsed märksõnafiltrid (must nimekiri).",
        "inputSchema": {
            "type": "object",
            "properties": {}
        },
        "annotations": {
            "title": "Märksõnafiltrite nimekiri",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "refresh_feeds",
        "description": "Käivitab kasutaja kõigi tellitud uudisvoogude taustavärskenduse.",
        "inputSchema": {
            "type": "object",
            "properties": {}
        },
        "annotations": {
            "title": "Uudisvoogude sünkroonimine",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True
        }
    },
    {
        "name": "mark_all_as_read",
        "description": "Märgib korraga loetuks kõik või valitud kriteeriumitele (sildi, allika või vanuse järgi) vastavad lugemata artiklid.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tag": {
                    "type": "string",
                    "description": "Valikuline sildi kitsendus (nt 'tehnoloogia'). Märgib loetuks vaid selle sildiga allikate uudised."
                },
                "source_id": {
                    "type": "integer",
                    "description": "Valikuline konkreetse uudisallika ID."
                },
                "older_than_hours": {
                    "type": "integer",
                    "description": "Valikuline vanusepiirang tundides. Märgib loetuks ainult artiklid, mis on vanemad kui antud tundide arv (nt 24 või 48)."
                }
            }
        },
        "annotations": {
            "title": "Kõigi või filtreeritud uudiste märkimine loetuks",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "update_source",
        "description": "Uuendab olemasoleva uudisallika nime, silte või veebiaadressi ilma allikat ja artiklite ajalugu kustutamata.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_id": {
                    "type": "integer",
                    "description": "Muudetava allika ID."
                },
                "name": {
                    "type": "string",
                    "description": "Valikuline uus allika nimi."
                },
                "tags": {
                    "type": "string",
                    "description": "Valikulised uued sildid komadega eraldatult (nt 'uudised, tehnoloogia')."
                },
                "url": {
                    "type": "string",
                    "description": "Valikuline uus voo aadress (kui allika URL on muutunud)."
                }
            },
            "required": ["source_id"]
        },
        "annotations": {
            "title": "Uudisallika muutmine",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "get_system_status",
        "description": "Tagastab süsteemi ja allikate tervisekontrolli ülevaate: allikate koguarv, lugemata uudised, 'Loe hiljem' maht, viimase sünkroonimise aeg ja mittetöötavad/tühjad uudisallikad.",
        "inputSchema": {
            "type": "object",
            "properties": {}
        },
        "annotations": {
            "title": "Süsteemi ja allikate tervisekontroll",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False
        }
    },
    {
        "name": "preview_source",
        "description": "Testib ja eelvaatab uudisvoogu või veebilehte enne selle tellimist ilma andmebaasi salvestamata. Tagastab voo nime, tüübi (RSS/JSON/HTML), leitud artiklite arvu ja kuni 3 näidispealkirja.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Testitava veebilehe või voo URL."
                }
            },
            "required": ["url"]
        },
        "annotations": {
            "title": "Allika eelvaade ja testimine",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True
        }
    }
]

RESOURCES = [
    {
        "uri": "lugeja://feed/unread",
        "name": "Viimased lugemata uudised",
        "description": "Reaalajas loend kasutaja viimastest lugemata uudistest.",
        "mimeType": "text/plain"
    },
    {
        "uri": "lugeja://feed/read-later",
        "name": "Loe hiljem nimekiri",
        "description": "Kasutaja poolt salvestatud artiklid hilisemaks lugemiseks.",
        "mimeType": "text/plain"
    },
    {
        "uri": "lugeja://sources",
        "name": "Tellitud uudisallikad",
        "description": "Kasutaja tellitud RSS ja veebiallikate nimekiri koos siltidega.",
        "mimeType": "text/plain"
    },
    {
        "uri": "lugeja://filters",
        "name": "Aktiivsed märksõnafiltrid",
        "description": "Kasutaja aktiivne pealkirjade märksõnade must nimekiri.",
        "mimeType": "text/plain"
    },
    {
        "uri": "lugeja://status",
        "name": "Süsteemi ja allikate tervis",
        "description": "Ülevaade allikatest, lugemata uudiste mahust ja mittetöötavatest voogudest.",
        "mimeType": "text/plain"
    }
]

RESOURCE_TEMPLATES = [
    {
        "uriTemplate": "lugeja://tags/{tag}/unread",
        "name": "Lugemata uudised sildi järgi",
        "description": "Tagastab konkreetse sildiga (nt 'tehnoloogia' või 'uudised') lugemata artiklid.",
        "mimeType": "text/plain"
    },
    {
        "uriTemplate": "lugeja://sources/{source_id}/articles",
        "name": "Allika viimased uudised",
        "description": "Tagastab konkreetse uudisallika (ID järgi) viimased artiklid.",
        "mimeType": "text/plain"
    },
    {
        "uriTemplate": "lugeja://articles/{article_id}/content",
        "name": "Artikli puhas täistekst",
        "description": "Tagastab konkreetse artikli (ID järgi) puhta loetava täisteksti.",
        "mimeType": "text/plain"
    }
]

PROMPTS = [
    {
        "name": "daily_briefing",
        "description": "Koostab tänahommikuse uudiste ülevaate: koondab olulisemad teemad ja teeb lühikokkuvõtte.",
        "arguments": [
            {
                "name": "tag",
                "description": "Valikuline sildi kitsendus (nt 'uudised', 'tehnoloogia', 'ai')",
                "required": False
            },
            {
                "name": "hours_ago",
                "description": "Valikuline ajaline piirang tundides (vaikimisi viimased 24h)",
                "required": False
            }
        ]
    },
    {
        "name": "topic_digest",
        "description": "Otsib ja analüüsib uudiseid konkreetsel teemal ning võrdleb allikate kajastust.",
        "arguments": [
            {
                "name": "topic",
                "description": "Uudisteema märksõna (nt 'tehisintellekt', 'julgeolek', 'majandus')",
                "required": True
            }
        ]
    },
    {
        "name": "clean_feed_inbox",
        "description": "Analüüsib viimaseid uudiseid, tuvastab müra, kollase meedia ja klikisööda mustreid ning soovitab uusi märksõnafiltreid.",
        "arguments": []
    },
    {
        "name": "curate_tags",
        "description": "Vaatab üle kõik kasutaja tellitud allikad ja soovitab optimaalseid, loogilisi silte allikate organiseerimiseks.",
        "arguments": []
    },
    {
        "name": "fact_check_digest",
        "description": "Võtab kindla uudissündmuse ja võrdleb erinevate väljaannete kajastusi (faktilised erinevused, toon, rõhuasetused).",
        "arguments": [
            {
                "name": "event_topic",
                "description": "Võrreldav uudissündmus või teema (nt 'valitsuse pressikonverents')",
                "required": True
            }
        ]
    }
]

# ==============================================================================
# Autentimine
# ==============================================================================

def authenticate_mcp_request(req):
    """
    Tuvastab kasutaja Bearer tokeni alusel.
    Toetab:
    1. Header: Authorization: Bearer <token>
    2. URL parameeter: ?token=<token> või ?key=<token>
    """
    token = None
    auth_header = req.headers.get('Authorization', '')
    if auth_header.startswith('Bearer '):
        token = auth_header[7:].strip()
    elif not token:
        token = req.args.get('token') or req.args.get('key')

    if not token:
        return None

    import lugeja

    # 1. Kontrolli keskkonnamuutujat MCP_API_KEY (kui Railway / .env on määratud)
    env_mcp_key = os.environ.get('MCP_API_KEY', '').strip()
    if env_mcp_key and secrets.compare_digest(token, env_mcp_key):
        conn = lugeja.get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, username, email, is_admin FROM users WHERE is_admin = 1 ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                cursor.execute("SELECT id, username, email, is_admin FROM users ORDER BY id ASC LIMIT 1")
                row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    # 2. Kontrolli kasutaja api_token veergu andmebaasis
    conn = lugeja.get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, email, is_admin FROM users WHERE api_token = ? LIMIT 1", (token,))
        row = cursor.fetchone()
        return dict(row) if row else None
    except Exception:
        return None
    finally:
        conn.close()

def generate_user_mcp_token(user_id: int, rotate: bool = False) -> str | None:
    """Tagastab või genereerib kasutajale unikaalse MCP ligipääsutokeni (None, kui kasutajat ei eksisteeri)."""
    import lugeja
    conn = lugeja.get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, api_token FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        if not rotate and row['api_token']:
            return row['api_token']
        new_token = "lugeja_mcp_" + secrets.token_hex(20)
        cursor.execute("UPDATE users SET api_token = ? WHERE id = ?", (new_token, user_id))
        conn.commit()
        return new_token
    finally:
        conn.close()

# ==============================================================================
# Tööriistade Täideviimine (Tool Execution)
# ==============================================================================

def execute_tool(tool_name: str, args: dict, user: dict) -> tuple[str, bool]:
    """
    Käivitab MCP tööriista ja tagastab (vastuse_tekst, is_error).
    """
    import lugeja
    user_id = user['id']

    try:
        if tool_name == "get_unread_news":
            # 1. Parameetrite turvaline ja robustne valideerimine (väldib krahhe None/tüübi vigade korral)
            try:
                raw_limit = args.get('limit')
                limit = min(max(int(raw_limit if raw_limit is not None else 30), 1), 200)
            except (ValueError, TypeError):
                limit = 30

            try:
                raw_offset = args.get('offset')
                offset = max(int(raw_offset if raw_offset is not None else 0), 0)
            except (ValueError, TypeError):
                offset = 0

            limit_per_source = args.get('limit_per_source')
            if limit_per_source is not None and not isinstance(limit_per_source, bool):
                try:
                    limit_per_source = max(1, min(int(limit_per_source), 50))
                except (ValueError, TypeError):
                    limit_per_source = None
            else:
                limit_per_source = None

            raw_hours = args.get('hours_ago')
            hours_ago = None
            if raw_hours is not None and not isinstance(raw_hours, bool):
                try:
                    hours_ago = max(1, int(raw_hours))
                except (ValueError, TypeError):
                    hours_ago = None

            output_format = (args.get('format') or 'markdown').strip().lower()
            if output_format not in ('markdown', 'json'):
                output_format = 'markdown'

            cluster_topics = bool(args.get('cluster_topics', False))
            tag = (args.get('tag') or '').strip().lower()
            raw_source_id = args.get('source_id')
            source_id = None
            if raw_source_id is not None and not isinstance(raw_source_id, bool):
                try:
                    source_id = int(raw_source_id)
                except (ValueError, TypeError):
                    source_id = None

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')

                where_clauses = ["s.user_id = ?", "a.is_read = 0"]
                params = [user_id]

                if tag:
                    where_clauses.append("instr(',' || replace(s.tags, ' ', '') || ',', ',' || ? || ',') > 0")
                    params.append(tag.strip().lower().replace(' ', ''))
                if source_id is not None:
                    where_clauses.append("a.source_id = ?")
                    params.append(source_id)

                if hours_ago is not None:
                    cutoff = (datetime.now(lugeja.TALLINN_TZ) - timedelta(hours=hours_ago)).strftime('%Y-%m-%d %H:%M:%S')
                    where_clauses.append("a.published_at >= ?")
                    params.append(cutoff)

                if kw_conditions:
                    where_clauses.extend(kw_conditions)
                    params.extend(kw_params)

                where_sql = " AND ".join(where_clauses)

                # 1. Lugemata artiklite üldarv
                count_sql = f"""
                    SELECT COUNT(*)
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE {where_sql}
                """
                cursor.execute(count_sql, list(params))
                count_row = cursor.fetchone()
                total_unread = count_row[0] if count_row else 0

                # 2. Artiklite pärimine
                if total_unread == 0:
                    rows = []
                elif limit_per_source:
                    where_sub = where_sql.replace('a.', 'a2.')
                    query_sql = f"""
                        SELECT a.id, a.title, a.url, a.published_at, a.source_name, a.source_tags
                        FROM (
                            SELECT a2.id, a2.source_id, a2.title, a2.url, a2.published_at,
                                   s.name as source_name, s.tags as source_tags,
                                   ROW_NUMBER() OVER (PARTITION BY a2.source_id ORDER BY a2.published_at DESC, a2.id DESC) as rn
                            FROM articles a2
                            JOIN sources s ON a2.source_id = s.id
                            WHERE {where_sub}
                        ) a
                        WHERE a.rn <= ?
                        ORDER BY a.published_at DESC, a.id DESC
                        LIMIT ? OFFSET ?
                    """
                    exec_params = list(params) + [limit_per_source, limit, offset]
                    cursor.execute(query_sql, exec_params)
                    rows = cursor.fetchall()
                else:
                    query_sql = f"""
                        SELECT a.id, a.title, a.url, a.published_at, s.name as source_name, s.tags as source_tags
                        FROM articles a
                        JOIN sources s ON a.source_id = s.id
                        WHERE {where_sql}
                        ORDER BY a.published_at DESC, a.id DESC
                        LIMIT ? OFFSET ?
                    """
                    exec_params = list(params) + [limit, offset]
                    cursor.execute(query_sql, exec_params)
                    rows = cursor.fetchall()
            finally:
                conn.close()

            articles = [dict(r) for r in rows]
            articles = lugeja.filter_articles_by_keywords(articles, user_keywords)

            # JSON väljund
            if output_format == "json":
                next_off = (offset + len(rows)) if (len(rows) == limit and (offset + len(rows)) < total_unread) else None
                if cluster_topics:
                    clusters = cluster_articles(articles)
                    res_obj = {
                        "total_unread": total_unread,
                        "displayed": len(articles),
                        "offset": offset,
                        "next_offset": next_off,
                        "clusters_count": len(clusters),
                        "clusters": [
                            {
                                "main_title": c['main_article']['title'],
                                "articles_count": len(c['all_articles']),
                                "articles": c['all_articles']
                            }
                            for c in clusters
                        ]
                    }
                else:
                    res_obj = {
                        "total_unread": total_unread,
                        "displayed": len(articles),
                        "offset": offset,
                        "next_offset": next_off,
                        "articles": articles
                    }
                return json.dumps(res_obj, ensure_ascii=False, indent=2), False

            # Markdown väljund
            if total_unread == 0:
                return "Lugemata artikleid ei leitud.", False

            if not articles:
                if len(rows) == limit:
                    next_offset = offset + len(rows)
                    return (
                        f"Antud vahemikus (offset={offset}) filtreeriti märksõnade tõttu kõik {len(rows)} artiklit välja.\n"
                        f"👉 Järgmiste uudiste vaatamiseks jätka lehitsemist: offset={next_offset}, limit={limit}",
                        False
                    )
                return f"Antud leheküljel (offset={offset}) rohkem lugemata artikleid ei leitud. Andmebaasis on kokku {total_unread} lugemata artiklit.", False

            start_num = offset + 1
            end_num = offset + len(articles)
            per_src_note = f", kuni {limit_per_source} artiklit allika kohta" if limit_per_source else ""
            hours_note = f", viimased {hours_ago}h" if hours_ago else ""

            if cluster_topics:
                clusters = cluster_articles(articles)
                result_lines = [
                    f"Leitud {len(articles)} lugemata artiklit {len(clusters)} teemaplokis (kuvatud {start_num}–{end_num}{per_src_note}{hours_note}; andmebaasis kokku {total_unread} lugemata artiklit):"
                ]
                for idx, c in enumerate(clusters, 1):
                    main_art = c['main_article']
                    tag_str = f" [{main_art.get('source_tags')}]" if main_art.get('source_tags') else ""
                    result_lines.append(
                        f"### Teema {idx}: {main_art['title']}\n"
                        f"- [ID: {main_art['id']}] {main_art['source_name']}{tag_str} | Aeg: {main_art['published_at']}\n"
                        f"  Link: {main_art['url']}"
                    )
                    for rel in c['related']:
                        rel_tag = f" [{rel.get('source_tags')}]" if rel.get('source_tags') else ""
                        result_lines.append(
                            f"  ↳ Seotud kajastus: [ID: {rel['id']}] {rel['source_name']}{rel_tag}: \"{rel['title']}\" ({rel['url']})"
                        )
            else:
                result_lines = [
                    f"Leitud {len(articles)} lugemata artiklit (kuvatud {start_num}–{end_num}{per_src_note}{hours_note}; andmebaasis kokku {total_unread} lugemata artiklit):"
                ]
                for art in articles:
                    tag_str = f" [{art.get('source_tags')}]" if art.get('source_tags') else ""
                    result_lines.append(
                        f"- [ID: {art['id']}] {art['title']}\n"
                        f"  Allikas: {art['source_name']}{tag_str} | Aeg: {art['published_at']}\n"
                        f"  Link: {art['url']}"
                    )

            if len(rows) == limit and (offset + len(rows)) < total_unread:
                next_offset = offset + len(rows)
                result_lines.append(
                    f"👉 Järgmiste lugemata uudiste pärimiseks kasuta: offset={next_offset}, limit={limit}"
                )

            return "\n\n".join(result_lines), False

        elif tool_name == "search_news":
            query = (args.get('query') or '').strip()
            if not query:
                return "Viga: Otsingusõna on kohustuslik.", True

            try:
                raw_lim = args.get('limit')
                limit = min(max(int(raw_lim if raw_lim is not None else 10), 1), 30)
            except (ValueError, TypeError):
                limit = 10

            unread_only = bool(args.get('unread_only', False))
            output_format = (args.get('format') or 'markdown').strip().lower()
            if output_format not in ('markdown', 'json'):
                output_format = 'markdown'

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')

                escaped_q = lugeja.escape_sql_like(query)
                sql = """
                    SELECT a.id, a.title, a.url, a.published_at, a.is_read, a.is_read_later,
                           s.name as source_name, s.tags as source_tags
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE s.user_id = ?
                      AND (a.title LIKE ? ESCAPE '\\' OR s.name LIKE ? ESCAPE '\\')
                """
                params = [user_id, f"%{escaped_q}%", f"%{escaped_q}%"]

                if unread_only:
                    sql += " AND a.is_read = 0"

                if kw_conditions:
                    sql += " AND " + " AND ".join(kw_conditions)
                    params.extend(kw_params)

                sql += " ORDER BY a.published_at DESC LIMIT ?"
                params.append(limit * 2)

                cursor.execute(sql, params)
                rows = cursor.fetchall()
            finally:
                conn.close()

            articles = [dict(r) for r in rows]
            articles = lugeja.filter_articles_by_keywords(articles, user_keywords)[:limit]

            if output_format == "json":
                return json.dumps({
                    "query": query,
                    "count": len(articles),
                    "articles": articles
                }, ensure_ascii=False, indent=2), False

            if not articles:
                return f"Päringule '{query}' vastavaid artikleid ei leitud.", False

            result_lines = [f"Otsingu '{query}' tulemused ({len(articles)} tk):"]
            for art in articles:
                status = "Loetud" if art.get('is_read') else "Lugemata"
                if art.get('is_read_later'):
                    status += ", Salvestatud hiljem"
                tag_str = f" [{art.get('source_tags')}]" if art.get('source_tags') else ""
                result_lines.append(
                    f"- [ID: {art['id']}] {art['title']}\n"
                    f"  Allikas: {art['source_name']}{tag_str} ({status}) | Aeg: {art['published_at']}\n"
                    f"  Link: {art['url']}"
                )
            return "\n\n".join(result_lines), False

        elif tool_name == "read_article_fulltext":
            article_id = args.get('article_id')
            url = args.get('url')

            if not url and article_id:
                try:
                    aid = int(article_id)
                except (ValueError, TypeError):
                    return f"Vigane artikli ID: {article_id}", True
                conn = lugeja.get_db_connection()
                try:
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT a.title, a.url, s.name as source_name
                        FROM articles a
                        JOIN sources s ON a.source_id = s.id
                        WHERE a.id = ? AND s.user_id = ?
                    """, (aid, user_id))
                    row = cursor.fetchone()
                finally:
                    conn.close()
                if not row:
                    return f"Artiklit ID-ga {article_id} ei leitud.", True
                url = row['url']

            if not url:
                return "Viga: Määra kas 'article_id' või 'url'.", True

            # Vahemälu kontroll
            with _fulltext_cache_lock:
                cached = _fulltext_cache.get(url)
                if cached and (time.time() - cached.get('cached_at', 0) < _FULLTEXT_CACHE_TTL):
                    extracted = cached['data']
                else:
                    extracted = None

            if extracted is None:
                extracted = parser.extract_article_content(url)
                if extracted['success']:
                    with _fulltext_cache_lock:
                        now = time.time()
                        # Eemalda aegunud vahemälukirjed
                        expired = [k for k, v in list(_fulltext_cache.items()) if now - v.get('cached_at', 0) >= _FULLTEXT_CACHE_TTL]
                        for k in expired:
                            _fulltext_cache.pop(k, None)
                        if len(_fulltext_cache) >= _FULLTEXT_CACHE_MAX:
                            oldest_k = min(_fulltext_cache.keys(), key=lambda k: _fulltext_cache[k].get('cached_at', 0))
                            _fulltext_cache.pop(oldest_k, None)
                        _fulltext_cache[url] = {'data': extracted, 'cached_at': now}

            if not extracted['success']:
                return f"Sisu hankimine ebaõnnestus: {extracted['error']}", True

            raw_text = extracted.get('text', '').strip()
            lead_only = bool(args.get('lead_only', False))
            raw_max_chars = args.get('max_chars')
            if raw_max_chars is not None and not isinstance(raw_max_chars, bool):
                try:
                    max_chars = max(0, int(raw_max_chars))
                except (ValueError, TypeError):
                    max_chars = 8000
            else:
                max_chars = 8000

            if lead_only:
                paragraphs = [p.strip() for p in raw_text.split('\n\n') if p.strip()]
                body_text = "\n\n".join(paragraphs[:3]) if paragraphs else raw_text
                truncated_note = " *(ainult sissejuhatus / juhtlõigud)*"
            else:
                body_text = raw_text
                truncated_note = ""

            if max_chars > 0 and len(body_text) > max_chars:
                body_text = body_text[:max_chars] + f"\n\n... [Tekst lühendatud mahupiirangu ({max_chars} tähemärki) tõttu]"

            res = f"# {extracted['title']}{truncated_note}\n\n**Allika link:** {extracted['url']}\n\n---\n\n{body_text}"
            return res, False

        elif tool_name == "get_read_later":
            try:
                raw_lim = args.get('limit')
                limit = min(max(int(raw_lim if raw_lim is not None else 20), 1), 50)
            except (ValueError, TypeError):
                limit = 20

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT a.id, a.title, a.url, a.published_at, s.name as source_name, s.tags as source_tags
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE s.user_id = ? AND a.is_read_later = 1
                    ORDER BY a.published_at DESC LIMIT ?
                """, (user_id, limit))
                rows = cursor.fetchall()
            finally:
                conn.close()

            articles = [dict(r) for r in rows]
            if not articles:
                return "'Loe hiljem' nimekiri on tühi.", False

            lines = [f"Salvestatud 'Loe hiljem' artiklid ({len(articles)} tk):"]
            for art in articles:
                tag_str = f" [{art.get('source_tags')}]" if art.get('source_tags') else ""
                lines.append(f"- [ID: {art['id']}] {art['title']} ({art['source_name']}{tag_str})\n  Link: {art['url']}")
            return "\n\n".join(lines), False

        elif tool_name == "mark_as_read":
            article_ids = args.get('article_ids', [])
            if not article_ids or not isinstance(article_ids, list):
                return "Viga: 'article_ids' peab olema numbrite nimekiri.", True

            valid_ids = [int(i) for i in article_ids if str(i).isdigit()]
            if not valid_ids:
                return "Kehtivaid artiklite ID-sid ei edastatud.", True

            valid_ids = valid_ids[:500]

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                placeholders = ','.join(['?'] * len(valid_ids))

                # Leiame seotud allikad enne uuendamist kärpimise jaoks (AGENTS.md: max 250 loetud lugu allika kohta)
                cursor.execute(f"""
                    SELECT DISTINCT source_id FROM articles
                    WHERE id IN ({placeholders})
                      AND is_read = 0
                      AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """, valid_ids + [user_id])
                source_rows = cursor.fetchall()
                affected_source_ids = [
                    r['source_id'] if hasattr(r, 'keys') else r[0]
                    for r in source_rows
                ]

                sql = f"""
                    UPDATE articles
                    SET is_read = 1
                    WHERE id IN ({placeholders})
                      AND is_read = 0
                      AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """
                cursor.execute(sql, valid_ids + [user_id])
                affected = cursor.rowcount if (hasattr(cursor, 'rowcount') and cursor.rowcount != -1) else len(valid_ids)

                for s_id in affected_source_ids:
                    lugeja.prune_unread_articles(cursor, s_id)

                conn.commit()
            finally:
                conn.close()

            if affected == 0:
                return "Ühtegi artiklit ei märgitud loetuks (kontrolli, kas artiklite ID-d kuuluvad sulle või olid juba loetud).", False
            return f"Edukalt märgitud loetuks {affected} artiklit.", False

        elif tool_name == "save_read_later":
            article_id = args.get('article_id')
            if not article_id:
                return "Viga: 'article_id' on kohustuslik.", True

            try:
                aid = int(article_id)
            except (ValueError, TypeError):
                return f"Vigane artikli ID: {article_id}", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE articles
                    SET is_read_later = 1
                    WHERE id = ? AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """, (aid, user_id))
                affected = cursor.rowcount if (hasattr(cursor, 'rowcount') and cursor.rowcount != -1) else 1
                conn.commit()
            finally:
                conn.close()

            if affected == 0:
                return f"Artiklit ID-ga {article_id} ei leitud sinu allikate hulgast.", True
            return f"Artikkel ID {article_id} lisatud 'Loe hiljem' nimekirja.", False

        elif tool_name == "remove_read_later":
            article_id = args.get('article_id')
            article_ids = args.get('article_ids')

            target_ids = []
            if article_id is not None:
                try:
                    target_ids.append(int(article_id))
                except (ValueError, TypeError):
                    pass
            if isinstance(article_ids, list):
                for i in article_ids:
                    try:
                        target_ids.append(int(i))
                    except (ValueError, TypeError):
                        pass
            target_ids = [tid for tid in dict.fromkeys(target_ids) if tid > 0][:100]

            if not target_ids:
                return "Viga: 'article_id' või 'article_ids' on kohustuslik.", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                placeholders = ','.join(['?'] * len(target_ids))
                cursor.execute(f"""
                    SELECT a.id, a.source_id, a.url, a.title
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.id IN ({placeholders}) AND s.user_id = ? AND a.is_read_later = 1
                """, target_ids + [user_id])
                rows = cursor.fetchall()

                if not rows:
                    if len(target_ids) == 1:
                        return f"Artiklit ID-ga {target_ids[0]} ei leitud sinu 'Loe hiljem' nimekirjast.", True
                    return "Ühtegi antud ID-dega artiklit ei leitud sinu 'Loe hiljem' nimekirjast.", True

                found_ids = [r['id'] for r in rows]
                found_placeholders = ','.join(['?'] * len(found_ids))

                cursor.execute(f"""
                    INSERT OR IGNORE INTO deleted_articles (source_id, url)
                    SELECT source_id, url FROM articles
                    WHERE id IN ({found_placeholders})
                """, found_ids)
                cursor.execute(f"DELETE FROM articles WHERE id IN ({found_placeholders})", found_ids)

                conn.commit()
            finally:
                conn.close()

            if len(found_ids) == 1 and len(target_ids) == 1:
                return f"Artikkel ID {found_ids[0]} edukalt eemaldatud (kustutatud) 'Loe hiljem' nimekirjast.", False

            msg = f"Edukalt eemaldatud (kustutatud) 'Loe hiljem' nimekirjast {len(found_ids)} artiklit."
            missing_ids = [tid for tid in target_ids if tid not in found_ids]
            if missing_ids:
                msg += f" (Vahele jäetud puuduvad või mittesobivad ID-d: {missing_ids})"
            return msg, False

        elif tool_name == "list_sources":
            tag = (args.get('tag') or '').strip().lower()
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')
                join_kw_clause = (" AND " + " AND ".join(kw_conditions)) if kw_conditions else ""

                sql = f"""
                    SELECT s.id, s.name, s.url, s.tags,
                           COUNT(CASE WHEN a.is_read = 0 THEN 1 END) as unread_count
                    FROM sources s
                    LEFT JOIN articles a ON s.id = a.source_id{join_kw_clause}
                    WHERE s.user_id = ?
                """
                params = list(kw_params) + [user_id]
                if tag:
                    sql += " AND instr(',' || replace(s.tags, ' ', '') || ',', ',' || ? || ',') > 0"
                    params.append(tag.strip().lower().replace(' ', ''))

                sql += " GROUP BY s.id ORDER BY s.name COLLATE NOCASE ASC"
                cursor.execute(sql, params)
                rows = cursor.fetchall()
            finally:
                conn.close()

            sources = [dict(r) for r in rows]
            if not sources:
                return "Tellitud allikaid ei leitud.", False

            lines = [f"Kasutaja tellitud allikad ({len(sources)} tk):"]
            for s in sources:
                tags_str = f" [sildid: {s.get('tags')}]" if s.get('tags') else ""
                lines.append(f"- [ID: {s['id']}] {s['name']}{tags_str} — Lugemata: {s['unread_count']} tk\n  Voog: {s['url']}")
            return "\n\n".join(lines), False

        elif tool_name == "add_source":
            url = (args.get('url') or '').strip()
            name = (args.get('name') or '').strip()
            tags = lugeja.clean_tags(args.get('tags', ''))
            force = bool(args.get('force', False))

            if not url:
                return "Viga: 'url' on kohustuslik.", True

            if not url.startswith(('http://', 'https://')):
                url = 'https://' + url

            if not parser.is_safe_url(url):
                return "Viga: Lubamatu või sisevõrgu veebiaadress.", True

            try:
                meta = parser.discover_source(url)
            except Exception as disc_err:
                from urllib.parse import urlparse
                parsed = urlparse(url)
                domain = parsed.netloc.replace('www.', '')
                name_parts = domain.split('.')
                default_name = name_parts[0].capitalize() if name_parts else domain
                meta = {
                    'name': default_name,
                    'url': url,
                    'is_rss': False,
                    'logo_url': f"https://www.google.com/s2/favicons?domain={domain}&sz=64",
                    'articles_count': 0,
                    'is_dynamic_js': False,
                    'fetch_error': str(disc_err),
                    'suggested_rss_url': None
                }

            final_name = name if name else (meta.get('name') or url)
            final_url = meta.get('url') or url
            final_logo = meta.get('logo_url')
            is_rss = 1 if meta.get('is_rss') else 0

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id FROM sources WHERE user_id = ? AND url = ?", (user_id, final_url))
                if cursor.fetchone():
                    return "See allikas või URL on juba lisatud.", True

                if not force:
                    warning = lugeja.build_source_discovery_warning(meta)
                    if warning:
                        msg = f"Allikat ei lisatud: {warning['error']}"
                        if warning.get('suggested_rss_url'):
                            msg += (
                                f" Samalt domeenilt leiti töötav üldine uudisvoog: {warning['suggested_rss_url']} "
                                "— soovi korral paku seda kasutajale või lisa see aadress."
                            )
                        else:
                            msg += " Palun teavita kasutajat ja proovi leida väljaande ametlik uudisvoog (RSS või JSON)."
                        return msg, True

                cursor.execute("""
                    INSERT INTO sources (user_id, name, url, is_rss, logo_url, tags)
                    VALUES (?, ?, ?, ?, ?, ?)
                    RETURNING id
                """, (user_id, final_name, final_url, is_rss, final_logo, tags))
                ret_row = cursor.fetchone()
                source_id = ret_row[0] if ret_row else cursor.lastrowid
                conn.commit()
            except Exception as e:
                err_str = str(e).lower()
                if 'unique' in err_str or 'already exists' in err_str:
                    return "See allikas või URL on juba lisatud.", True
                return f"Viga allika lisamisel: {str(e)}", True
            finally:
                conn.close()

            threading.Thread(
                target=lugeja.refresh_all_sources,
                args=(source_id, True, user_id),
                daemon=True
            ).start()

            tag_info = f" Siltidega: [{tags}]." if tags else ""
            return f"Uudisallikas '{final_name}' (ID: {source_id}) edukalt lisatud!{tag_info} Esmast sünkroonimist alustati taustal.", False

        elif tool_name == "remove_source":
            source_id = args.get('source_id')
            if not source_id:
                return "Viga: 'source_id' on kohustuslik.", True

            try:
                sid = int(source_id)
            except (ValueError, TypeError):
                return f"Vigane allika ID: {source_id}", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name FROM sources WHERE id = ? AND user_id = ?", (sid, user_id))
                source = cursor.fetchone()
                if not source:
                    return f"Allikat ID-ga {sid} ei leitud sinu kontolt.", True

                src_name = source['name']
                cursor.execute("DELETE FROM deleted_articles WHERE source_id = ?", (sid,))
                cursor.execute("DELETE FROM articles WHERE source_id = ?", (sid,))
                cursor.execute("DELETE FROM sources WHERE id = ? AND user_id = ?", (sid, user_id))
                conn.commit()
            finally:
                conn.close()

            return f"Allikas '{src_name}' (ID: {sid}) ja sellega seotud artiklid on edukalt kustutatud.", False

        elif tool_name == "add_keyword_filter":
            keyword = (args.get('keyword') or '').strip()
            if not keyword:
                return "Viga: 'keyword' on kohustuslik.", True
            if len(keyword) > 80:
                return "Viga: Märksõna pikkus võib olla maksimaalselt 80 tähemärki.", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id, keyword FROM keyword_filters WHERE user_id = ?", (user_id,))
                rows = cursor.fetchall()
                if len(rows) >= 50:
                    return "Viga: Maksimaalne märksõnade limiit (50) on saavutatud.", True

                for r in rows:
                    ex = r['keyword'] if hasattr(r, 'keys') else r[1]
                    if str(ex).strip().casefold() == keyword.casefold():
                        return f"Märksõna '{keyword}' on juba lisatud.", False

                cursor.execute("INSERT INTO keyword_filters (user_id, keyword) VALUES (?, ?)", (user_id, keyword))
                conn.commit()
            finally:
                conn.close()

            return f"Märksõna '{keyword}' lisatud musta nimekirja.", False

        elif tool_name == "add_keyword_filters":
            raw_kws = args.get('keywords', [])
            if not isinstance(raw_kws, list) or not raw_kws:
                return "Viga: 'keywords' peab olema mittetühi tekstide nimekiri.", True

            conn = lugeja.get_db_connection()
            added = 0
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT keyword FROM keyword_filters WHERE user_id = ?", (user_id,))
                existing = {(str(r['keyword']) if hasattr(r, 'keys') else str(r[0])).strip().casefold() for r in cursor.fetchall()}

                for item in raw_kws:
                    kw = str(item).strip()
                    if not kw or len(kw) > 80 or kw.casefold() in existing or len(existing) >= 50:
                        continue
                    cursor.execute("INSERT INTO keyword_filters (user_id, keyword) VALUES (?, ?)", (user_id, kw))
                    existing.add(kw.casefold())
                    added += 1

                conn.commit()
            finally:
                conn.close()

            return f"Musta nimekirja lisati {added} uut märksõna. Kokku on aktiivseid filtreid {len(existing)}.", False

        elif tool_name == "remove_keyword_filter":
            filter_id = args.get('filter_id')
            keyword = (args.get('keyword') or '').strip()

            if not filter_id and not keyword:
                return "Viga: Määra kas 'filter_id' või 'keyword'.", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                if filter_id:
                    try:
                        fid = int(filter_id)
                    except (ValueError, TypeError):
                        return f"Vigane filtri ID: {filter_id}", True
                    cursor.execute("SELECT id, keyword FROM keyword_filters WHERE id = ? AND user_id = ?", (fid, user_id))
                    row = cursor.fetchone()
                else:
                    cursor.execute("SELECT id, keyword FROM keyword_filters WHERE user_id = ?", (user_id,))
                    rows = cursor.fetchall()
                    row = None
                    kw_cf = keyword.casefold()
                    for r in rows:
                        k_val = r['keyword'] if hasattr(r, 'keys') else r[1]
                        if str(k_val).strip().casefold() == kw_cf:
                            row = r
                            break

                if not row:
                    return "Märksõnafiltrit ei leitud sinu nimekirjast.", True

                found_id = row['id'] if hasattr(row, 'keys') else row[0]
                found_kw = row['keyword'] if hasattr(row, 'keys') else row[1]
                cursor.execute("DELETE FROM keyword_filters WHERE id = ? AND user_id = ?", (found_id, user_id))
                conn.commit()
            finally:
                conn.close()

            return f"Märksõna '{found_kw}' edukalt eemaldatud.", False

        elif tool_name == "list_keyword_filters":
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                filters = lugeja.get_user_keyword_filters(cursor, user_id)
            finally:
                conn.close()

            if not filters:
                return "Kasutajal pole ühtegi aktiivset märksõnafiltrit.", False

            lines = [f"Aktiivsed märksõnafiltrid ({len(filters)} tk):"]
            for f in filters:
                lines.append(f"- [ID: {f['id']}] {f['keyword']}")
            return "\n".join(lines), False

        elif tool_name == "refresh_feeds":
            new_count = lugeja.refresh_all_sources(user_id=user_id)
            return f"Uudistevoog värskendatud! Lisati {new_count} uut artiklit.", False

        elif tool_name == "mark_all_as_read":
            tag = (args.get('tag') or '').strip().lower()
            raw_source_id = args.get('source_id')
            source_id = None
            if raw_source_id is not None and not isinstance(raw_source_id, bool):
                try:
                    source_id = int(raw_source_id)
                except (ValueError, TypeError):
                    source_id = None

            raw_older = args.get('older_than_hours')
            older_than_hours = None
            if raw_older is not None and not isinstance(raw_older, bool):
                try:
                    older_than_hours = max(1, int(raw_older))
                except (ValueError, TypeError):
                    older_than_hours = None

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                where_clauses = ["is_read = 0"]
                params = []

                if source_id is not None:
                    where_clauses.append("source_id = ? AND source_id IN (SELECT id FROM sources WHERE user_id = ?)")
                    params.extend([source_id, user_id])
                if tag:
                    clean_tag = tag.replace(' ', '')
                    where_clauses.append("""
                        source_id IN (
                            SELECT id FROM sources
                            WHERE user_id = ? AND instr(',' || replace(tags, ' ', '') || ',', ',' || ? || ',') > 0
                        )
                    """)
                    params.extend([user_id, clean_tag])
                if source_id is None and not tag:
                    where_clauses.append("source_id IN (SELECT id FROM sources WHERE user_id = ?)")
                    params.append(user_id)

                if older_than_hours is not None:
                    cutoff = (datetime.now(lugeja.TALLINN_TZ) - timedelta(hours=older_than_hours)).strftime('%Y-%m-%d %H:%M:%S')
                    where_clauses.append("published_at <= ?")
                    params.append(cutoff)

                where_sql = " AND ".join(where_clauses)

                # 1. Leiame ainult need allikad, kus on reaalselt uuendatavaid artikleid
                cursor.execute(f"SELECT DISTINCT source_id FROM articles WHERE {where_sql}", params)
                source_rows = cursor.fetchall()
                affected_sources = [
                    r['source_id'] if hasattr(r, 'keys') else r[0]
                    for r in source_rows
                ]

                # 2. Uuendame artiklid loetuks
                cursor.execute(f"UPDATE articles SET is_read = 1 WHERE {where_sql}", params)
                raw_affected = getattr(cursor, 'rowcount', None)
                affected = raw_affected if (raw_affected is not None and raw_affected >= 0) else len(affected_sources)

                # 3. Kärbime AINULT reaalselt puudutatud allikaid (säästab Turso pilves tarbetuid HTTPS päringuid)
                for sid in affected_sources:
                    lugeja.prune_unread_articles(cursor, sid)

                conn.commit()
            finally:
                conn.close()

            details = []
            if tag:
                details.append(f"sildiga '{tag}'")
            if source_id:
                details.append(f"allikast ID {source_id}")
            if older_than_hours:
                details.append(f"vanemad kui {older_than_hours}h")
            scope_str = (" (" + ", ".join(details) + ")") if details else ""
            return f"Edukalt märgitud loetuks {affected} artiklit{scope_str}.", False

        elif tool_name == "update_source":
            source_id = args.get('source_id')
            if not source_id:
                return "Viga: 'source_id' on kohustuslik.", True

            try:
                sid = int(source_id)
            except (ValueError, TypeError):
                return f"Vigane allika ID: {source_id}", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id, name, url, is_rss, logo_url, tags FROM sources WHERE id = ? AND user_id = ?", (sid, user_id))
                row = cursor.fetchone()
                if not row:
                    return f"Allikat ID-ga {sid} ei leitud sinu kontolt.", True
                current_src = dict(row)
            finally:
                conn.close()

            new_name = (args.get('name') or '').strip() or current_src['name']
            new_tags = lugeja.clean_tags(args.get('tags')) if 'tags' in args and args['tags'] is not None else current_src['tags']
            new_url = (args.get('url') or '').strip()

            url_changed = False
            final_url = current_src['url']
            final_logo = current_src['logo_url']
            is_rss = current_src['is_rss']

            if new_url and new_url != current_src['url']:
                if not new_url.startswith(('http://', 'https://')):
                    new_url = 'https://' + new_url
                if not parser.is_safe_url(new_url):
                    return "Viga: Lubamatu või sisevõrgu veebiaadress.", True

                conn = lugeja.get_db_connection()
                try:
                    cursor = conn.cursor()
                    cursor.execute("SELECT id FROM sources WHERE user_id = ? AND url = ? AND id != ?", (user_id, new_url, sid))
                    if cursor.fetchone():
                        return "See veebiaadress on juba teise allika poolt kasutusel.", True
                finally:
                    conn.close()

                try:
                    meta = parser.discover_source(new_url)
                    final_url = meta.get('url') or new_url
                    is_rss = 1 if meta.get('is_rss') else 0
                    if meta.get('logo_url'):
                        sanitized_logo = parser.sanitize_image_url(meta['logo_url'], final_url)
                        if sanitized_logo:
                            final_logo = sanitized_logo
                except Exception:
                    final_url = new_url
                url_changed = True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE sources
                    SET name = ?, url = ?, is_rss = ?, logo_url = ?, tags = ?
                    WHERE id = ? AND user_id = ?
                """, (new_name, final_url, is_rss, final_logo, new_tags, sid, user_id))
                conn.commit()
            except Exception as e:
                err_str = str(e).lower()
                if 'unique' in err_str or 'already exists' in err_str:
                    return f"Allika aadress '{final_url}' on juba teise tellimuse poolt kasutusel.", True
                return f"Viga allika uuendamisel: {str(e)}", True
            finally:
                conn.close()

            if url_changed:
                threading.Thread(
                    target=lugeja.refresh_all_sources,
                    args=(sid, True, user_id),
                    daemon=True
                ).start()

            tags_info = f" | Sildid: [{new_tags}]" if new_tags else " | Sildid puuduvad"
            url_info = f" | Uus URL: {final_url}" if url_changed else ""
            return f"Uudisallikas '{new_name}' (ID: {sid}) edukalt uuendatud!{tags_info}{url_info}", False

        elif tool_name == "get_system_status":
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')
                join_kw_clause = (" AND " + " AND ".join(kw_conditions)) if kw_conditions else ""

                cursor.execute("SELECT COUNT(*) FROM sources WHERE user_id = ?", (user_id,))
                total_sources = cursor.fetchone()[0] or 0

                cursor.execute("SELECT MAX(last_polled_at) FROM sources WHERE user_id = ?", (user_id,))
                lp_row = cursor.fetchone()
                last_polled_at = lp_row[0] if lp_row and lp_row[0] else "Pole veel sünkroonitud"

                unread_sql = f"""
                    SELECT COUNT(a.id)
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE s.user_id = ? AND a.is_read = 0{join_kw_clause}
                """
                cursor.execute(unread_sql, [user_id] + list(kw_params))
                total_unread = cursor.fetchone()[0] or 0

                rl_sql = f"""
                    SELECT COUNT(a.id)
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE s.user_id = ? AND a.is_read_later = 1{join_kw_clause}
                """
                cursor.execute(rl_sql, [user_id] + list(kw_params))
                total_read_later = cursor.fetchone()[0] or 0

                cursor.execute("""
                    SELECT s.id, s.name, s.url, s.tags, s.last_polled_at, COUNT(a.id) as art_count
                    FROM sources s
                    LEFT JOIN articles a ON s.id = a.source_id
                    WHERE s.user_id = ?
                    GROUP BY s.id
                    HAVING art_count = 0
                """, (user_id,))
                empty_sources = [dict(r) for r in cursor.fetchall()]
            finally:
                conn.close()

            is_refreshing = (user_id in lugeja.active_user_refreshes) or lugeja.global_is_refreshing
            db_engine = "Turso (libSQL pilv)" if lugeja.IS_TURSO else "Kohalik SQLite (WAL)"

            lines = [
                "📊 Lugeja Süsteemi ja Konto Staatus:",
                f"- Tellitud allikaid: {total_sources} tk",
                f"- Lugemata uudiseid (filtrid arvestatud): {total_unread} tk",
                f"- 'Loe hiljem' salvestatud: {total_read_later} tk",
                f"- Aktiivseid pealkirjade märksõnafiltreid: {len(user_keywords)} tk",
                f"- Viimane sünkroonimine: {last_polled_at}",
                f"- Sünkroonimise olek: {'Aktiivne (taustal uuendatakse)' if is_refreshing else 'Ootel / valmis'}",
                f"- Andmebaasi mootor: {db_engine}"
            ]

            if empty_sources:
                lines.append(f"\n⚠️ Tähelepanu — {len(empty_sources)} allikal pole ühtegi artiklit (võivad olla aegunud või vajada voo aadressi muutmist):")
                for es in empty_sources:
                    t_str = f" [{es.get('tags')}]" if es.get('tags') else ""
                    lines.append(f"  • [ID: {es['id']}] {es['name']}{t_str} — {es['url']}")

            return "\n".join(lines), False

        elif tool_name == "preview_source":
            url = (args.get('url') or '').strip()
            if not url:
                return "Viga: 'url' on kohustuslik.", True

            if not url.startswith(('http://', 'https://')):
                url = 'https://' + url

            if not parser.is_safe_url(url):
                return "Viga: Lubamatu või sisevõrgu veebiaadress.", True

            try:
                meta = parser.discover_source(url)
            except Exception as disc_err:
                meta = {
                    'name': url,
                    'url': url,
                    'is_rss': False,
                    'articles_count': 0,
                    'is_dynamic_js': False,
                    'fetch_error': str(disc_err),
                    'suggested_rss_url': None
                }

            articles = []
            try:
                articles = parser.fetch_articles(meta.get('url') or url, meta.get('is_rss', False))
            except Exception:
                pass

            feed_type = "Struktureeritud voog (RSS/Atom või JSON)" if meta.get('is_rss') else "Veebileht (HTML kraapimine)"
            lines = [
                f"🔍 Uudisallika eelvaade: '{meta.get('name') or url}'",
                f"- Tüüp: {feed_type}",
                f"- Kanooniline URL: {meta.get('url') or url}",
                f"- Leitud artiklite koguarv: {len(articles)} tk"
            ]

            if meta.get('is_dynamic_js'):
                lines.append("- ⚠️ Hoiatus: Tuvastati kliendipoolne JavaScript / SPA kest, tavaline HTML kraapimine ei pruugi artikleid leida.")
            if meta.get('suggested_rss_url'):
                lines.append(f"- 💡 Soovitus: Lehelt leiti toimiv alternatiivne uudisvoog: {meta['suggested_rss_url']}")

            if articles:
                lines.append("\nViimased näidisartiklid:")
                for art in articles[:3]:
                    pub_str = f" ({art['published_at']})" if art.get('published_at') else ""
                    lines.append(f"  • {art['title']}{pub_str}\n    {art['url']}")
            else:
                lines.append("\nArtikleid ei õnnestunud eelvaates leida.")

            return "\n".join(lines), False

        return f"Tundmatu tööriist '{tool_name}'.", True

    except Exception as e:
        traceback.print_exc()
        return f"Viga tööriista käivitamisel: {str(e)}", True

# ==============================================================================
# JSON-RPC 2.0 Töötleja (Single ja Batch päringud)
# ==============================================================================

def handle_single_rpc(data: dict, user: dict) -> dict | None:
    """Töötleb ühe JSON-RPC 2.0 päringu ja tagastab vastuse või None (notifikatsiooni puhul)."""
    if not isinstance(data, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request: kehatu päring"}
        }

    req_id = data.get('id')
    method = data.get('method')
    params = data.get('params') or {}

    # Teavitused (Notifications) ei oota JSON-RPC standardi kohaselt kunagi vastust
    if (method and method.startswith("notifications/")) or (req_id is None and method):
        return None

    if not method:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request: 'method' väli puudub"}
        }

    # 1. initialize
    if method == "initialize":
        client_version = params.get('protocolVersion', MCP_PROTOCOL_VERSION)
        chosen_version = client_version if client_version in SUPPORTED_VERSIONS else MCP_PROTOCOL_VERSION

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": chosen_version,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False}
                },
                "serverInfo": {
                    "name": "lugeja-mcp",
                    "version": "1.0.0"
                },
                "instructions": (
                    "Lugeja on personaalne uudiste koondaja. Kasuta tööriistu kasutaja lugemata uudiste pärimiseks, "
                    "otsinguks ja artiklite täisteksti kraapimiseks. Ära kunagi kasuta tööriistu mark_as_read, "
                    "mark_all_as_read ega save_read_later automaatselt, välja arvatud juhul, kui kasutaja seda otseselt ja selgesõnaliselt palub."
                )
            }
        }

    # 2. ping
    elif method == "ping":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {}
        }

    # 3. tools/list
    elif method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": TOOLS
            }
        }

    # 4. tools/call
    elif method == "tools/call":
        tool_name = params.get('name')
        args = params.get('arguments') or {}
        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: 'name' väli puudub"}
            }

        text_result, is_error = execute_tool(tool_name, args, user)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": text_result
                    }
                ],
                "isError": is_error
            }
        }

    # 5. resources/list
    elif method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "resources": RESOURCES
            }
        }

    # 5b. resources/templates/list
    elif method == "resources/templates/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "resourceTemplates": RESOURCE_TEMPLATES
            }
        }

    # 6. resources/read
    elif method == "resources/read":
        uri = (params.get('uri') or '').strip()
        tag_m = re.match(r"^lugeja://tags/([^/]+)/unread$", uri)
        src_m = re.match(r"^lugeja://sources/(\d+)/articles$", uri)
        art_m = re.match(r"^lugeja://articles/(\d+)/content$", uri)

        if uri == "lugeja://feed/unread":
            text, _ = execute_tool("get_unread_news", {"limit": 20}, user)
        elif uri == "lugeja://feed/read-later":
            text, _ = execute_tool("get_read_later", {"limit": 20}, user)
        elif uri == "lugeja://sources":
            text, _ = execute_tool("list_sources", {}, user)
        elif uri == "lugeja://filters":
            text, _ = execute_tool("list_keyword_filters", {}, user)
        elif uri == "lugeja://status":
            text, _ = execute_tool("get_system_status", {}, user)
        elif tag_m:
            matched_tag = unquote(tag_m.group(1))
            text, _ = execute_tool("get_unread_news", {"tag": matched_tag, "limit": 30}, user)
        elif src_m:
            matched_sid = int(src_m.group(1))
            text, _ = execute_tool("get_unread_news", {"source_id": matched_sid, "limit": 30}, user)
        elif art_m:
            matched_aid = int(art_m.group(1))
            text, _ = execute_tool("read_article_fulltext", {"article_id": matched_aid}, user)
        else:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32002, "message": f"Tundmatu ressurss: {uri}"}
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "text/plain",
                        "text": text
                    }
                ]
            }
        }

    # 7. prompts/list
    elif method == "prompts/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "prompts": PROMPTS
            }
        }

    # 8. prompts/get
    elif method == "prompts/get":
        name = params.get('name')
        p_args = params.get('arguments') or {}
        if name == "daily_briefing":
            tag_filter = f" sildiga '{p_args.get('tag')}'" if p_args.get('tag') else ""
            hours = p_args.get('hours_ago')
            hours_filter = f" viimase {hours} tunni jooksul" if hours else ""
            prompt_text = (
                f"Palun koosta mulle tänahommikune uudiste ülevaade Lugejast{tag_filter}{hours_filter}.\n"
                f"1. Kasuta tööriista 'get_unread_news' (kui uudiseid on palju, kasuta cluster_topics=True või suuremat limiiti nt limit=50..100 ning tasakaalustatud pildi saamiseks limit_per_source=5..10).\n"
                f"2. Vajadusel loe täpsemat sisu tööriistaga 'read_article_fulltext'.\n"
                f"3. Eemalda klikisööt ja kollane meedia, too välja 3-5 peamist teemat ja lühikokkuvõtted.\n"
                f"4. Küsi, kas soovid need artiklid loetuks märkida (nt tööriistaga 'mark_all_as_read')."
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "description": "Hommikune uudiste ülevaade",
                    "messages": [
                        {
                            "role": "user",
                            "content": {"type": "text", "text": prompt_text}
                        }
                    ]
                }
            }
        elif name == "topic_digest":
            topic = p_args.get('topic', '')
            prompt_text = (
                f"Uuri ja analüüsi teemat '{topic}' minu uudistevoo põhjal:\n"
                f"1. Otsi artikleid tööriistaga 'search_news' päringuga '{topic}'.\n"
                f"2. Vali kõige asjakohasemad lood ja loe nende sisu tööriistaga 'read_article_fulltext'.\n"
                f"3. Koosta objektiivne kokkuvõte, võrreldes erinevate allikate vaatenurki."
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "description": f"Teema '{topic}' analüüs",
                    "messages": [
                        {
                            "role": "user",
                            "content": {"type": "text", "text": prompt_text}
                        }
                    ]
                }
            }
        elif name == "clean_feed_inbox":
            prompt_text = (
                "Palun analüüsi minu viimaseid lugemata uudiseid ja aita puhastada uudistevoogu:\n"
                "1. Kasuta tööriista 'get_unread_news' (nt limit=50, cluster_topics=True), et saada ülevaade värsketest artiklitest.\n"
                "2. Tuvasta klikisööt, kollane meedia, tühiteemad või korduvad reklaamartiklid.\n"
                "3. Too välja leitud müramustrid ning paku kasutajale 3-7 konkreetset märksõna musta nimekirja lisamiseks.\n"
                "4. Küsi kasutajalt kinnitust enne 'add_keyword_filters' tööriista käivitamist."
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "description": "Uudistevoo müra analüüs ja filtrite soovitused",
                    "messages": [
                        {"role": "user", "content": {"type": "text", "text": prompt_text}}
                    ]
                }
            }
        elif name == "curate_tags":
            prompt_text = (
                "Vaata üle kõik minu tellitud uudisallikad ja aita neid loogiliselt sildistada:\n"
                "1. Kasuta tööriista 'list_sources', et näha kõiki tellitud uudisallikaid ja nende praeguseid silte.\n"
                "2. Tuvasta allikad, millel sildid puuduvad või on ebaühtlased.\n"
                "3. Tee ettepanek selgeks sildistussüsteemiks (nt 'uudised', 'tehnoloogia', 'majandus', 'kohalik', 'arvamus').\n"
                "4. Kasutaja nõusolekul rakenda uued sildid tööriistaga 'update_source'."
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "description": "Allikate auditeerimine ja siltide korrastamine",
                    "messages": [
                        {"role": "user", "content": {"type": "text", "text": prompt_text}}
                    ]
                }
            }
        elif name == "fact_check_digest":
            event_topic = p_args.get('event_topic', '')
            prompt_text = (
                f"Võta uudissündmus '{event_topic}' ja analüüsi, kuidas erinevad väljaanded seda kajastavad:\n"
                f"1. Otsi selle teemaga seotud artikleid tööriistaga 'search_news' päringuga '{event_topic}'.\n"
                f"2. Vali mitme erineva väljaande artiklid ja loe nende sisu tööriistaga 'read_article_fulltext'.\n"
                f"3. Koosta võrdlev analüüs: millistes faktides allikad ühtivad, kus esineb lahknevusi ning millised on erinevad rõhuasetused ja toonid."
            )
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "description": f"Sündmuse '{event_topic}' võrdlev analüüs",
                    "messages": [
                        {"role": "user", "content": {"type": "text", "text": prompt_text}}
                    ]
                }
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32602, "message": f"Tundmatu prompt: {name}"}
        }

    # Tundmatu meetod
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Meetodit '{method}' ei leitud."}
    }

# ==============================================================================
# HTTP Marsruut /mcp (Streamable HTTP Transport)
# ==============================================================================

@mcp_bp.route('/mcp', methods=['GET', 'POST', 'OPTIONS'])
def mcp_endpoint():
    # CORS Preflight päringud
    if request.method == 'OPTIONS':
        return handle_mcp_preflight()

    # MCP autentimise kontroll
    user = authenticate_mcp_request(request)
    if not user:
        import lugeja
        base_url = lugeja.get_trusted_base_url()
        has_auth = bool(request.headers.get('Authorization') or request.args.get('token') or request.args.get('key'))
        err_part = 'error="invalid_token", ' if has_auth else ''
        err_body = {
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32001,
                "message": "Unauthorized: puudub või vigane Bearer token."
            }
        }
        resp = jsonify(err_body)
        resp.status_code = 401
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['WWW-Authenticate'] = f'Bearer realm="Lugeja MCP", {err_part}resource_metadata="{base_url}/.well-known/oauth-protected-resource", scope="read write"'
        return resp

    # GET päring autentitud kasutajale: teenuse staatus ja info
    if request.method == 'GET':
        info = {
            "status": "ok",
            "service": "Lugeja MCP Server",
            "transport": "streamable-http",
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "supportedVersions": SUPPORTED_VERSIONS,
            "endpoints": {
                "mcp": "/mcp"
            },
            "tools_count": len(TOOLS),
            "auth": "Authenticated"
        }
        resp = jsonify(info)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        return resp

    # POST päring: JSON-RPC 2.0

    try:
        req_json = request.get_json(force=True, silent=True)
    except Exception:
        req_json = None

    if req_json is None:
        resp = jsonify({
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32700, "message": "Parse error: vigane JSON"}
        })
        resp.status_code = 400
        resp.headers['Access-Control-Allow-Origin'] = '*'
        return resp

    # Toeta nii üksikuid päringuid kui ka JSON-RPC batch päringuid
    if isinstance(req_json, list):
        batch_responses = []
        for single_req in req_json:
            res = handle_single_rpc(single_req, user)
            if res is not None:
                batch_responses.append(res)
        resp = jsonify(batch_responses)
    else:
        single_res = handle_single_rpc(req_json, user)
        if single_res is None:
            # Notifikatsioon, vastust ei oodata
            resp = Response(status=204)
        else:
            resp = jsonify(single_res)

    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Content-Type'] = 'application/json'
    resp.headers['MCP-Protocol-Version'] = MCP_PROTOCOL_VERSION
    return resp

# ==============================================================================
# OAuth 2.1 & RFC 8414 Server (Google Gemini ja teiste OAuth klientide jaoks)
# ==============================================================================

_oauth_lock = threading.Lock()
_oauth_codes = {}    # code -> {'user_id': int, 'code_challenge': str, 'code_challenge_method': str, 'expires_at': float, 'redirect_uri': str}
_oauth_clients = {}  # client_id -> {'client_name': str, 'client_secret': str, 'redirect_uris': list}

def revoke_user_oauth_codes(user_id: int):
    """Tühistab kõik antud kasutajale kuuluvad ootel OAuth 2.1 autoriseerimiskoodid."""
    with _oauth_lock:
        for code in [k for k, v in list(_oauth_codes.items()) if v.get('user_id') == user_id]:
            _oauth_codes.pop(code, None)


def _cleanup_oauth_storage():
    """Eemaldab aegunud autoriseerimiskoodid ja piirab registreeritud klientide mälu lõimekindlalt."""
    now = time.time()
    with _oauth_lock:
        expired = [k for k, v in list(_oauth_codes.items()) if v.get('expires_at', 0) < now]
        for k in expired:
            _oauth_codes.pop(k, None)
        if len(_oauth_clients) > 200:
            for k in list(_oauth_clients.keys())[:50]:
                _oauth_clients.pop(k, None)

def verify_pkce(code_verifier: str, code_challenge: str, method: str = 'S256') -> bool:
    """Kontrollib RFC 7636 PKCE koodi vastavust turvaliselt."""
    if not code_challenge or not code_verifier:
        return False
    if method == 'plain':
        return secrets.compare_digest(code_verifier, code_challenge)
    try:
        digest = hashlib.sha256(code_verifier.encode('ascii')).digest()
        computed = base64.urlsafe_b64encode(digest).decode('ascii').rstrip('=')
        return secrets.compare_digest(computed, code_challenge)
    except Exception:
        return False

@mcp_bp.route('/.well-known/oauth-authorization-server', methods=['GET', 'OPTIONS'])
@mcp_bp.route('/.well-known/openid-configuration', methods=['GET', 'OPTIONS'])
def oauth_discovery():
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    import lugeja
    base = lugeja.get_trusted_base_url()
    resp = jsonify({
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "response_types_supported": ["code", "token"],
        "grant_types_supported": ["authorization_code", "client_credentials"],
        "code_challenge_methods_supported": ["S256", "plain"],
        "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post", "none"],
        "scopes_supported": ["read", "write"]
    })
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp

@mcp_bp.route('/.well-known/oauth-protected-resource', methods=['GET', 'OPTIONS'])
@mcp_bp.route('/.well-known/oauth-protected-resource/mcp', methods=['GET', 'OPTIONS'])
def oauth_protected_resource():
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    import lugeja
    base = lugeja.get_trusted_base_url()
    resp = jsonify({
        "resource": f"{base}/mcp",
        "authorization_servers": [base],
        "scopes_supported": ["read", "write"]
    })
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp

@mcp_bp.route('/oauth/register', methods=['POST', 'OPTIONS'])
def oauth_register():
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    _cleanup_oauth_storage()
    data = request.get_json(silent=True) or {}
    client_id = "gemini_" + secrets.token_hex(16)
    client_secret = secrets.token_hex(24)
    client_name = data.get('client_name') or 'Google Gemini'
    redirect_uris = data.get('redirect_uris') or []

    with _oauth_lock:
        _oauth_clients[client_id] = {
            'client_name': client_name,
            'client_secret': client_secret,
            'redirect_uris': redirect_uris
        }

    resp = jsonify({
        "client_id": client_id,
        "client_secret": client_secret,
        "client_name": client_name,
        "redirect_uris": redirect_uris,
        "grant_types": ["authorization_code"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none"
    })
    resp.status_code = 201
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp

@mcp_bp.route('/oauth/authorize', methods=['GET', 'POST'])
def oauth_authorize():
    import lugeja
    _cleanup_oauth_storage()
    base = lugeja.get_trusted_base_url()

    params = request.args if request.method == 'GET' else request.form
    client_id = (params.get('client_id') or '').strip()
    redirect_uri = (params.get('redirect_uri') or '').strip()
    state = params.get('state') or ''
    code_challenge = params.get('code_challenge') or ''
    code_challenge_method = params.get('code_challenge_method') or 'S256'

    if not client_id:
        return "Viga: client_id parameeter puudub.", 400

    if len(client_id) > 256 or any(c in client_id for c in '\r\n\0'):
        return "Viga: vigane client_id parameeter.", 400

    if not redirect_uri:
        return "Viga: redirect_uri parameeter puudub.", 400

    if not code_challenge:
        return "Viga: code_challenge (PKCE) on OAuth 2.1 nõuete kohaselt kohustuslik.", 400

    if code_challenge_method not in ('S256', 'plain'):
        return "Viga: toetatud code_challenge_method on S256 või plain.", 400

    parsed_redirect = urlparse(redirect_uri)
    if parsed_redirect.scheme not in ('http', 'https') or not parsed_redirect.netloc:
        return "Viga: vigane redirect_uri protokoll või domeen.", 400

    if parsed_redirect.scheme == 'http' and parsed_redirect.hostname not in ('localhost', '127.0.0.1'):
        return "Viga: väline redirect_uri peab kasutama HTTPS protokolli.", 400

    if parsed_redirect.fragment:
        return "Viga: redirect_uri ei tohi sisaldada fragmenti (#).", 400

    cb_host = (parsed_redirect.hostname or '').lower()
    is_google_cb = cb_host in ('localhost', '127.0.0.1') or cb_host.endswith('.google.com') or cb_host == 'google.com'

    with _oauth_lock:
        registered_client = _oauth_clients.get(client_id)
        if not registered_client:
            # Dünaamiliselt registreerime kliendi (nt Google Gemini, Claude vms avalik PKCE klient)
            if ('gemini' in client_id.lower() or 'google' in client_id.lower()) and is_google_cb:
                app_title = "Google Gemini"
            else:
                app_title = f"AI MCP Klient ({cb_host})" if cb_host else "AI MCP Klient"
            registered_client = {
                'client_name': app_title,
                'client_secret': '',
                'redirect_uris': [redirect_uri]
            }
            _oauth_clients[client_id] = registered_client
        else:
            allowed_redirects = registered_client.get('redirect_uris') or []
            if allowed_redirects and redirect_uri not in allowed_redirects:
                if ('google' in client_id.lower() or 'gemini' in client_id.lower()) and is_google_cb:
                    allowed_redirects.append(redirect_uri)
                    registered_client['redirect_uris'] = allowed_redirects
                else:
                    return "Viga: redirect_uri ei kattu registreeritud aadressiga.", 400

    def _build_redirect(extra_params: dict):
        parsed = urlparse(redirect_uri)
        qs = dict(parse_qsl(parsed.query))
        qs.update(extra_params)
        return redirect(urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(qs), parsed.fragment)))

    current_user = lugeja.get_current_user()
    error_msg = ""

    if not session.get('oauth_csrf'):
        session['oauth_csrf'] = secrets.token_hex(20)

    if request.method == 'POST':
        action = request.form.get('action')
        submitted_csrf = request.form.get('csrf_token') or ''
        expected_csrf = session.get('oauth_csrf') or ''

        if action == 'cancel':
            params_to_return = {'error': 'access_denied'}
            if state:
                params_to_return['state'] = state
            return _build_redirect(params_to_return)

        if not expected_csrf or not secrets.compare_digest(submitted_csrf, expected_csrf):
            session['oauth_csrf'] = secrets.token_hex(20)
            error_msg = "Turvakontroll (CSRF) ebaõnnestus või seanss aegus. Palun kinnita uuesti."

        if not error_msg and not current_user:
            client_ip = lugeja.get_client_ip()
            if not lugeja.check_rate_limit(client_ip, 'oauth_login', max_requests=10, window_seconds=60):
                return "Liiga palju sisselogimiskatseid. Palun oota veidi ja proovi uuesti.", 429

            username = (request.form.get('username') or '').strip()
            password = request.form.get('password') or ''
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT id, username, password_hash, is_admin FROM users WHERE username = ? COLLATE NOCASE", (username,))
                row = cursor.fetchone()
                if row and lugeja.check_password_hash(row['password_hash'], password):
                    current_user = dict(row)
                    new_csrf = secrets.token_hex(20)
                    session.clear()
                    session.permanent = True
                    session['user_id'] = current_user['id']
                    session['username'] = current_user['username']
                    session['pwd_version'] = lugeja.get_pwd_version(row['password_hash'])
                    session['oauth_csrf'] = new_csrf
                else:
                    error_msg = "Vale kasutajanimi või parool!"
            finally:
                conn.close()

        if current_user and not error_msg:
            session.pop('oauth_csrf', None)
            auth_code = secrets.token_urlsafe(32)
            with _oauth_lock:
                _oauth_codes[auth_code] = {
                    'user_id': current_user['id'],
                    'client_id': client_id,
                    'code_challenge': code_challenge,
                    'code_challenge_method': code_challenge_method,
                    'expires_at': time.time() + 600,
                    'redirect_uri': redirect_uri
                }
            params_to_return = {
                'code': auth_code,
                'iss': base
            }
            if state:
                params_to_return['state'] = state
            return _build_redirect(params_to_return)

    username_display = current_user['username'] if current_user else None
    error_html = f'<div class="error-box">{html.escape(error_msg)}</div>' if error_msg else ''
    user_section = (
        f'<div class="user-info">Sisselogitud kasutaja: <strong>{html.escape(username_display)}</strong></div>'
        if username_display else
        '''<div class="form-group">
            <label for="username">Lugeja kasutajanimi</label>
            <input type="text" id="username" name="username" required autofocus>
          </div>
          <div class="form-group">
            <label for="password">Salasõna</label>
            <input type="password" id="password" name="password" required>
          </div>'''
    )

    client_id_esc = html.escape(client_id)
    redirect_uri_esc = html.escape(redirect_uri)
    code_challenge_esc = html.escape(code_challenge)
    code_challenge_method_esc = html.escape(code_challenge_method)
    state_esc = html.escape(state)
    csrf_esc = html.escape(session.get('oauth_csrf') or '')
    app_display_name = (registered_client.get('client_name') if registered_client else None) or "Google Gemini / AI MCP Klient"
    app_name_esc = html.escape(app_display_name)

    return f"""<!DOCTYPE html>
<html lang="et">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Lugeja — AI Volitamine</title>
  <style>
    body {{ background: #0F1511; color: #DEE4DE; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 20px; box-sizing: border-box; }}
    .card {{ background: #1B211D; border: 1px solid #303632; border-radius: 24px; padding: 32px 28px; max-width: 440px; width: 100%; box-shadow: 0 12px 36px rgba(0,0,0,0.6); }}
    .logo {{ display: flex; align-items: center; gap: 12px; margin-bottom: 24px; }}
    .logo-badge {{ width: 40px; height: 40px; background: #155229; color: #8BD69E; border-radius: 12px; display: flex; align-items: center; justify-content: center; font-weight: bold; font-size: 20px; }}
    .logo-text {{ font-size: 20px; font-weight: 700; color: #DEE4DE; }}
    h2 {{ color: #8BD69E; margin: 0 0 12px 0; font-size: 20px; font-weight: 600; }}
    p {{ color: #BFC9C0; font-size: 14px; line-height: 1.5; margin: 0 0 20px 0; }}
    .app-box {{ background: #171D19; border: 1px solid #303632; padding: 14px 16px; border-radius: 16px; margin-bottom: 20px; }}
    .app-box .title {{ font-size: 12px; color: #8B938D; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 4px; }}
    .app-box .name {{ font-size: 15px; font-weight: 600; color: #8BD69E; }}
    .user-info {{ background: #252B27; padding: 12px 16px; border-radius: 12px; font-size: 13px; color: #DEE4DE; margin-bottom: 24px; }}
    .form-group {{ margin-bottom: 16px; }}
    .form-group label {{ display: block; font-size: 13px; color: #BFC9C0; margin-bottom: 6px; }}
    .form-group input {{ width: 100%; padding: 12px 14px; background: #171D19; border: 1px solid #303632; border-radius: 12px; color: #DEE4DE; font-size: 16px; box-sizing: border-box; outline: none; }}
    .form-group input:focus {{ border-color: #8BD69E; }}
    .error-box {{ background: #561616; color: #FFB4AB; padding: 10px 14px; border-radius: 10px; font-size: 13px; margin-bottom: 16px; }}
    .btn-group {{ display: flex; gap: 12px; margin-top: 24px; }}
    .btn {{ flex: 1; padding: 14px; border-radius: 9999px; font-weight: 600; font-size: 14px; cursor: pointer; text-align: center; border: none; text-decoration: none; display: inline-flex; align-items: center; justify-content: center; }}
    .btn-primary {{ background: #8BD69E; color: #003919; }}
    .btn-primary:hover {{ background: #A0ECB2; }}
    .btn-secondary {{ background: #252B27; color: #DEE4DE; }}
    .btn-secondary:hover {{ background: #303632; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="logo">
      <div class="logo-badge">L</div>
      <div class="logo-text">Lugeja MCP</div>
    </div>
    <h2>Luba AI ligipääs uudistele</h2>
    <p>AI klient (nt Google Gemini) soovib ligipääsu sinu Lugeja uudistevoole, allikatele ja artiklitele.</p>
    
    <div class="app-box">
      <div class="title">Volitatav teenus</div>
      <div class="name">{app_name_esc}</div>
      <div class="subtitle" style="font-size: 12px; color: #8B938D; margin-top: 6px; word-break: break-all;">Tagasisuunamise aadress: <code style="color: #DEE4DE;">{redirect_uri_esc}</code></div>
    </div>

    {error_html}

    <form method="POST" action="/oauth/authorize">
      <input type="hidden" name="csrf_token" value="{csrf_esc}">
      <input type="hidden" name="client_id" value="{client_id_esc}">
      <input type="hidden" name="redirect_uri" value="{redirect_uri_esc}">
      <input type="hidden" name="code_challenge" value="{code_challenge_esc}">
      <input type="hidden" name="code_challenge_method" value="{code_challenge_method_esc}">
      <input type="hidden" name="state" value="{state_esc}">

      {user_section}

      <div class="btn-group">
        <button type="submit" name="action" value="cancel" class="btn btn-secondary">Tühista</button>
        <button type="submit" name="action" value="approve" class="btn btn-primary">Luba ligipääs</button>
      </div>
    </form>
  </div>
</body>
</html>"""

def extract_client_credentials(req):
    """
    Eraldab Client ID ja Client Secret HTTP Basic päisest või POST päringu kehast.
    RFC 6749 Section 2.3.1.
    """
    client_id = None
    client_secret = None

    # 1. HTTP Basic päis (nt Authorization: Basic base64(urlencode(client_id):urlencode(client_secret)))
    auth_header = req.headers.get('Authorization', '')
    if auth_header.startswith('Basic '):
        try:
            raw = base64.b64decode(auth_header[6:].strip()).decode('utf-8', errors='ignore')
            if ':' in raw:
                raw_id, raw_sec = raw.split(':', 1)
                client_id = unquote(raw_id)
                client_secret = unquote(raw_sec)
        except Exception:
            pass

    # 2. POST päringu keha (RFC 6749 keelab parameetrite lisamise päringu URL-i / Query Stringi)
    if not client_id or not client_secret:
        data = req.get_json(silent=True) if req.is_json else (req.form or {})
        client_id = client_id or data.get('client_id')
        client_secret = client_secret or data.get('client_secret')

    return (client_id or '').strip(), (client_secret or '').strip()

def authenticate_client_credentials(client_id: str, client_secret: str):
    """
    Tuvastab kasutaja või administraatori Client ID ja Client Secret alusel.
    Tagastab user sõnastiku või None.
    """
    if not client_secret:
        return None

    import lugeja

    # A. Globaalne administraatori võti (MCP_CLIENT_SECRET või MCP_API_KEY)
    env_mcp_key = os.environ.get('MCP_CLIENT_SECRET', '').strip() or os.environ.get('MCP_API_KEY', '').strip()
    if env_mcp_key and secrets.compare_digest(client_secret, env_mcp_key):
        conn = lugeja.get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT id, username, email, is_admin, api_token FROM users WHERE is_admin = 1 ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()
            if not row:
                cursor.execute("SELECT id, username, email, is_admin, api_token FROM users ORDER BY id ASC LIMIT 1")
                row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    # B. Kasutaja personaalne MCP api_token
    conn = lugeja.get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, email, is_admin, api_token FROM users WHERE api_token = ? AND api_token IS NOT NULL AND api_token != '' LIMIT 1", (client_secret,))
        row = cursor.fetchone()
        if row:
            user_dict = dict(row)
            if client_id:
                clean_cid = client_id.lower()
                if clean_cid.startswith('lugeja_'):
                    clean_cid = clean_cid[7:]
                allowed_cids = {'lugeja', 'lugeja-gemini', 'gemini', 'lugeja-mcp', '', user_dict['username'].lower()}
                with _oauth_lock:
                    in_oauth = client_id in _oauth_clients or clean_cid in _oauth_clients
                if clean_cid not in allowed_cids and not clean_cid.startswith('gemini') and not clean_cid.startswith('google') and not in_oauth:
                    return None
            return user_dict
    except Exception:
        pass
    finally:
        conn.close()

    return None

@mcp_bp.route('/oauth/token', methods=['POST', 'OPTIONS'])
def oauth_token():
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    _cleanup_oauth_storage()
    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = dict(request.form or {})
        if not data and request.values:
            data = dict(request.values)
        if not data and request.data:
            try:
                import json
                data = json.loads(request.data.decode('utf-8'))
            except Exception:
                try:
                    data = dict(parse_qsl(request.data.decode('utf-8')))
                except Exception:
                    pass

    grant_type = data.get('grant_type')
    if not grant_type:
        resp = jsonify({
            "error": "invalid_request",
            "error_description": "grant_type parameeter on kohustuslik"
        })
        resp.status_code = 400
        resp.headers['Access-Control-Allow-Origin'] = '*'
        return resp

    # 1. Masin-masin ja Gemini Client Credentials grant (RFC 6749 Section 4.4)
    if grant_type == 'client_credentials':
        client_id, client_secret = extract_client_credentials(request)
        user = authenticate_client_credentials(client_id, client_secret)
        if not user:
            resp = jsonify({
                "error": "invalid_client",
                "error_description": "Vigane Client ID või Client Secret"
            })
            resp.status_code = 401
            resp.headers['Access-Control-Allow-Origin'] = '*'
            resp.headers['WWW-Authenticate'] = 'Basic realm="Lugeja MCP OAuth"'
            return resp

        token = user.get('api_token')
        if not token:
            token = generate_user_mcp_token(user['id'], rotate=False)

        resp = jsonify({
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": 31536000,
            "scope": "read write"
        })
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    # 2. Autoriseerimiskoodi vahetus (Authorization Code Grant + PKCE)
    if grant_type == 'authorization_code':
        code = data.get('code')
        code_verifier = data.get('code_verifier')

        with _oauth_lock:
            entry = _oauth_codes.pop(code, None)

        if not entry or entry['expires_at'] < time.time():
            resp = jsonify({"error": "invalid_grant", "error_description": "Autoriseerimiskood on aegunud või kehtetu"})
            resp.status_code = 400
            resp.headers['Access-Control-Allow-Origin'] = '*'
            return resp

        req_redirect_uri = data.get('redirect_uri')
        if req_redirect_uri and entry.get('redirect_uri'):
            if req_redirect_uri != entry['redirect_uri']:
                resp = jsonify({"error": "invalid_grant", "error_description": "redirect_uri ei kattu"})
                resp.status_code = 400
                resp.headers['Access-Control-Allow-Origin'] = '*'
                return resp

        req_client_id = data.get('client_id')
        if req_client_id and entry.get('client_id') and req_client_id != entry['client_id']:
            resp = jsonify({"error": "invalid_grant", "error_description": "client_id ei kattu autoriseerimiskoodiga"})
            resp.status_code = 400
            resp.headers['Access-Control-Allow-Origin'] = '*'
            return resp

        # PKCE verifitseerimine (OAuth 2.1 standardi kohaselt kohustuslik)
        code_challenge = entry.get('code_challenge')
        code_challenge_method = entry.get('code_challenge_method') or 'S256'
        if not code_challenge or not code_verifier or not verify_pkce(code_verifier, code_challenge, code_challenge_method):
            resp = jsonify({"error": "invalid_grant", "error_description": "PKCE koodi verifitseerimine ebaõnnestus"})
            resp.status_code = 400
            resp.headers['Access-Control-Allow-Origin'] = '*'
            return resp

        user_id = entry['user_id']
        token = generate_user_mcp_token(user_id, rotate=False)
        if not token:
            resp = jsonify({"error": "invalid_grant", "error_description": "Kasutajakontot ei leitud"})
            resp.status_code = 400
            resp.headers['Access-Control-Allow-Origin'] = '*'
            return resp

        resp = jsonify({
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": 31536000,
            "scope": "read write"
        })
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    resp = jsonify({
        "error": "unsupported_grant_type",
        "error_description": "Toetatud on authorization_code ja client_credentials"
    })
    resp.status_code = 400
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp

@mcp_bp.route('/oauth/revoke', methods=['POST', 'OPTIONS'])
def oauth_revoke():
    if request.method == 'OPTIONS':
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = '*'
        return resp

    # RFC 7009 token revocation
    data = request.get_json(silent=True) or request.form or {}
    token_to_revoke = (data.get('token') or request.args.get('token') or '').strip()
    if token_to_revoke:
        import lugeja
        conn = lugeja.get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("UPDATE users SET api_token = NULL WHERE api_token = ?", (token_to_revoke,))
            conn.commit()
        finally:
            conn.close()

    resp = jsonify({"status": "revoked"})
    resp.headers['Access-Control-Allow-Origin'] = '*'
    return resp
