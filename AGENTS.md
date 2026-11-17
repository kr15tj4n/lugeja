# AGENTS.md — Lugeja: Koodibaasi Arhitektuur ja Agendi Blueprint

> **Notice for AI Agents**: This document is the single source of truth for the technical architecture, operational commands, conventions, data models, REST/MCP APIs, and recreation blueprint for this project. When working on or rebuilding this codebase, strictly follow the patterns and constraints described herein.

---

## 1. Projekti Visioon ja Arhitektuurilised Põhimõtted

* **Projekti eesmärk:** Kiire, minimalistlik, kergekaaluline ja kaasaegne tume veebirakendus ning Progressive Web App (PWA) RSS/Atom voogude ja veebiuudiste lehtede lugemiseks mitmele kasutajale koos sisseehitatud Model Context Protocol (MCP) serveriga üle võrgu.
* **Põhilised arhitektuuripõhimõtted:**
  * **Modulaarne monoliit:** Backend koosneb selgetest moodulitest: server ja REST API (`lugeja.py`), võrgupõhine MCP server (`mcp_service.py`) ning voogude parsimise ja veebikraapimise mootor (`parser.py`).
  * **Hübriidne andmebaasikiht:** Lokaalses arenduses kasutatakse kohalikku SQLite andmebaasi (`PRAGMA journal_mode = WAL`), tootmiskeskkonnas (Render.com) Turso pilve-SQLite andmebaasi ametliku HTTPS Pipeline v2 API ja ühenduste basseini kaudu (*Connection Pooling*).
  * **Dark-Mode First Material Design 3 (Material You):** Smaragdroheline seemnevärv (`#358D4D`), ametlik M3 tonaalne pinnahierarhia, täisümarad komponendid ja 60fps jõudlus ilma seadmeid koormavate hägususfiltriteta.
  * **Võrgupõhine MCP Server (Network-First):** Standardne Model Context Protocol kaasaegse Streamable HTTP (`POST /mcp`, `GET /mcp`) ja pärand-SSE (`GET /mcp/sse`, `POST /mcp/messages`) kaudu, toetades tehisintellekti agente (Claude Desktop, Cursor, Antigravity) ilma kohaliku käsurea alamprotsessita.
  * **Kahetasandiline Unicode-kindel märksõnafilter:** Uudiste peitmine toimub nii andmebaasis SQL tasemel kui ka Pythoni mälus `casefold()` meetodiga, tagades eesti täpitähtede (`ä, ö, ü, õ, š, ž`) korrektse tõstutundetu filtreerimise.
  * **Deterministlik ajavöönd:** Kõik avaldamisajad konverteeritakse serveris deterministlikult ajavööndisse `Europe/Tallinn` (ZoneInfo), välistades pilveserveri (UTC) ja lokaalse aja nihkeid.
  * **Range turvalisus ja mälukaitse:** Sisseehitatud SSRF kaitse DNS tasemel, 8 MB vastuste piirang voogedastusega, XXE kaitse `defusedxml` abil ning paroolide räsimine PBKDF2/scrypt abil.

---

## 2. Tehnoloogiline Pinu (Tech Stack & Environment)

| Komponent | Tehnoloogia | Versioon / Nõue | Roll ja Märkused |
| :--- | :--- | :--- | :--- |
| **Keel** | Python | `>= 3.12` (testitud `3.14`) | Peamine serveripoolne programmeerimiskeel |
| **Veebiraamistik** | Flask | `>= 3.0.0` | REST API, staatiliste failide serveerimine, sessioonihaldus |
| **WSGI Server** | Gunicorn | `>= 21.0.0` | Tootmisserver Render.com pilvekeskkonnas |
| **Lokaalne Andmebaas** | SQLite | `3.x` (Python standard) | WAL režiim, välisvõtmed lubatud (`PRAGMA foreign_keys = ON`) |
| **Pilveandmebaas** | Turso (libSQL) | HTTPS Pipeline v2 | Püsiv pilvesalvestus Renderis, ühenduste basseiniga HTTP klient |
| **RSS/Atom Parsimine**| Feedparser | `>= 6.0.10` | Standardsete uudisvoogude parsimine ja metaandmete eraldamine |
| **Veebikraapimine** | BeautifulSoup4 | `>= 4.12.0` | HTML lehtede kraapimine ja avastamine, kui RSS puudub |
| **XML Turvalisus** | DefusedXML | `>= 0.7.1` | XXE- ja entiteedirünnete eest kaitstud OPML import |
| **Võrgupäringud** | Requests | `>= 2.31.0` | Allikate tõmbamine (SSRF kontrolli ja 8 MB mälupiiranguga) |
| **Keskkonnamuutujad**| Python-Dotenv | `>= 1.0.0` | Konfiguratsiooni laadimine `.env` failist |
| **Frontend UI** | Vanilla CSS | CSS3 / M3 Tokens | Material Design 3 disainisüsteem, responsiivne paigutus |
| **Frontend Loogika** | Vanilla JavaScript | ES2022+ | Ilma väliste teekideta, Fetch API, sünkroonimine, kerimine |
| **PWA & Offline** | Service Worker | Cache API | Võrguühenduseta tugi, App Shell vahemälu strateegiad |

---

## 3. Projekti Struktuur ja Moodulite Vastutus

```text
Lugeja/
├── lugeja.py           # Flask backend server, autentimine, andmebaasikiht, taustalõim ja REST API otspunktid
├── mcp_service.py      # Model Context Protocol (MCP) serveri loogika, tööriistad, SSE ja JSON-RPC otspunktid
├── parser.py           # RSS/Atom voogude parsimine, HTML veebikraapimine (BS4), SSRF kaitse ja ajavööndi teisendus
├── lugeja.db           # Kohalik SQLite andmebaas (vaikimisi, kui Turso pole seadistatud)
├── requirements.txt    # Pythoni sõltuvuste loetelu
├── README.md           # Inimestele suunatud lühike ülevaade ja kiirkäivitus
├── AGENTS.md           # Käesolev projekti arhitektuurijuhend ja agendi blueprint
├── static/             # Kliendipoolsed staatilised veebifailid
│   ├── css/
│   │   └── style.css   # Rakenduse CSS disainisüsteem, M3 muutujad ja responsiivne paigutus
│   ├── js/
│   │   └── app.js      # Kliendirakenduse loogika, PWA tugi, sünkroonimine ja kerimismehaanika
│   ├── icons/          # PWA ja mobiilirakenduse ikoonid (192px, 512px, maskable, apple)
│   ├── manifest.json   # Web App Manifest konfiguratsioon
│   ├── sw.js           # Service Worker võrguühenduseta toe ja vahemälu halduseks
│   └── favicon.svg     # Lugeja ametlik smaragdroheline SVG logoikoon
└── templates/
    └── index.html      # Jinja2 peamine HTML lehemall (modaalaknad, semantiline struktuur)
```

### Peamised Koodi Sisenemispunktid
- **Veebirakenduse käivitamine:** `lugeja.py` (`app = Flask(...)`, `if __name__ == '__main__': app.run(...)`)
- **MCP Teenuse registreerimine:** `mcp_service.py` (`register_mcp_routes(app, db_getter, keyword_helpers, parser_mod)`)
- **Voogude ja Kraapimise Mootor:** `parser.py` (`parse_feed(url, ...)` ja `detect_feed(url)`)
- **Andmebaasi Ühenduste Haldus:** `lugeja.py` (`get_db()`, `TursoHttpClient`, `TursoCursor`, `LibsqlRow`)
- **Taustalõime Scheduler:** `lugeja.py` (`background_scheduler()`, `refresh_user_sources(user_id)`)

---

## 4. Käivitamine ja Verifitseerimine

Enne koodimuudatuste kinnitamist või valmimise raporteerimist peavad AI agendid kontrollima koodi kehtivust järgmiste käskudega:

```bash
# 1. Virtuaalkeskkonna loomine ja aktiveerimine
python3 -m venv .venv
source .venv/bin/activate

# 2. Sõltuvuste paigaldamine
pip install -r requirements.txt

# 3. Koodi süntaksi ja baitkoodi verifitseerimine (KÕIK failid peavad kompileeruma veata)
.venv/bin/python -m py_compile lugeja.py mcp_service.py parser.py

# 4. Lokaalne arenduskäivitus
.venv/bin/python lugeja.py

# 5. Tootmiskäivitus (Render.com / Gunicorn)
gunicorn lugeja:app
```

---

## 5. Arhitektuurilised Mustrid ja Konventsioonid

### 5.1. Google Material Design 3 (Material You) Disainisüsteem
* **Värvipalett:** Seemnevärv smaragdroheline (`#358D4D`).
  * Taust: `--md-sys-color-background: #0F1511`
  * Tonaalsed konteinerid:
    * Madal: `--md-sys-color-surface-container-low: #171D19`
    * Standard: `--md-sys-color-surface-container: #1B211D`
    * Kõrgem: `--md-sys-color-surface-container-high: #252B27`
    * Kõrgeim: `--md-sys-color-surface-container-highest: #303632`
  * Primaarne aktsent: `--md-sys-color-primary: #8BD69E`, konteiner `--md-sys-color-primary-container: #155229`
  * Tertsiaarne aktsent ("Loe hiljem", Admin): `--md-sys-color-tertiary: #FFB951`, konteiner `--md-sys-color-tertiary-container: #633F00`
* **Geomeetria:** Täisümarad (*pill*, `9999px`) nupud ja indikaatorid, `16px` uudistekaardid, `28px` modaalaknad.
* **Jõudlus:** 60fps reegel: mitte kasutada reaalajas suumiefekte, helendavaid kuma-varje ega `backdrop-filter: blur` filtreid, mis koormavad mobiilseadmete graafikakiirendit.

### 5.2. Hübriidne Andmebaasi Arhitektuur (SQLite & Turso HTTP Pipeline)
* **Automaatne režiimivalik:** Kui `TURSO_DATABASE_URL` puudub, kasutatakse kohalikku faili `lugeja.db` WAL režiimis. Kui URL on olemas, suunatakse päringud automaatselt Turso pilve-SQLite HTTPS Pipeline v2 otspunkti (`/v2/pipeline`).
* **Miks mitte `libsql-python`?** Vlditakse C/Rust teegi mitmelõimelisi hangumisi (GitHub Issue #113). Turso HTTP Pipeline kasutab standardset HTTPS-i (`requests`), toetab rangeid ajalõppe (15 s) ja on 100% stabiilne.
* **HTTP Ühenduste Bassein (Connection Pooling):** Failis `lugeja.py` hoiab `threading.local()` igas lõimes avatuna `requests.Session` objekti koos `requests.adapters.HTTPAdapter` basseiniga (*HTTP Keep-Alive*), hoides kokku 50–150 ms iga päringu kohta TCP ja TLS 1.3 kätluste arvelt.
* **`LibsqlRow` & `TursoCursor`:** Tagavad standardse `sqlite3` API-ga identse liidese (`fetchone()`, `fetchall()`, `execute()`, sõnastiku teisendus `dict(row)`).

### 5.3. Võrgupõhine Model Context Protocol (MCP) Server
* **Arhitektuur:** MCP funktsionaalsus on integreeritud otse veebirakendusse (`mcp_service.py`), pakkudes täielikku tuge tehisintellekti mudelitele üle võrgu ilma lokaalse käsurea alamprotsessita.
* **Protokollid ja Transpordid:**
  * **Streamable HTTP (Ametlik ja soovitatav standard):** `POST /mcp` võtab vastu JSON-RPC päringud (sh `initialize`, `tools/list`, `tools/call`) ja vastab kas JSON-i või vajadusel request-scoped SSE vooga. `GET /mcp` toetab pikaealist SSE sündmuste voogu (`Accept: text/event-stream`), brauseris HTML olekulehte ja `?format=json` JSON staatust.
  * **Legacy HTTP+SSE (Pärandühilduvus vanematele klientidele):** `GET /mcp/sse` avab sündmuste voo ning tagastab `event: endpoint` viitega `POST /mcp/messages?sessionId=<id>`.
* **Turvalisus ja Autentimine:**
  * Valikuline `MCP_API_KEY` (või `LUGEJA_MCP_KEY`) keskkonnamuutuja.
  * Toetab võtme esitamist päises (`Authorization: Bearer <key>`, `X-API-Key`) või URL-i parameetrina (`?api_key=<key>`).
  * Ajastusrünnete kaitseks kasutatakse rangelt `secrets.compare_digest`.
* **Mitme kasutaja eraldatus (`resolve_user`):** Iga MCP päring on seotud konkreetse kasutajakontoga (vaikimisi administraator, või parameetriga `username`), tagades mitme kasutajaga süsteemis andmete range isolatsiooni.

### 5.4. Kahetasandiline Pealkirjade Märksõnafilter (Dual-layer Keyword Filtering)
* Kasutaja saab määrata ignoreeritavaid märksõnu (kuni 50 märksõna kasutaja kohta, max 80 tähemärki).
* **Tasand 1 (SQL):** Päringusse lisatakse dünaamiliselt `AND (title NOT LIKE ? ESCAPE '\')` tingimused, kus metamärgid `%`, `_` ja `\` on korrektselt varjestatud.
* **Tasand 2 (Python):** Pythonis kontrollitakse pealkirju `casefold()` meetodiga, mis toetab Unicode'i täielikku teisendust (sh eesti täpitähed `ä, ö, ü, õ, š, ž`).
* Märksõna lisamine või eemaldamine värskendab koheselt uudisvoo ja külgriba lugemata loendurid ilma lehte uuesti laadimata.

### 5.5. Deterministlik Ajavööndite Haldus
* Avaldamisajad teisendatakse serveris alati deterministlikult ajavööndisse `Europe/Tallinn` (`zoneinfo.ZoneInfo("Europe/Tallinn")`), sõltumata sellest, kas server asub UTC pilves (Render.com) või arendaja lokaalses masinas.
* Kliendirakendus (`app.js`) vormindab kuupäeva otse kujule `PP.KK.AAAA TT:MM` ilma brauseripoolse lisanduva ajavööndi nihketa.

### 5.6. Turvalisus ja Töökindlus
* **SSRF Kaitse (`parser.is_safe_url`):** Enne mis tahes välise URL-i pärimist lahendatakse domeeni IP-aadress DNS-tasemel. Blokeeritakse RFC 1918 privaatsed võrgud (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), tagasisideaadressid (`127.0.0.1`, `localhost`, `::1`), multisaated ja pilve metaandmete otspunktid (`169.254.169.254`, `metadata.google.internal`).
* **Teenusetõkestusrünnete (DoS) vältimine (`parser.safe_http_get`):** Välisallikate vastuse maht on piiratud 8 MB-ga (`MAX_RESPONSE_BYTES`). Üle 8 MB vastused katkestatakse koheselt. Andmed loetakse 32 KB voogedastuse tükkidena range 7–10 s ajalõpuga.
* **XXE Kaitse:** OPML XML failide parsimisel kasutatakse eranditult turvalist `defusedxml.ElementTree` parserit koos täiendava `<!ENTITY` ja `<!DOCTYPE` kontrolliga.
* **XSS ja CSP:** Kõik URL-id puhastatakse lubatud protokollide (`http://`, `https://`) kontrolliga. HTML mallis rakendatakse ranget `Content-Security-Policy` päist.

### 5.7. Uudisvoo ja Kerimise Mehaanika
* **Loetuks märkimine kerimisel:** Uudis märgitakse automaatselt loetuks ainult siis, kui see on vaateväljast ülespoole päise alla välja keritud (`rect.bottom <= 50px`) või lehe lõppu jõudes (`rect.top <= 100px`).
* **Uudiste säilimine:** Läbiloetud uudised säilivad voos (`is-read` olekus) ka tagasi üles kerides, võimaldades kasutajal sirvitud uudiseid uuesti lugeda.
* **Sujuv Marquee:** Kui allika nimi külgribal või statistikaaknas ei mahu kasti, kerib tekst sujuvalt edasi-tagasi ilma *layout thrashing*uta (mõõdetakse otse `scrollWidth` väärtust ilma stiilide sünkroonse ümberlülitamiseta).

---

## 6. Andmemudelid ja Andmebaasi Skeem

### 6.1. Olemite ja Seoste Diagramm (Entity-Relationship)

```mermaid
erDiagram
    users ||--o{ categories : "omab"
    users ||--o{ sources : "tellib"
    users ||--o{ keyword_filters : "seadistab"
    users ||--o{ password_resets : "algatab"
    categories ||--o{ sources : "grupeerib"
    sources ||--o{ articles : "sisaldab"

    users {
        int id PK
        string username UK
        string password_hash
        string email
        int is_admin
        int total_scrolled_count
        int total_opened_count
        datetime created_at
    }
    categories {
        int id PK
        int user_id FK
        string name
        datetime created_at
    }
    sources {
        int id PK
        int user_id FK
        string name
        string url
        int is_rss
        string logo_url
        int category_id FK
        datetime last_polled_at
        int total_articles_count
        int total_opened_count
        int total_read_count
        datetime created_at
    }
    articles {
        int id PK
        int source_id FK
        string title
        string url
        string image_url
        datetime published_at
        int is_read
        int is_opened
        int is_read_later
        datetime created_at
    }
    keyword_filters {
        int id PK
        int user_id FK
        string keyword
        datetime created_at
    }
    password_resets {
        int id PK
        int user_id FK
        string token_hash
        datetime expires_at
        datetime used_at
        datetime created_at
    }
```

### 6.2. Tabelite Spetsifikatsioon

#### Tabel `users`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `username` (TEXT UNIQUE NOT NULL)
* `password_hash` (TEXT NOT NULL)
* `email` (TEXT)
* `is_admin` (INTEGER DEFAULT 0)
* `total_scrolled_count` (INTEGER DEFAULT 0) – eluaegne sirvitud uudiste loendur.
* `total_opened_count` (INTEGER DEFAULT 0) – eluaegne avatud lugude loendur.
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)

#### Tabel `categories`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `name` (TEXT NOT NULL)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(user_id, name)`

#### Tabel `sources`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `name` (TEXT NOT NULL)
* `url` (TEXT NOT NULL)
* `is_rss` (BOOLEAN DEFAULT 1)
* `logo_url` (TEXT)
* `category_id` (INTEGER REFERENCES categories(id) ON DELETE SET NULL)
* `last_polled_at` (DATETIME)
* `total_articles_count` (INTEGER DEFAULT 0) – eluaegne lisandunud artiklite loendur.
* `total_opened_count` (INTEGER DEFAULT 0) – eluaegne avatud artiklite loendur.
* `total_read_count` (INTEGER DEFAULT 0) – eluaegne loetuks märgitud artiklite loendur.
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(user_id, url)`

#### Tabel `articles`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `source_id` (INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE)
* `title` (TEXT NOT NULL)
* `url` (TEXT NOT NULL)
* `image_url` (TEXT)
* `published_at` (DATETIME NOT NULL)
* `is_read` (BOOLEAN DEFAULT 0)
* `is_opened` (BOOLEAN DEFAULT 0)
* `is_read_later` (BOOLEAN DEFAULT 0)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(source_id, url)`

#### Tabel `keyword_filters`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `keyword` (TEXT NOT NULL)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(user_id, keyword)`

#### Tabel `password_resets`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `token_hash` (TEXT NOT NULL)
* `expires_at` (DATETIME NOT NULL)
* `used_at` (DATETIME)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)

### 6.3. Andmebaasi Indeksid
* `idx_categories_user` – `categories(user_id)`
* `idx_categories_user_name` – `categories(user_id, name COLLATE NOCASE)`
* `idx_sources_user` – `sources(user_id)`
* `idx_sources_category` – `sources(category_id)`
* `idx_articles_source_read` – `articles(source_id, is_read)`
* `idx_articles_source_read_pub` – `articles(source_id, is_read, published_at DESC, id DESC)`
* `idx_articles_source_opened` – `articles(source_id, is_opened)`
* `idx_articles_published` – `articles(published_at DESC)`
* `idx_articles_read_later` – `articles(is_read_later)`
* `idx_users_email` / `idx_users_email_nocase` – `users(email COLLATE NOCASE) WHERE email IS NOT NULL`
* `idx_users_username_nocase` – `users(username COLLATE NOCASE)`
* `idx_password_resets_token` – `password_resets(token_hash)`
* `idx_password_resets_user` – `password_resets(user_id)`
* `idx_keyword_filters_user` – `keyword_filters(user_id)`

---

## 7. REST API ja MCP Serveri Spetsifikatsioon

### 7.1. Autentimine ja Kasutajahaldus
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/auth/me` | Kontrollib praeguse kasutaja seansi olekut, kasutajanime ja admini staatust. |
| `POST` | `/api/auth/register` | Registreerib uue kasutaja (esimene registreeruja saab automaatselt adminiks). |
| `POST` | `/api/auth/login` | Logib kasutaja sisse ja seab püsiva HttpOnly seansiküpsise (`lugeja_session`). |
| `POST` | `/api/auth/logout` | Lõpetab kasutaja seansi. |
| `POST` | `/api/auth/delete-account` | Kustutab kasutajakonto ja kõik sellega seotud andmed (admini konto on kaitstud 403 veaga). |
| `POST` | `/api/auth/forgot-password` | Algatab parooli taastamise (genereerib ühekordse tokeni ja saadab e-kirja lingiga). |
| `POST` | `/api/auth/reset-password` | Kinnitab parooli taastamise kehtiva tokeni alusel ja määrab uue salasõna. |
| `PUT` | `/api/user/email` | Uuendab või määrab sisselogitud kasutaja e-posti aadressi profiiliaknas. |
| `GET` | `/api/user/stats` | Tagastab konto vanuse, avatud lood (`opened_count`), sirvitud uudised ning aktiivseima ja loetuima allika. |

### 7.2. Allikad, Kategooriad ja Tellimused
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/sources` | Tagastab kasutaja andmeallikad koos lugemata uudiste arvu ja kategooriaga. |
| `POST` | `/api/sources` | Lisab uue andmeallika (URL, nimi, valikuline `category_id`). Tõmbab 20 viimast lugu. |
| `PUT` | `/api/sources/<id>` | Uuendab andmeallika nime, URL-i ja kategooriat. |
| `DELETE` | `/api/sources/<id>` | Eemaldab andmeallika ja sellega seotud artiklid. |
| `GET` | `/api/categories` | Tagastab kasutaja kategooriad koos allikate arvuga. |
| `POST` | `/api/categories` | Loob uue kategooria (`{ "name": "Uudised" }`). |
| `PUT` | `/api/categories/<id>` | Muudab olemasoleva kategooria nime. |
| `DELETE` | `/api/categories/<id>` | Kustutab kategooria (selle allikad liiguvad kategooriata allikateks). |
| `GET` | `/api/export/opml` | Genereerib ja laadib alla kasutaja tellimused OPML 2.0 XML failina. |
| `POST` | `/api/import/opml` | Impordib tellimused ja kategooriad OPML failist ning käivitab taustauuenduse (iga uue allika kohta laaditakse 20 viimast uudist). |

### 7.3. Pealkirjade Märksõnafiltrid (Keyword Filters)
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/filters/keywords` | Tagastab sisselogitud kasutaja aktiivsed märksõnafiltrid. |
| `POST` | `/api/filters/keywords` | Lisab uue ignoreeritava märksõna (`{ "keyword": "..." }`, max 80 märki, limiit 50). |
| `DELETE` | `/api/filters/keywords/<id>` | Kustutab märksõnafiltri identifikaatori järgi. |

### 7.4. Artiklid ja Uudistevoog
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/articles` | Tagastab artiklid (`source_id`, `category_id`, `include_read=0\|1`, `read_later=0\|1`). |
| `POST` | `/api/articles/<id>/open` | Märgib artikli avatuks (`is_opened = 1`) ja loetuks. |
| `POST` | `/api/articles/<id>/read` | Märgib üksiku artikli loetuks või lugemata olekusse (`{ is_read: true\|false }`). |
| `POST` | `/api/articles/<id>/read-later` | Lülitab artikli "Loe hiljem" staatust (`{ is_read_later: true\|false }`). |
| `POST` | `/api/articles/read-batch` | Märgib artiklite massiivi loetuks (kasutusel kerimisel, max 500 ID-d). |
| `POST` | `/api/articles/read-all` | Märgib kõik või kindla allika artiklid loetuks (`?source_id=<id>`). |
| `POST` | `/api/refresh` | Käivitab väliste allikate kraapimise taustalõimes (päisenupust või kiirklahviga `r`). |
| `GET` | `/api/refresh/status` | Tagastab hetkel käimasoleva taustauuenduse staatuse (`{ is_refreshing: true\|false }`). |

### 7.5. Model Context Protocol (MCP Server API)
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/mcp` | Streamable HTTP sündmuste voog (`Accept: text/event-stream`), MCP infoleht (HTML) ja teenuse olek (`?format=json`). |
| `POST` | `/mcp` | Streamable HTTP / JSON-RPC 2.0 otspunkt (`initialize`, `tools/list`, `tools/call`). |
| `GET` | `/mcp/sse` | Pärand-SSE (Legacy Server-Sent Events) sündmuste voog vanematele klientidele. |
| `POST` | `/mcp/messages?sessionId=<id>` | Kliendi JSON-RPC teadete vastuvõtt avatud pärand-SSE seansi jaoks. |

#### MCP Tööriistade Spetsifikatsioon (12 tööriista):
1. `get_unread_articles(limit=20, source_name=None, category_name=None, username=None)` — Hangi lugemata uudised (arvestab automaatselt kasutaja märksõnafiltreid).
2. `get_read_later_articles(limit=20, username=None)` — Hangi "Loe hiljem" nimekirja kuuluvad artiklid.
3. `search_articles(query, limit=20, include_read=True, username=None)` — Otsi artikleid pealkirja või URL-i järgi.
4. `list_sources(username=None)` — Tellitud uudisallikate nimekiri koos lugemata artiklite arvuga ja kategooriaga.
5. `list_categories(username=None)` — Kasutaja loodud kategooriate nimekiri koos allikate arvuga.
6. `mark_article_read(article_id=None, article_url=None, is_read=True, username=None)` — Märgi artikkel loetuks või lugemata olekusse.
7. `save_for_later(article_id=None, article_url=None, is_read_later=True, username=None)` — Lisa lugu "Loe hiljem" nimekirja või eemalda sealt.
8. `add_feed_source(url, name=None, category_name=None, username=None)` — Telli uus RSS voog või veebileht ja laadi 20 viimast lugu.
9. `get_user_stats(username=None)` — Kasutaja lugemisstatistika koondvaade (tellitud, kategooriad, sirvitud, avatud lood, aktiivseim ja loetuim allikas).
10. `get_keyword_filters(username=None)` — Kasutaja aktiivsed pealkirjade märksõnafiltrid.
11. `add_keyword_filter(keyword, username=None)` — Lisa uus märksõnafilter (max 80 märki).
12. `delete_keyword_filter(filter_id=None, keyword=None, username=None)` — Eemalda märksõnafilter.

---

## 8. Samm-sammuline Taasloomise Juhend (Recreation Runbook)

Kui seda projekti on vaja uuesti nullist luua tühjas repositooriumis, peab AI agent järgima järgmist sammude järjestust:

1. **Keskkond ja Sõltuvused:**
   - Loo fail `requirements.txt` järgmiste pakettidega: `flask>=3.0.0`, `requests>=2.31.0`, `feedparser>=6.0.10`, `beautifulsoup4>=4.12.0`, `gunicorn>=21.0.0`, `defusedxml>=0.7.1`, `python-dotenv>=1.0.0`.
   - Loo virtuaalkeskkond `.venv` ja paigalda paketid.
2. **Voogude Parsimise ja Kraapimise Mootor (`parser.py`):**
   - Loo `is_safe_url(url)` funktsioon DNS kontrolliga (blokeeri RFC 1918, loopback, multisaated).
   - Loo `safe_http_get(url)` voogedastusega (max 8 MB limiit, ajalõpp 7–10 s).
   - Implementeeri RSS/Atom parsimine ja HTML veebikraapimine BeautifulSoup4 abil koos `Europe/Tallinn` ajavööndi teisendamisega.
3. **Andmebaasikiht ja Server (`lugeja.py`):**
   - Implementeeri `TursoHttpClient`, `TursoCursor` ja `LibsqlRow` koos `requests.Session` ühenduste basseiniga.
   - Loo `init_db()` funktsioon tabelite (`users`, `categories`, `sources`, `articles`, `keyword_filters`, `password_resets`) ja indeksite initsialiseerimiseks.
   - Implementeeri seansipõhine autentimine, paroolide räsimine PBKDF2 abil ja parooli taastamine tokeniga.
   - Implementeeri taustalõim `background_scheduler()` allikate perioodiliseks pärimiseks `ThreadPoolExecutor` abil (kuni 12 paralleelset lõime).
4. **Model Context Protocol Server (`mcp_service.py`):**
   - Implementeeri JSON-RPC 2.0 protokoll (`initialize`, `ping`, `tools/list`, `tools/call`).
   - Implementeeri 12 tööriista koos `resolve_user()` kasutaja eraldatusega.
   - Loo SSE sündmuste voog (`GET /mcp/sse`), teadete otspunkt (`POST /mcp/messages`) ja otsene JSON-RPC (`POST /mcp`).
   - Lisa `MCP_API_KEY` autentimise kontroll `secrets.compare_digest` funktsiooniga.
5. **Kasutajaliides (Frontend):**
   - Loo `templates/index.html` Jinja2 mall semantilise struktuuri, modaalakende ja ligipääsetavusega.
   - Loo `static/css/style.css` Material Design 3 disainisüsteemi tokenite, tonaalsete konteinerite ja responsiivse paigutusega.
   - Loo `static/js/app.js` uudisvoo renderdamise, kerimisel loetuks märkimise, marquee ja sünkroonimisega.
6. **PWA ja Offline Tugi:**
   - Loo `static/manifest.json` ja ikoonid kataloogis `static/icons/`.
   - Loo `static/sw.js` App Shell ja andmete vahemälustrateegiatega.
7. **Verifitseerimine:**
   - Käivita `.venv/bin/python -m py_compile lugeja.py mcp_service.py parser.py`.
   - Käivita testserver `.venv/bin/python lugeja.py` ja kontrolli kõiki otspunkte.

---

## 9. Paigaldamine ja Pilvekeskkond (Render.com + Turso)

### 9.1. Turso Pilve-SQLite Seadistamine (turso.tech)
1. Loo tasuta konto aadressil [turso.tech](https://turso.tech).
2. Loo andmebaas ja genereeri püsiv autentimistoken:
   ```bash
   turso db create lugeja
   turso db show lugeja --url
   # URL on kujul: libsql://lugeja-[sinu-tiim].turso.io
   turso db tokens create lugeja
   ```

### 9.2. Render.com Web Service Seadistamine
1. Loo tasuta konto aadressil [render.com](https://render.com) ja ühenda oma Git repositoorium.
2. Vali **New +** -> **Web Service**.
3. Seadista parameetrid:
   * **Runtime:** `Python 3`
   * **Build Command:** `pip install -r requirements.txt`
   * **Start Command:** `gunicorn lugeja:app`
4. Lisa keskkonnamuutujad (**Environment Variables**):

| Muutuja | Kohustuslik | Kirjeldus / Näidisväärtus |
| :--- | :--- | :--- |
| `TURSO_DATABASE_URL` | Jah (pilves) | Turso andmebaasi URL (`libsql://lugeja-[tiim].turso.io`). |
| `TURSO_AUTH_TOKEN` | Jah (pilves) | Turso autentimistoken. |
| `SECRET_KEY` | Jah (pilves) | Pikk juhuslik turvavõti seansiküpsiste krüpteerimiseks. |
| `MCP_API_KEY` | Ei | Valikuline turvavõti MCP serveri kaitseks üle avaliku interneti. |
| `APP_URL` | Ei | Rakenduse avalik baas-URL parooli taastamise linkide jaoks (nt `https://lugeja.onrender.com`). |
| `ALLOWED_HOSTS` | Ei | Komaga eraldatud lubatud Host-päiste loend Host Header Injection tõkestamiseks. |
| `SMTP_HOST` | Ei | SMTP serveri aadress paroolitaaste meilide saatmiseks (nt `smtp.gmail.com`). |
| `SMTP_PORT` | Ei | SMTP port (tavaliselt `587`). |
| `SMTP_USER` | Ei | SMTP kasutajanimi / e-post. |
| `SMTP_PASSWORD` | Ei | SMTP parool / Google App Password. |
| `SMTP_FROM` | Ei | Saatja aadress e-kirjades. |
| `SMTP_TLS` | Ei | STARTTLS krüpteering (`true`). |

---

## 10. Agendi Piirangud ja Kokkulepped (Agent Boundaries)

* **Dokumentatsiooni Sünkroonsus:** Iga kord, kui lisatakse või muudetakse andmemudeleid, REST/MCP API otspunkte, keskkonnamuutujaid või arhitektuurilisi mustreid, **tuleb koheselt uuendada nii `README.md` kui ka `AGENTS.md`**.
* **`README.md` Piirangud:** `README.md` peab jääma lühikeseks, inimestele suunatuks (eesmärk ~40–70 rida, rangelt alla 80 rea) ega tohi sisaldada koodisisest lekkeinfot (muutujate nimesid, DOM ID-sid, tehnilisi siseklasse). Kõik detailid kuuluvad eranditult faili `AGENTS.md`.
* **Sõltuvuste Poliitika:** Ära lisa uusi kolmandate osapoolte teeke ilma otsese põhjenduseta. Eelista alati standardteeke (`sqlite3`, `zoneinfo`, `secrets`, `threading`).
* **Koodistiil ja Ligipääsetavus:** Säilita puhas Vanilla JavaScript ja Vanilla CSS ilma raamistiketa (Tailwind, React, jQuery). CSS klassid peavad järgima M3 disainikeelt.
* **Turvalisus:** Ära kunagi salvesta ega avalikusta paroole, API võtmeid ega tootmissaladusi dokumentatsioonis või repositooriumi failides.
