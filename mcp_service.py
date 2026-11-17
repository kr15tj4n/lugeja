#!/usr/bin/env python3
"""
Lugeja MCP (Model Context Protocol) Server Service
==================================================
Võimaldab AI klientidel (Claude Desktop, Cursor, Antigravity, jne)
suhelda Lugeja veebirakendusega standardse MCP protokolli kaudu üle võrgu:
  - HTTP/SSE otspunkt: GET /mcp/sse ja POST /mcp/messages
  - Otsene JSON-RPC HTTP POST: POST /mcp
"""

import json
import os
import queue
import secrets
import sys
import threading
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional, Tuple

TALLINN_TZ = ZoneInfo("Europe/Tallinn")

# Aktiivsed SSE seansid: session_id -> queue.Queue
_mcp_sessions: Dict[str, queue.Queue] = {}
_mcp_sessions_lock = threading.Lock()
MAX_SESSIONS = 100

# MCP Tööriistade spetsifikatsioon (JSON-RPC tools/list)
MCP_TOOLS = [
    {
        "name": "get_unread_articles",
        "description": "Hangi Lugeja uudisvoo lugemata artiklid. Saab filtreerida allika või kategooria nime järgi ning määrata limiidi. Arvestab automaatselt kasutaja märksõnafiltreid.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Tagastatavate artiklite maksimaalne arv (vaikimisi 20, max 100)."
                },
                "source_name": {
                    "type": "string",
                    "description": "Filtreeri konkreetse uudisallika nime järgi (nt 'Postimees', 'ERR')."
                },
                "category_name": {
                    "type": "string",
                    "description": "Filtreeri kategooria nime järgi (nt 'Uudised', 'Tehnoloogia')."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle uudisvoogu pärida (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "get_read_later_articles",
        "description": "Hangi nimekirja 'Loe hiljem' salvestatud artiklid.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Tagastatavate artiklite arv (vaikimisi 20, max 100)."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle nimekirja pärida (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "search_articles",
        "description": "Otsi artikleid pealkirja või URL-i järgi Lugeja andmebaasist.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Otsingusõna või fraas."
                },
                "limit": {
                    "type": "integer",
                    "description": "Maksimaalne tulemuste arv (vaikimisi 20, max 100)."
                },
                "include_read": {
                    "type": "boolean",
                    "description": "Kas otsida ka juba loetud artiklite hulgast (vaikimisi true)."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle artikleid otsida (vaikimisi administraator)."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "list_sources",
        "description": "Kuva tellitud uudisallikad (RSS vood ja veebilehed) koos lugemata artiklite arvu ja kategooriaga.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "category_name": {
                    "type": "string",
                    "description": "Filtreeri kindla kategooria järgi (valikuline)."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle allikaid kuvada (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "list_categories",
        "description": "Kuva kasutaja uudiste kategooriad koos allikate ja lugemata artiklite arvuga.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle kategooriaid kuvada (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "mark_article_read",
        "description": "Märgi artikkel loetuks või lugemata olekusse artikli ID või URL-i järgi.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_id": {
                    "type": "integer",
                    "description": "Artikli numbriline identifikaator (ID)."
                },
                "url": {
                    "type": "string",
                    "description": "Artikli veebiaadress (kui artikli ID pole teada)."
                },
                "is_read": {
                    "type": "boolean",
                    "description": "True kui märkida loetuks (vaikimisi), False kui märkida lugemata olekusse."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle artiklit muuta (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "save_for_later",
        "description": "Salvesta artikkel nimekirja 'Loe hiljem' või eemalda sealt.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "article_id": {
                    "type": "integer",
                    "description": "Artikli numbriline ID."
                },
                "url": {
                    "type": "string",
                    "description": "Artikli veebiaadress (kui ID pole teada)."
                },
                "is_read_later": {
                    "type": "boolean",
                    "description": "True kui lisada 'Loe hiljem' nimekirja (vaikimisi), False kui eemaldada."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle nimekirja muuta (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "add_feed_source",
        "description": "Telli uus RSS voog või veebileht Lugejasse ning lae koheselt selle viimased uudised.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Veebilehe või RSS/Atom voo aadress (nt https://postimees.ee/rss)."
                },
                "name": {
                    "type": "string",
                    "description": "Allika nimi (valikuline, tuvastatakse automaatselt kui määramata)."
                },
                "category_name": {
                    "type": "string",
                    "description": "Kategooria nimi, kuhu allikas paigutada (luuakse vajadusel automaatselt)."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kellele allikas lisada (vaikimisi administraator)."
                }
            },
            "required": ["url"]
        }
    },
    {
        "name": "get_user_stats",
        "description": "Hangi kasutaja lugemisstatistika: tellitud allikad, kategooriad, loetud ja sirvitud uudised, aktiivseim ja loetuim allikas.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": "Kasutaja, kelle statistikat kuvada (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "get_keyword_filters",
        "description": "Kuva kasutaja pealkirjade märksõnafiltrid (ignoreeritavad märksõnad).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "username": {
                    "type": "string",
                    "description": "Kasutajanimi (vaikimisi administraator)."
                }
            }
        }
    },
    {
        "name": "add_keyword_filter",
        "description": "Lisa uus pealkirjade filter (uudised, mis sisaldavad seda märksõna, peidetakse voost automaatselt).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keyword": {
                    "type": "string",
                    "description": "Märksõna, mida pealkirjades ignoreerida (nt 'koroona', 'horoskoop')."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutajanimi (vaikimisi administraator)."
                }
            },
            "required": ["keyword"]
        }
    },
    {
        "name": "delete_keyword_filter",
        "description": "Eemalda olemasolev pealkirjade märksõnafilter.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "filter_id": {
                    "type": "integer",
                    "description": "Filtri ID."
                },
                "keyword": {
                    "type": "string",
                    "description": "Filtreeritav märksõna teksti kujul."
                },
                "username": {
                    "type": "string",
                    "description": "Kasutajanimi (vaikimisi administraator)."
                }
            }
        }
    }
]


# ==============================================================================
# Kasutaja lahendamise abifunktsioon
# ==============================================================================

def resolve_user(cursor, username: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Tuvastab kasutaja kas nime järgi või võtab esimese administraatori / kasutaja."""
    if username and username.strip():
        cursor.execute("SELECT id, username, is_admin FROM users WHERE username = ? COLLATE NOCASE", (username.strip(),))
        row = cursor.fetchone()
        return dict(row) if row else None

    # 1. Eelistame esimest administraatorit
    cursor.execute("SELECT id, username, is_admin FROM users WHERE is_admin = 1 ORDER BY id ASC LIMIT 1")
    row = cursor.fetchone()
    if row:
        return dict(row)

    # 2. Vaikimisi esimene registreeritud kasutaja
    cursor.execute("SELECT id, username, is_admin FROM users ORDER BY id ASC LIMIT 1")
    row = cursor.fetchone()
    if row:
        return dict(row)

    return None


# ==============================================================================
# Tööriistade funktsionaalsed implementatsioonid
# ==============================================================================

def execute_tool(name: str, args: Dict[str, Any], db_getter, keyword_helpers: Dict[str, Any], parser_mod) -> Tuple[str, bool]:
    """
    Käivitab nimetatud tööriista ja tagastab (tulemuse_tekst, on_viga).
    """
    conn = db_getter()
    cursor = conn.cursor()

    try:
        user = resolve_user(cursor, args.get("username"))
        if not user:
            if args.get("username"):
                return (f"Viga: Kasutajat nimega '{args.get('username')}' ei leitud.", True)
            return ("Viga: Lugeja andmebaasis pole ühtegi kasutajakontot.", True)

        get_user_kw_fn = keyword_helpers.get("get_user_keyword_filters")
        build_kw_cond_fn = keyword_helpers.get("build_keyword_sql_conditions")
        filter_kw_fn = keyword_helpers.get("filter_articles_by_keywords")

        user_kws = get_user_kw_fn(cursor, user["id"]) if get_user_kw_fn else []

        # 1. get_unread_articles
        if name == "get_unread_articles":
            limit = max(1, min(int(args.get("limit") or 20), 100))
            source_filter = (args.get("source_name") or "").strip()
            cat_filter = (args.get("category_name") or "").strip()

            conditions = ["s.user_id = ?", "a.is_read = 0"]
            params = [user["id"]]

            if source_filter:
                conditions.append("s.name LIKE ?")
                params.append(f"%{source_filter}%")
            if cat_filter:
                conditions.append("c.name LIKE ?")
                params.append(f"%{cat_filter}%")

            if build_kw_cond_fn and user_kws:
                kw_conds, kw_params = build_kw_cond_fn(user_kws, table_prefix="a.")
                if kw_conds:
                    conditions.extend(kw_conds)
                    params.extend(kw_params)

            where_str = "WHERE " + " AND ".join(conditions)
            params.append(limit * 2)  # loeme veidi rohkem varuks Pythoni casefold filtrile

            cursor.execute(f"""
                SELECT a.id, a.source_id, a.title, a.url, a.published_at, a.is_read_later,
                       s.name as source_name, c.name as category_name
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                LEFT JOIN categories c ON s.category_id = c.id
                {where_str}
                ORDER BY a.published_at DESC, a.id DESC
                LIMIT ?
            """, params)
            rows = [dict(r) for r in cursor.fetchall()]

            if filter_kw_fn and user_kws:
                rows = filter_kw_fn(rows, user_kws)
            rows = rows[:limit]

            if not rows:
                return (f"Lugemata uudiseid ei leitud (kasutaja: {user['username']}).", False)

            lines = [f"Leitud {len(rows)} lugemata uudist (kasutaja: {user['username']}):"]
            for art in rows:
                cat_str = f" [{art['category_name']}]" if art.get("category_name") else ""
                rl_str = " ★" if art.get("is_read_later") else ""
                lines.append(f"- [ID: {art['id']}]{rl_str} {art['title']} ({art['source_name']}{cat_str})")
                lines.append(f"  Aeg: {art.get('published_at', '-')} | Link: {art['url']}")
            return ("\n".join(lines), False)

        # 2. get_read_later_articles
        elif name == "get_read_later_articles":
            limit = max(1, min(int(args.get("limit") or 20), 100))
            cursor.execute("""
                SELECT a.id, a.title, a.url, a.published_at, a.is_read,
                       s.name as source_name, c.name as category_name
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                LEFT JOIN categories c ON s.category_id = c.id
                WHERE s.user_id = ? AND a.is_read_later = 1
                ORDER BY a.published_at DESC, a.id DESC
                LIMIT ?
            """, (user["id"], limit))
            rows = [dict(r) for r in cursor.fetchall()]

            if not rows:
                return (f"Nimekirjas 'Loe hiljem' pole ühtegi artiklit (kasutaja: {user['username']}).", False)

            lines = [f"Nimekirjas 'Loe hiljem' on {len(rows)} artiklit:"]
            for art in rows:
                status = "Loetud" if art.get("is_read") else "Lugemata"
                lines.append(f"- [ID: {art['id']}] {art['title']} ({art['source_name']}) [{status}]")
                lines.append(f"  Link: {art['url']}")
            return ("\n".join(lines), False)

        # 3. search_articles
        elif name == "search_articles":
            query = (args.get("query") or "").strip()
            if not query:
                return ("Viga: Otsisõna 'query' on kohustuslik.", True)

            limit = max(1, min(int(args.get("limit") or 20), 100))
            include_read = args.get("include_read", True)

            conditions = ["s.user_id = ?", "(a.title LIKE ? OR a.url LIKE ?)"]
            params = [user["id"], f"%{query}%", f"%{query}%"]

            if not include_read:
                conditions.append("a.is_read = 0")

            if build_kw_cond_fn and user_kws:
                kw_conds, kw_params = build_kw_cond_fn(user_kws, table_prefix="a.")
                if kw_conds:
                    conditions.extend(kw_conds)
                    params.extend(kw_params)

            where_str = "WHERE " + " AND ".join(conditions)
            params.append(limit * 2)

            cursor.execute(f"""
                SELECT a.id, a.title, a.url, a.published_at, a.is_read, a.is_read_later,
                       s.name as source_name, c.name as category_name
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                LEFT JOIN categories c ON s.category_id = c.id
                {where_str}
                ORDER BY a.published_at DESC
                LIMIT ?
            """, params)
            rows = [dict(r) for r in cursor.fetchall()]

            if filter_kw_fn and user_kws:
                rows = filter_kw_fn(rows, user_kws)
            rows = rows[:limit]

            if not rows:
                return (f"Päringule '{query}' vastavaid artikleid ei leitud.", False)

            lines = [f"Otsingu '{query}' tulemused ({len(rows)} artiklit):"]
            for art in rows:
                status = "Loetud" if art.get("is_read") else "Lugemata"
                lines.append(f"- [ID: {art['id']}] {art['title']} ({art['source_name']}) [{status}]")
                lines.append(f"  Aeg: {art.get('published_at', '-')} | Link: {art['url']}")
            return ("\n".join(lines), False)

        # 4. list_sources
        elif name == "list_sources":
            cat_filter = (args.get("category_name") or "").strip()
            kw_join = ""
            kw_params = []
            if build_kw_cond_fn and user_kws:
                kw_conds, kw_params = build_kw_cond_fn(user_kws, table_prefix="a.")
                if kw_conds:
                    kw_join = " AND " + " AND ".join(kw_conds)

            query_params = list(kw_params)
            query_params.append(user["id"])

            cursor.execute(f"""
                SELECT s.id, s.name, s.url, s.is_rss, c.name as category_name,
                       COUNT(CASE WHEN a.is_read = 0 THEN 1 END) as unread_count,
                       COUNT(a.id) as total_count
                FROM sources s
                LEFT JOIN categories c ON s.category_id = c.id
                LEFT JOIN articles a ON s.id = a.source_id{kw_join}
                WHERE s.user_id = ?
                GROUP BY s.id
                ORDER BY s.name COLLATE NOCASE ASC
            """, query_params)
            rows = [dict(r) for r in cursor.fetchall()]

            if cat_filter:
                rows = [r for r in rows if cat_filter.casefold() in (r.get("category_name") or "").casefold()]

            if not rows:
                return (f"Tellitud allikaid ei leitud (kasutaja: {user['username']}).", False)

            lines = [f"Tellitud allikad ({len(rows)} allikat):"]
            for s in rows:
                cat_str = f" [Kat: {s['category_name']}]" if s.get("category_name") else ""
                kind = "RSS" if s.get("is_rss") else "Veeb"
                lines.append(f"- [ID: {s['id']}] {s['name']}{cat_str} ({kind}) — {s['unread_count']} lugemata / {s['total_count']} kokku")
                lines.append(f"  URL: {s['url']}")
            return ("\n".join(lines), False)

        # 5. list_categories
        elif name == "list_categories":
            kw_join = ""
            kw_params = []
            if build_kw_cond_fn and user_kws:
                kw_conds, kw_params = build_kw_cond_fn(user_kws, table_prefix="a.")
                if kw_conds:
                    kw_join = " AND " + " AND ".join(kw_conds)

            query_params = [user["id"]]
            if kw_params:
                query_params.extend(kw_params)
            query_params.append(user["id"])

            cursor.execute(f"""
                SELECT c.id, c.name,
                       COUNT(DISTINCT s.id) as source_count,
                       COUNT(CASE WHEN a.is_read = 0 THEN 1 END) as unread_count
                FROM categories c
                LEFT JOIN sources s ON c.id = s.category_id AND s.user_id = ?
                LEFT JOIN articles a ON s.id = a.source_id{kw_join}
                WHERE c.user_id = ?
                GROUP BY c.id
                ORDER BY c.name COLLATE NOCASE ASC
            """, query_params)
            rows = [dict(r) for r in cursor.fetchall()]

            if not rows:
                return (f"Kategooriaid pole loodud (kasutaja: {user['username']}).", False)

            lines = [f"Kategooriad ({len(rows)} tk):"]
            for c in rows:
                lines.append(f"- [ID: {c['id']}] {c['name']} — {c['source_count']} allikat, {c['unread_count']} lugemata uudist")
            return ("\n".join(lines), False)

        # 6. mark_article_read
        elif name == "mark_article_read":
            art_id = args.get("article_id")
            art_url = (args.get("url") or "").strip()
            is_read = 1 if args.get("is_read", True) else 0

            if not art_id and not art_url:
                return ("Viga: Artikli tuvastamiseks on vajalik kas 'article_id' või 'url'.", True)

            if art_id:
                cursor.execute("""
                    SELECT a.id, a.source_id, a.title, a.is_read
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.id = ? AND s.user_id = ?
                """, (art_id, user["id"]))
            else:
                cursor.execute("""
                    SELECT a.id, a.source_id, a.title, a.is_read
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.url = ? AND s.user_id = ?
                """, (art_url, user["id"]))

            row = cursor.fetchone()
            if not row:
                return ("Artiklit ei leitud või see ei kuulu antud kasutajale.", True)

            target_id = row["id"] if isinstance(row, dict) else row[0]
            source_id = row["source_id"] if isinstance(row, dict) else row[1]
            title = row["title"] if isinstance(row, dict) else row[2]
            was_read = bool(row["is_read"] if isinstance(row, dict) else row[3])

            cursor.execute("UPDATE articles SET is_read = ? WHERE id = ?", (is_read, target_id))
            if is_read and not was_read:
                cursor.execute("UPDATE users SET total_scrolled_count = COALESCE(total_scrolled_count, 0) + 1 WHERE id = ?", (user["id"],))
                cursor.execute("UPDATE sources SET total_read_count = COALESCE(total_read_count, 0) + 1 WHERE id = ?", (source_id,))
            elif not is_read and was_read:
                cursor.execute("UPDATE users SET total_scrolled_count = MAX(0, COALESCE(total_scrolled_count, 0) - 1) WHERE id = ?", (user["id"],))
                cursor.execute("UPDATE sources SET total_read_count = MAX(0, COALESCE(total_read_count, 0) - 1) WHERE id = ?", (source_id,))

            conn.commit()
            state_text = "loetuks" if is_read else "lugemata olekusse"
            return (f"Artikkel '{title}' (ID: {target_id}) märgiti {state_text}.", False)

        # 7. save_for_later
        elif name == "save_for_later":
            art_id = args.get("article_id")
            art_url = (args.get("url") or "").strip()
            is_read_later = 1 if args.get("is_read_later", True) else 0

            if not art_id and not art_url:
                return ("Viga: Artikli tuvastamiseks on vajalik kas 'article_id' või 'url'.", True)

            if art_id:
                cursor.execute("""
                    SELECT a.id, a.title, a.is_read_later
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.id = ? AND s.user_id = ?
                """, (art_id, user["id"]))
            else:
                cursor.execute("""
                    SELECT a.id, a.title, a.is_read_later
                    FROM articles a
                    JOIN sources s ON a.source_id = s.id
                    WHERE a.url = ? AND s.user_id = ?
                """, (art_url, user["id"]))

            row = cursor.fetchone()
            if not row:
                return ("Artiklit ei leitud või see ei kuulu antud kasutajale.", True)

            target_id = row["id"] if isinstance(row, dict) else row[0]
            title = row["title"] if isinstance(row, dict) else row[1]

            cursor.execute("UPDATE articles SET is_read_later = ? WHERE id = ?", (is_read_later, target_id))
            conn.commit()

            state_text = "lisatud nimekirja 'Loe hiljem'" if is_read_later else "eemaldatud nimekirjast 'Loe hiljem'"
            return (f"Artikkel '{title}' (ID: {target_id}) on {state_text}.", False)

        # 8. add_feed_source
        elif name == "add_feed_source":
            url = (args.get("url") or "").strip()
            name_override = (args.get("name") or "").strip()
            category_name = (args.get("category_name") or "").strip()

            if not url:
                return ("Viga: URL on kohustuslik.", True)

            # SSRF kaitse
            if parser_mod and hasattr(parser_mod, 'is_safe_url') and not parser_mod.is_safe_url(url):
                return ("Viga: Lubamatu või sisevõrgu veebiaadress (SSRF kaitse)!", True)

            # Allika metaandmete tuvastamine
            try:
                meta = parser_mod.discover_source(url) if parser_mod else {}
            except Exception as e:
                meta = {}

            final_name = name_override if name_override else (meta.get("name") or url)
            final_url = meta.get("url") or url
            logo_url = meta.get("logo_url")
            is_rss = 1 if meta.get("is_rss", True) else 0

            # Kontrollime duplikaati
            cursor.execute("SELECT id, name FROM sources WHERE user_id = ? AND url = ?", (user["id"], final_url))
            existing_src = cursor.fetchone()
            if existing_src:
                ex_name = existing_src["name"] if hasattr(existing_src, 'keys') else existing_src[1]
                return (f"Allikas '{ex_name}' on antud kasutajale juba tellitud.", True)

            # Kategooria leidmine või loomine
            category_id = None
            if category_name:
                cursor.execute("SELECT id FROM categories WHERE user_id = ? AND name = ? COLLATE NOCASE", (user["id"], category_name))
                c_row = cursor.fetchone()
                if c_row:
                    category_id = c_row["id"] if hasattr(c_row, 'keys') else c_row[0]
                else:
                    cursor.execute("INSERT INTO categories (user_id, name) VALUES (?, ?) RETURNING id", (user["id"], category_name))
                    new_c = cursor.fetchone()
                    category_id = new_c[0] if new_c else cursor.lastrowid
                    conn.commit()

            cursor.execute("""
                INSERT INTO sources (user_id, name, url, is_rss, logo_url, category_id)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING id
            """, (user["id"], final_name, final_url, is_rss, logo_url, category_id))
            ret_row = cursor.fetchone()
            new_source_id = ret_row[0] if ret_row else cursor.lastrowid
            conn.commit()

            # Parsime esimesed uudised (kuni 20 tükki)
            added_articles = 0
            try:
                if parser_mod and hasattr(parser_mod, 'fetch_articles'):
                    articles_meta = parser_mod.fetch_articles(final_url, is_rss=bool(is_rss))
                else:
                    articles_meta = []

                for art in articles_meta[:20]:
                    try:
                        pub_at = art.get('published_at') or datetime.now(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")
                        cursor.execute("""
                            INSERT INTO articles (source_id, title, url, image_url, published_at, is_read)
                            VALUES (?, ?, ?, ?, ?, 0)
                        """, (new_source_id, art['title'], art['url'], art.get('image_url'), pub_at))
                        added_articles += 1
                    except Exception:
                        pass
                if added_articles > 0:
                    cursor.execute("UPDATE sources SET total_articles_count = ? WHERE id = ?", (added_articles, new_source_id))
                    conn.commit()
            except Exception as parse_err:
                pass

            cat_info = f" kategooriasse '{category_name}'" if category_name else ""
            return (f"Allikas '{final_name}' lisati edukalt{cat_info} (ID: {new_source_id}). Laaditi {added_articles} viimast artiklit.", False)

        # 9. get_user_stats
        elif name == "get_user_stats":
            cursor.execute("SELECT COUNT(*) FROM sources WHERE user_id = ?", (user["id"],))
            sources_count = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM categories WHERE user_id = ?", (user["id"],))
            categories_count = cursor.fetchone()[0]

            cursor.execute("""
                SELECT total_scrolled_count, total_opened_count
                FROM users WHERE id = ?
            """, (user["id"],))
            u_row = cursor.fetchone()
            scrolled = u_row[0] if u_row else 0
            opened = u_row[1] if u_row else 0
            denom = max(scrolled, opened)
            read_rate = min(100.0, round((opened / denom * 100), 1)) if denom > 0 else 0.0

            cursor.execute("""
                SELECT name, total_articles_count
                FROM sources
                WHERE user_id = ?
                ORDER BY total_articles_count DESC, id ASC
                LIMIT 1
            """, (user["id"],))
            act_row = cursor.fetchone()
            most_active = act_row[0] if act_row else "-"

            cursor.execute("""
                SELECT name, (total_opened_count + total_read_count) as total_interactions
                FROM sources
                WHERE user_id = ?
                ORDER BY total_interactions DESC, id ASC
                LIMIT 1
            """, (user["id"],))
            fav_row = cursor.fetchone()
            favorite = fav_row[0] if fav_row else "-"

            lines = [
                f"Kasutaja '{user['username']}' statistika:",
                f"- Tellitud allikaid: {sources_count}",
                f"- Kategooriaid: {categories_count}",
                f"- Läbi sirvitud uudiseid: {scrolled}",
                f"- Eraldi avatud ja loetud: {opened} (lugemise määr: {read_rate}%)",
                f"- Aktiivseim allikas: {most_active}",
                f"- Loetuim allikas: {favorite}"
            ]
            return ("\n".join(lines), False)

        # 10. get_keyword_filters
        elif name == "get_keyword_filters":
            if not user_kws:
                return (f"Märksõnafiltreid pole lisatud (kasutaja: {user['username']}).", False)
            lines = [f"Aktiivsed pealkirjade märksõnafiltrid ({len(user_kws)} tk):"]
            for kw in user_kws:
                lines.append(f"- [ID: {kw['id']}] \"{kw['keyword']}\" (lisatud: {kw.get('created_at', '-')})")
            return ("\n".join(lines), False)

        # 11. add_keyword_filter
        elif name == "add_keyword_filter":
            kw = (args.get("keyword") or "").strip()
            if not kw:
                return ("Viga: Märksõna on kohustuslik.", True)
            if len(kw) > 80:
                return ("Viga: Märksõna võib olla maksimaalselt 80 tähemärki pikk.", True)

            for existing in user_kws:
                if existing["keyword"].casefold() == kw.casefold():
                    return (f"Märksõna '{kw}' on juba filtrite nimekirjas olemas.", True)

            cursor.execute("""
                INSERT INTO keyword_filters (user_id, keyword)
                VALUES (?, ?)
                RETURNING id
            """, (user["id"], kw))
            new_id_row = cursor.fetchone()
            new_kw_id = new_id_row[0] if new_id_row else cursor.lastrowid
            conn.commit()
            return (f"Märksõnafilter '{kw}' lisatud (ID: {new_kw_id}). Uudised, mis sisaldavad seda sõna, peidetakse automaatselt.", False)

        # 12. delete_keyword_filter
        elif name == "delete_keyword_filter":
            filter_id = args.get("filter_id")
            kw_text = (args.get("keyword") or "").strip()

            if not filter_id and not kw_text:
                return ("Viga: Filtri eemaldamiseks on vajalik kas 'filter_id' või 'keyword'.", True)

            if filter_id:
                cursor.execute("SELECT id, keyword FROM keyword_filters WHERE id = ? AND user_id = ?", (filter_id, user["id"]))
            else:
                cursor.execute("SELECT id, keyword FROM keyword_filters WHERE keyword = ? COLLATE NOCASE AND user_id = ?", (kw_text, user["id"]))

            f_row = cursor.fetchone()
            if not f_row:
                return ("Märksõnafiltrit ei leitud.", True)

            target_id = f_row["id"] if isinstance(f_row, dict) else f_row[0]
            deleted_kw = f_row["keyword"] if isinstance(f_row, dict) else f_row[1]

            cursor.execute("DELETE FROM keyword_filters WHERE id = ? AND user_id = ?", (target_id, user["id"]))
            conn.commit()
            return (f"Märksõnafilter '{deleted_kw}' (ID: {target_id}) on eemaldatud.", False)

        else:
            return (f"Tundmatu tööriist: {name}", True)

    except Exception as e:
        return (f"Tööriista käivitamisel tekkis viga: {str(e)}", True)
    finally:
        conn.close()


# ==============================================================================
# JSON-RPC 2.0 Töötleja
# ==============================================================================

def handle_jsonrpc_request(req: Dict[str, Any], db_getter, keyword_helpers: Dict[str, Any], parser_mod) -> Optional[Dict[str, Any]]:
    """
    Töötleb sissetulevat JSON-RPC 2.0 päringut ja tagastab vastuse sõnastiku.
    Kui tegemist on teavitusega (notification, id puudub), tagastatakse None.
    """
    if not isinstance(req, dict):
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid Request"}
        }

    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    # Teavitused ilma id-ta
    if req_id is None:
        if method == "notifications/initialized":
            return None
        return None

    # 1. initialize
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {
                    "tools": {
                        "listChanged": False
                    }
                },
                "serverInfo": {
                    "name": "lugeja-mcp-server",
                    "version": "1.0.0"
                },
                "instructions": (
                    "Lugeja MCP server võimaldab AI mudelil lugeda Lugeja uudiseid, "
                    "otsida artikleid, hallata uudisallikaid, märkida uudiseid loetuks "
                    "ja hallata pealkirjade märksõnafiltreid."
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
                "tools": MCP_TOOLS
            }
        }

    # 4. tools/call
    elif method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments") or {}

        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Missing tool name in params"}
            }

        text_result, is_error = execute_tool(tool_name, tool_args, db_getter, keyword_helpers, parser_mod)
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

    # 5. resources/list ja prompts/list (tagastame tühjad massiivid)
    elif method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"resources": []}
        }
    elif method == "prompts/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"prompts": []}
        }

    # Tundmatu meetod
    else:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": -32601,
                "message": f"Method not found: {method}"
            }
        }


# ==============================================================================
# Autentimise kontroll (valikuline MCP_API_KEY keskkonnamuutujaga)
# ==============================================================================

def is_authorized_mcp_request(headers: Dict[str, str], query_params: Dict[str, str]) -> bool:
    """
    Kui süsteemis on seatud MCP_API_KEY või LUGEJA_MCP_KEY, nõutakse selle
    esitamist kas 'Authorization: Bearer <key>', 'X-API-Key' või '?api_key=<key>' kaudu.
    Kui võtit pole konfigureeritud, on kohalik ligipääs lubatud.
    """
    configured_key = os.environ.get("MCP_API_KEY") or os.environ.get("LUGEJA_MCP_KEY")
    if not configured_key or not configured_key.strip():
        return True

    configured_key = configured_key.strip()

    # Päised
    auth_header = headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer "):].strip()
        if secrets.compare_digest(token, configured_key):
            return True

    x_key = headers.get("X-API-Key", "").strip()
    if x_key and secrets.compare_digest(x_key, configured_key):
        return True

    # Päringu parameetrid
    q_key = (query_params.get("api_key") or query_params.get("token") or "").strip()
    if q_key and secrets.compare_digest(q_key, configured_key):
        return True

    return False


# ==============================================================================
# Flask marsruutide registreerimine (HTTP/SSE transport)
# ==============================================================================

def register_mcp_routes(app, db_getter, keyword_helpers: Dict[str, Any], parser_mod):
    """
    Registreerib Lugeja Flask veebiserveris MCP otspunktid:
      - GET /mcp/sse: Server-Sent Events voog
      - POST /mcp/messages: SSE seansi teadete vastuvõtt
      - POST /mcp: Otsene JSON-RPC päring-vastus otspunkt
      - GET /mcp: Infoleht ja integratsioonijuhised
    """
    from flask import Response, stream_with_context, request, jsonify

    @app.route('/mcp', methods=['GET', 'OPTIONS'])
    def mcp_info_page():
        if request.method == 'OPTIONS':
            resp = Response(status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Key, Mcp-Session-Id, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Last-Event-ID"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            return resp

        # Kui tegemist on SSE sündmuste vooga (Streamable HTTP GET päring)
        if "text/event-stream" in request.headers.get("Accept", ""):
            return mcp_sse_endpoint()

        # Kui küsitakse JSON-i
        if request.headers.get("Accept") == "application/json" or request.args.get("format") == "json":
            return jsonify({
                "status": "online",
                "name": "lugeja-mcp-server",
                "version": "1.0.0",
                "transport": "streamable-http",
                "endpoints": {
                    "http": "/mcp",
                    "sse": "/mcp/sse",
                    "messages": "/mcp/messages"
                },
                "tools_count": len(MCP_TOOLS),
                "tools": [t["name"] for t in MCP_TOOLS]
            })

        # Vaikimisi selgitav leht
        base_url = request.host_url.rstrip('/')
        html_content = f"""<!DOCTYPE html>
<html lang="et">
<head>
  <meta charset="UTF-8">
  <title>Lugeja MCP Server</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; background: #0F1511; color: #E1E3DE; max-width: 800px; margin: 40px auto; padding: 0 20px; line-height: 1.6; }}
    h1 {{ color: #8BD69E; }}
    h2 {{ color: #A6F2B8; margin-top: 2rem; }}
    pre {{ background: #1B211D; border: 1px solid #303632; border-radius: 8px; padding: 16px; overflow-x: auto; color: #8BD69E; }}
    code {{ font-family: monospace; }}
    .badge {{ background: #155229; color: #A6F2B8; padding: 3px 8px; border-radius: 9999px; font-size: 0.8rem; font-weight: 600; }}
    ul {{ padding-left: 20px; }}
    li {{ margin-bottom: 6px; }}
  </style>
</head>
<body>
  <h1>Lugeja MCP Server <span class="badge">Aktiivne</span></h1>
  <p>See otspunkt võimaldab tehisintellekti mudelitel (Claude Desktop, Cursor, Antigravity, jne) suhelda Lugeja veebirakendusega standardse <strong>Model Context Protocol (MCP)</strong> kaudu.</p>

  <h2>1. Kaasaegne Streamable HTTP (Soovitatav)</h2>
  <p>Kaasaegsed AI kliendid (Claude Desktop, Cursor, Claude Code) kasutavad ühtset HTTP otspunkti:</p>
  <pre><code>{{
  "mcpServers": {{
    "lugeja": {{
      "type": "http",
      "url": "{base_url}/mcp"
    }}
  }}
}}</code></pre>
  <p>Claude Code käsurida:</p>
  <pre><code>claude mcp add --transport http lugeja {base_url}/mcp</code></pre>

  <h2>2. Legacy HTTP+SSE (vanematele klientidele)</h2>
  <p>Kui sinu klient nõuab eraldi SSE voogu:</p>
  <pre><code>{{
  "mcpServers": {{
    "lugeja": {{
      "type": "sse",
      "url": "{base_url}/mcp/sse"
    }}
  }}
}}</code></pre>

  <h2>Saadaolevad tööriistad ({len(MCP_TOOLS)} tk)</h2>
  <ul>
    {"".join(f"<li><strong>{t['name']}</strong> — {t['description']}</li>" for t in MCP_TOOLS)}
  </ul>
</body>
</html>"""
        return Response(html_content, mimetype="text/html")

    @app.route('/mcp', methods=['POST', 'OPTIONS'])
    def mcp_direct_jsonrpc():
        """Streamable HTTP / otsene JSON-RPC HTTP POST otspunkt."""
        if request.method == 'OPTIONS':
            resp = Response(status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Key, Mcp-Session-Id, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Last-Event-ID"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            return resp

        if not is_authorized_mcp_request(request.headers, request.args):
            return jsonify({"error": "Unauthorized"}), 401

        session_id = request.headers.get("Mcp-Session-Id") or uuid.uuid4().hex

        req_data = request.get_json(silent=True)
        if not req_data:
            resp = jsonify({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error: kehtetu JSON"}
            })
            resp.status_code = 400
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            resp.headers["Mcp-Session-Id"] = session_id
            return resp

        # Kui tegemist on massiiviga (batch)
        if isinstance(req_data, list):
            responses = []
            for item in req_data:
                res = handle_jsonrpc_request(item, db_getter, keyword_helpers, parser_mod)
                if res is not None:
                    responses.append(res)
            resp = jsonify(responses)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            resp.headers["Mcp-Session-Id"] = session_id
            return resp

        res = handle_jsonrpc_request(req_data, db_getter, keyword_helpers, parser_mod)
        if res is None:
            resp = Response("", status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            resp.headers["Mcp-Session-Id"] = session_id
            return resp

        accept = request.headers.get("Accept", "")
        if "text/event-stream" in accept and "application/json" not in accept:
            sse_body = f"event: message\r\ndata: {json.dumps(res, ensure_ascii=False)}\r\n\r\n"
            resp = Response(sse_body, mimetype="text/event-stream")
            resp.headers["Cache-Control"] = "no-cache"
            resp.headers["Connection"] = "keep-alive"
        else:
            resp = jsonify(res)

        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
        resp.headers["Mcp-Session-Id"] = session_id
        return resp

    @app.route('/mcp/sse', methods=['GET', 'OPTIONS'])
    def mcp_sse_endpoint():
        """MCP standardne Server-Sent Events (SSE) otspunkt."""
        if request.method == 'OPTIONS':
            resp = Response(status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Key, Mcp-Session-Id, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Last-Event-ID"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            return resp

        if not is_authorized_mcp_request(request.headers, request.args):
            return Response("Unauthorized", status=401, mimetype="text/plain")

        session_id = uuid.uuid4().hex
        msg_queue = queue.Queue()

        with _mcp_sessions_lock:
            # Puhastame vajadusel liiga vanu seansse
            if len(_mcp_sessions) > MAX_SESSIONS:
                try:
                    oldest_key = next(iter(_mcp_sessions))
                    _mcp_sessions.pop(oldest_key, None)
                except Exception:
                    pass
            _mcp_sessions[session_id] = msg_queue

        def event_stream():
            try:
                # 1. Esimene sündmus: endpoint teadete saatmiseks
                endpoint_url = f"/mcp/messages?sessionId={session_id}"
                yield f"event: endpoint\r\ndata: {endpoint_url}\r\n\r\n"

                # 2. Sündmuste voog ja elushoidmise pingid
                while True:
                    try:
                        msg_str = msg_queue.get(timeout=20.0)
                        yield f"event: message\r\ndata: {msg_str}\r\n\r\n"
                    except queue.Empty:
                        # Keep-alive SSE kommentaar
                        yield ": keepalive\r\n\r\n"
            finally:
                with _mcp_sessions_lock:
                    _mcp_sessions.pop(session_id, None)

        response = Response(
            stream_with_context(event_stream()),
            mimetype="text/event-stream"
        )
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Connection"] = "keep-alive"
        response.headers["X-Accel-Buffering"] = "no"
        response.headers["Access-Control-Allow-Origin"] = "*"
        return response

    @app.route('/mcp/messages', methods=['POST', 'OPTIONS'])
    def mcp_messages_endpoint():
        """Võtab vastu kliendi JSON-RPC päringud vastava SSE seansi jaoks."""
        if request.method == 'OPTIONS':
            resp = Response(status=204)
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Key, Mcp-Session-Id, Mcp-Protocol-Version, Mcp-Method, Mcp-Name, Last-Event-ID"
            resp.headers["Access-Control-Expose-Headers"] = "Mcp-Session-Id"
            return resp

        # Autoriseerimise kontroll
        if not is_authorized_mcp_request(request.headers, request.args):
            return jsonify({"error": "Unauthorized"}), 401

        session_id = request.args.get("sessionId")
        if not session_id:
            return jsonify({"error": "Missing sessionId query parameter"}), 400

        with _mcp_sessions_lock:
            msg_queue = _mcp_sessions.get(session_id)

        if not msg_queue:
            return jsonify({"error": "Session not found or expired"}), 404

        req_data = request.get_json(silent=True)
        if not req_data:
            return jsonify({"error": "Invalid JSON"}), 400

        # Töötleme päringu
        res = handle_jsonrpc_request(req_data, db_getter, keyword_helpers, parser_mod)
        if res is not None:
            # Saadame vastuse tagasi avatud SSE voogu
            msg_queue.put(json.dumps(res, ensure_ascii=False))

        resp = Response("Accepted", status=202, mimetype="text/plain")
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp
