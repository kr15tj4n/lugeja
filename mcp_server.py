"""
Lugeja - Model Context Protocol (MCP) Server
Streamable HTTP Transport (JSON-RPC 2.0)
Spetsifikatsioon: 2025-03-26 / 2024-11-05 ühilduvusega
"""

import os
import json
import secrets
import traceback
from urllib.parse import urlparse
from flask import Blueprint, request, jsonify, Response
import parser

mcp_bp = Blueprint('mcp', __name__)

MCP_PROTOCOL_VERSION = "2025-03-26"
SUPPORTED_VERSIONS = ["2025-03-26", "2024-11-05"]

# ==============================================================================
# Tööriistade (Tools) Skeemid
# ==============================================================================

TOOLS = [
    {
        "name": "get_unread_news",
        "description": "Tagastab viimased lugemata uudised kasutaja tellitud allikatest. Kasutaja märksõnafiltrid rakendatakse automaatselt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Maksimaalne tagastatavate artiklite arv (vaikimisi 15, max 50).",
                    "default": 15
                },
                "category": {
                    "type": "string",
                    "description": "Valikuline kategooria filter (nt 'Uudised', 'Tehnoloogia')."
                },
                "source_id": {
                    "type": "integer",
                    "description": "Valikuline konkreetse uudisallika ID."
                }
            }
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
                }
            },
            "required": ["query"]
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
                }
            }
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
        }
    },
    {
        "name": "list_sources",
        "description": "Tagastab kasutaja tellitud allikad, kategooriad ja lugemata uudiste arvud.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Valikuline kategooria filter."
                }
            }
        }
    },
    {
        "name": "refresh_feeds",
        "description": "Käivitab kasutaja kõigi tellitud uudisvoogude taustavärskenduse.",
        "inputSchema": {
            "type": "object",
            "properties": {}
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
        "description": "Kasutaja tellitud RSS ja veebiallikate nimekiri koos kategooriatega.",
        "mimeType": "text/plain"
    }
]

PROMPTS = [
    {
        "name": "daily_briefing",
        "description": "Koostab tänahommikuse uudiste ülevaate: koondab olulisemad teemad ja teeb lühikokkuvõtte.",
        "arguments": [
            {
                "name": "category",
                "description": "Valikuline kategooria kitsendus (nt 'Uudised', 'Tehnoloogia')",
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

def generate_user_mcp_token(user_id: int) -> str:
    """Genereerib kasutajale uue unikaalse MCP ligipääsutokeni."""
    import lugeja
    new_token = "lugeja_mcp_" + secrets.token_hex(20)
    conn = lugeja.get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE users SET api_token = ? WHERE id = ?", (new_token, user_id))
        conn.commit()
    finally:
        conn.close()
    return new_token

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
            limit = min(max(int(args.get('limit', 15)), 1), 50)
            category = args.get('category')
            source_id = args.get('source_id')

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')

                sql = """
                    SELECT a.id, a.title, a.url, a.published_at, s.name as source_name, c.name as category_name
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    LEFT JOIN categories c ON s.category_id = c.id
                    WHERE s.user_id = ? AND a.is_read = 0
                """
                params = [user_id]

                if category:
                    sql += " AND c.name = ?"
                    params.append(category)
                if source_id:
                    sql += " AND a.source_id = ?"
                    params.append(int(source_id))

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

            if not articles:
                return "Lugemata artikleid ei leitud.", False

            result_lines = [f"Leitud {len(articles)} viimast lugemata artiklit:"]
            for art in articles:
                cat_str = f" [{art.get('category_name')}]" if art.get('category_name') else ""
                result_lines.append(
                    f"- [ID: {art['id']}] {art['title']}\n"
                    f"  Allikas: {art['source_name']}{cat_str} | Aeg: {art['published_at']}\n"
                    f"  Link: {art['url']}"
                )
            return "\n\n".join(result_lines), False

        elif tool_name == "search_news":
            query = (args.get('query') or '').strip()
            if not query:
                return "Viga: Otsingusõna on kohustuslik.", True

            limit = min(max(int(args.get('limit', 10)), 1), 30)
            unread_only = bool(args.get('unread_only', False))

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                user_keywords = lugeja.get_user_keyword_filters(cursor, user_id)
                kw_conditions, kw_params = lugeja.build_keyword_sql_conditions(user_keywords, table_prefix='a.')

                escaped_q = lugeja.escape_sql_like(query)
                sql = """
                    SELECT a.id, a.title, a.url, a.published_at, a.is_read, a.is_read_later,
                           s.name as source_name, c.name as category_name
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    LEFT JOIN categories c ON s.category_id = c.id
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

            if not articles:
                return f"Päringule '{query}' vastavaid artikleid ei leitud.", False

            result_lines = [f"Otsingu '{query}' tulemused ({len(articles)} tk):"]
            for art in articles:
                status = "Loetud" if art.get('is_read') else "Lugemata"
                if art.get('is_read_later'):
                    status += ", Salvestatud hiljem"
                result_lines.append(
                    f"- [ID: {art['id']}] {art['title']}\n"
                    f"  Allikas: {art['source_name']} ({status}) | Aeg: {art['published_at']}\n"
                    f"  Link: {art['url']}"
                )
            return "\n\n".join(result_lines), False

        elif tool_name == "read_article_fulltext":
            article_id = args.get('article_id')
            url = args.get('url')

            if not url and article_id:
                conn = lugeja.get_db_connection()
                try:
                    cursor = conn.cursor()
                    cursor.execute("""
                        SELECT a.title, a.url, s.name as source_name
                        FROM articles a
                        JOIN sources s ON a.source_id = s.id
                        WHERE a.id = ? AND s.user_id = ?
                    """, (int(article_id), user_id))
                    row = cursor.fetchone()
                finally:
                    conn.close()
                if not row:
                    return f"Artiklit ID-ga {article_id} ei leitud.", True
                url = row['url']

            if not url:
                return "Viga: Määra kas 'article_id' või 'url'.", True

            extracted = parser.extract_article_content(url)
            if not extracted['success']:
                return f"Sisu hankimine ebaõnnestus: {extracted['error']}", True

            res = f"# {extracted['title']}\n\n**Allika link:** {extracted['url']}\n\n---\n\n{extracted['text']}"
            return res, False

        elif tool_name == "get_read_later":
            limit = min(max(int(args.get('limit', 20)), 1), 50)
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT a.id, a.title, a.url, a.published_at, s.name as source_name, c.name as category_name
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    LEFT JOIN categories c ON s.category_id = c.id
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
                lines.append(f"- [ID: {art['id']}] {art['title']} ({art['source_name']})\n  Link: {art['url']}")
            return "\n\n".join(lines), False

        elif tool_name == "mark_as_read":
            article_ids = args.get('article_ids', [])
            if not article_ids or not isinstance(article_ids, list):
                return "Viga: 'article_ids' peab olema numbrite nimekiri.", True

            valid_ids = [int(i) for i in article_ids if str(i).isdigit()]
            if not valid_ids:
                return "Kehtivaid artiklite ID-sid ei edastatud.", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                placeholders = ','.join(['?'] * len(valid_ids))
                sql = f"""
                    UPDATE articles
                    SET is_read = 1
                    WHERE id IN ({placeholders})
                      AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """
                cursor.execute(sql, valid_ids + [user_id])
                affected = cursor.rowcount if (hasattr(cursor, 'rowcount') and cursor.rowcount != -1) else len(valid_ids)
                conn.commit()
            finally:
                conn.close()

            if affected == 0:
                return "Ühtegi artiklit ei märgitud loetuks (kontrolli, kas artiklite ID-d kuuluvad sulle).", False
            return f"Edukalt märgitud loetuks {affected} artiklit.", False

        elif tool_name == "save_read_later":
            article_id = args.get('article_id')
            if not article_id:
                return "Viga: 'article_id' on kohustuslik.", True

            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE articles
                    SET is_read_later = 1
                    WHERE id = ? AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """, (int(article_id), user_id))
                affected = cursor.rowcount if (hasattr(cursor, 'rowcount') and cursor.rowcount != -1) else 1
                conn.commit()
            finally:
                conn.close()

            if affected == 0:
                return f"Artiklit ID-ga {article_id} ei leitud sinu allikate hulgast.", True
            return f"Artikkel ID {article_id} lisatud 'Loe hiljem' nimekirja.", False

        elif tool_name == "list_sources":
            category = args.get('category')
            conn = lugeja.get_db_connection()
            try:
                cursor = conn.cursor()
                sql = """
                    SELECT s.id, s.name, s.url, c.name as category_name,
                           (SELECT COUNT(*) FROM articles a WHERE a.source_id = s.id AND a.is_read = 0) as unread_count
                    FROM sources s
                    LEFT JOIN categories c ON s.category_id = c.id
                    WHERE s.user_id = ?
                """
                params = [user_id]
                if category:
                    sql += " AND c.name = ?"
                    params.append(category)

                sql += " ORDER BY c.name ASC, s.name ASC"
                cursor.execute(sql, params)
                rows = cursor.fetchall()
            finally:
                conn.close()

            sources = [dict(r) for r in rows]
            if not sources:
                return "Tellitud allikaid ei leitud.", False

            lines = [f"Kasutaja tellitud allikad ({len(sources)} tk):"]
            for s in sources:
                cat = f" [{s.get('category_name')}]" if s.get('category_name') else ""
                lines.append(f"- [ID: {s['id']}] {s['name']}{cat} — Lugemata: {s['unread_count']} tk\n  Voog: {s['url']}")
            return "\n\n".join(lines), False

        elif tool_name == "refresh_feeds":
            new_count = lugeja.refresh_all_sources(user_id=user_id)
            return f"Uudistevoog värskendatud! Lisati {new_count} uut artiklit.", False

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

    # Teavitused (Notifications) ei oota vastust
    if method == "notifications/initialized":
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
                    "otsinguks, artiklite täisteksti kraapimiseks ning loetuks või hiljem lugemiseks märkimiseks."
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

    # 6. resources/read
    elif method == "resources/read":
        uri = params.get('uri')
        if uri == "lugeja://feed/unread":
            text, _ = execute_tool("get_unread_news", {"limit": 20}, user)
        elif uri == "lugeja://feed/read-later":
            text, _ = execute_tool("get_read_later", {"limit": 20}, user)
        elif uri == "lugeja://sources":
            text, _ = execute_tool("list_sources", {}, user)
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
            cat_filter = f" kategoorias '{p_args.get('category')}'" if p_args.get('category') else ""
            prompt_text = (
                f"Palun koosta mulle tänahommikune uudiste ülevaade Lugejast{cat_filter}.\n"
                f"1. Kasuta tööriista 'get_unread_news', et leida viimased olulised uudised.\n"
                f"2. Vajadusel loe täpsemat sisu tööriistaga 'read_article_fulltext'.\n"
                f"3. Eemalda klikisööt ja kollane meedia, too välja 3-5 peamist teemat ja lühikokkuvõtted.\n"
                f"4. Küsi, kas soovid need artiklid loetuks märkida."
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
        resp = Response(status=204)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, GET, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, Accept'
        resp.headers['Access-Control-Max-Age'] = '86400'
        return resp

    # GET päring: teenuse staatus ja info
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
            "auth": "Bearer token nõutud (Authorization: Bearer <MCP_API_KEY>)"
        }
        resp = jsonify(info)
        resp.headers['Access-Control-Allow-Origin'] = '*'
        return resp

    # POST päring: JSON-RPC 2.0
    user = authenticate_mcp_request(request)
    if not user:
        err_body = {
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": -32001,
                "message": "Unauthorized: puudub või vigane Bearer token (määra Authorization päis või lisa ?token=...)."
            }
        }
        resp = jsonify(err_body)
        resp.status_code = 401
        resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['WWW-Authenticate'] = 'Bearer realm="Lugeja MCP"'
        return resp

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
    return resp
