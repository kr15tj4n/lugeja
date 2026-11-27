# AGENTS.md — Lugeja: Koodibaasi Arhitektuur ja Agendi Blueprint

> **Notice for AI Agents**: This document is the single source of truth for the technical architecture, operational commands, conventions, data models, REST APIs, and recreation blueprint for this project. When working on or rebuilding this codebase, strictly follow the patterns and constraints described herein.

---

## 1. Projekti Visioon ja Arhitektuurilised Põhimõtted

* **Projekti eesmärk:** MCP-keskne uudisteteenus (*headless news feed engine*) koos Material Design 3 haldusliidesega (*Control Plane*) RSS/Atom ja JSON voogude (sh Reddit `.json` ja JSON Feed v1/v1.1) ning veebiuudiste lehtede kogumiseks, filtreerimiseks ning AI agentidele vahendamiseks mitmele kasutajale.
* **Põhilised arhitektuuripõhimõtted:**
  * **MCP-First Headless Arhitektuur:** Uudiste lugemine, analüüs ja süsteemne tarbimine on delegeeritud tehisintellekti agentidele (nt Google Gemini, Claude, Cursor, Antigravity) läbi Model Context Protocol (MCP) liidese. Veebirakendus toimib puhta halduslauana (*Control Plane Dashboard*).
  * **Control Plane Halduslaud:** Administreerimisliides allikate tellimiseks, siltide lisamiseks, märksõnade musta nimekirja haldamiseks ja import/ekspordiks, "Loe hiljem" nimekirja jälgimiseks, MCP ligipääsuvõtmete konfigureerimiseks ning süsteemi diagnostikaks.
  * **Agentide Isehaldav Võimekus:** AI agendid omavad MCP tööriistade kaudu täielikku autonoomset haldusvõimekust: saavad ise tellida uusi allikaid (`add_source`), eemaldada allikaid (`remove_source`), pärida märksõnafiltreid (`list_keyword_filters`) ning lisada ja eemaldada musta nimekirja reegleid (`add_keyword_filter`, `add_keyword_filters`, `remove_keyword_filter`).
  * **Paindlikud Sildid (Tags) Kategooriate Asemel:** Jäigad 1:N kategooriate tabelid on asendatud komaga eraldatud dünaamiliste siltidega (`tags`) allika juures. Ühel allikal võib olla mitu silti (nt `uudised, tehnoloogia, eesti`), mida saab filtreerida nii veebiliideses kui ka MCP päringutes.
  * **Hübriidne Andmebaasikiht:** Lokaalses arenduses kasutatakse kohalikku SQLite andmebaasi (`PRAGMA journal_mode = WAL`), tootmiskeskkonnas (Railway.com / Render.com) Turso pilve-SQLite andmebaasi ametliku HTTPS Pipeline v2 API ja ühenduste basseini kaudu (*Connection Pooling*).
  * **Material Design 3 (Material You) Kujundus:** Smaragdroheline seemnevärv (`#358D4D`), ametlik M3 tonaalne pinnahierarhia, täisümarad pill-kujulised nupud ja märgid, puhas tabelivaade ja 60fps jõudlus.
  * **Kahetasandiline Unicode-kindel Märksõnafilter:** Uudiste peitmine toimub nii andmebaasis SQL tasemel kui ka Pythoni mälus `casefold()` meetodiga, tagades eesti täpitähtede (`ä, ö, ü, õ, š, ž`) korrektse tõstutundetu filtreerimise. Toetatud on musta nimekirja eksport ja import (.txt / .json).
  * **Deterministlik Ajavöönd:** Kõik avaldamisajad konverteeritakse serveris deterministlikult ajavööndisse `Europe/Tallinn` (ZoneInfo), välistades pilveserveri (UTC) ja lokaalse aja nihkeid.
  * **Range Turvalisus ja Mälukaitse:** Sisseehitatud SSRF kaitse DNS tasemel, 8 MB vastuste piirang voogedastusega, XXE kaitse `defusedxml` abil ning paroolide räsimine PBKDF2/scrypt abil.
  * **Pilvepõhine Model Context Protocol (MCP) ja OAuth 2.1 Server:** Sisseehitatud kaasaegne Streamable HTTP server (`/mcp`, spetsifikatsioon `2025-03-26`), mis pakub 19 spetsialiseeritud tööriista (sh teemade klasterdamine, lehitsemine, allikapõhine tasakaalustus `get_unread_news`, täielik allikate ja filtrite isehaldus, süsteemi tervis ja eelvaade), 5 ressurssi, 3 ressursimalli ja 5 valmisprompti koos JSON-RPC 2.0, standardse OAuth 2.1 (PKCE) ja Bearer tokeni toega.

---

## 2. Tehnoloogiline Pinu (Tech Stack & Environment)

| Komponent | Tehnoloogia | Versioon / Nõue | Roll ja Märkused |
| :--- | :--- | :--- | :--- |
| **Keel** | Python | `>= 3.12` (testitud `3.14`) | Peamine serveripoolne programmeerimiskeel |
| **Veebiraamistik** | Flask | `>= 3.0.0` | REST API, staatiliste failide serveerimine, sessioonihaldus |
| **WSGI Server** | Gunicorn | `>= 21.0.0` | Tootmisserver Railway.com ja Render.com pilvekeskkonnas |
| **Lokaalne Andmebaas** | SQLite | `3.x` (Python standard) | WAL režiim, välisvõtmed lubatud (`PRAGMA foreign_keys = ON`) |
| **Pilveandmebaas** | Turso (libSQL) | HTTPS Pipeline v2 | Püsiv pilvesalvestus pilves (Railway / Render), ühenduste basseiniga HTTP klient |
| **RSS/Atom Parsimine**| Feedparser | `>= 6.0.10` | Standardsete uudisvoogude parsimine ja metaandmete eraldamine |
| **JSON Vood & Reddit**| Python `json` standard | Standard | JSON Feed v1/v1.1, Reddit Listing API ja üldised JSON uudistevood |
| **Veebikraapimine** | BeautifulSoup4 | `>= 4.12.0` | HTML lehtede kraapimine ja avastamine, kui RSS puudub |
| **XML Turvalisus** | DefusedXML | `>= 0.7.1` | XXE- ja entiteedirünnete eest kaitstud OPML import |
| **Võrgupäringud** | Requests | `>= 2.31.0` | Allikate tõmbamine (SSRF kontrolli ja 8 MB mälupiiranguga) |
| **Keskkonnamuutujad**| Python-Dotenv | `>= 1.0.0` | Konfiguratsiooni laadimine `.env` failist |
| **Frontend UI** | Vanilla CSS | CSS3 / M3 Tokens | Material Design 3 disainisüsteem, responsiivne paigutus |
| **Frontend Loogika** | Vanilla JavaScript | ES2022+ | Ilma väliste teekideta, Fetch API, sünkroonimine, reaalajas ping test |
| **PWA & Offline** | Service Worker | Cache API | Võrguühenduseta tugi, App Shell vahemälu strateegiad |
| **MCP Protokoll** | Streamable HTTP | `2025-03-26` (JSON-RPC 2.0) | Tehisintellekti agentide liides 19 tööriistaga uudiste pärimiseks, otsinguks, klasterdamiseks, analüüsiks ja halduseks |

---

## 3. Projekti Struktuur ja Moodulite Vastutus

```text
Lugeja/
├── lugeja.py           # Flask backend server, autentimine, andmebaasikiht, taustalõim ja REST API otspunktid
├── parser.py           # RSS/Atom ja JSON voogude parsimine, HTML kraapimine (BS4), SPA/JS diagnostika, SSRF kaitse ja ajavööndi teisendus
├── mcp_server.py       # MCP Streamable HTTP JSON-RPC 2.0 server (19 tööriista, ressursid ja mallid, promptid, OAuth 2.1)
├── lugeja.db           # Kohalik SQLite andmebaas (vaikimisi, kui Turso pole seadistatud)
├── railway.toml        # Railway pilveplatvormi konfiguratsioon (Nixpacks, Gunicorn käivitus ja tervisekontroll)
├── requirements.txt    # Pythoni sõltuvuste loetelu
├── README.md           # Inimestele suunatud ülevaade, AI klientide seadistus ja praktilised kasutusnäited
├── AGENTS.md           # Käesolev projekti arhitektuurijuhend ja agendi blueprint
├── static/             # Kliendipoolsed staatilised veebifailid
│   ├── css/
│   │   └── style.css   # Control Plane M3 disainisüsteem, responsiivsed mobiilikaardid, tabelid, märgid ja kiibid
│   ├── js/
│   │   └── app.js      # Control Plane loogika, REST API sünkro, allika hoiatused, MCP ping test, OPML ja filtrite I/O
│   ├── icons/          # PWA ja mobiilirakenduse ikoonid (icon.svg, 192px, 512px, maskable, apple)
│   ├── manifest.json   # Web App Manifest konfiguratsioon
│   ├── sw.js           # Service Worker võrguühenduseta toe ja vahemälu halduseks
│   └── favicon.svg     # Lugeja ametlik smaragdroheline SVG logoikoon
└── templates/
    └── index.html      # Jinja2 peamine HTML lehemall (Control Plane halduslaud, modaalid, autentimiskiht)
```

### Peamised Koodi Sisenemispunktid
- **Veebirakenduse käivitamine:** `lugeja.py` (`app = Flask(...)`, `if __name__ == '__main__': app.run(...)`)
- **Voogude ja Kraapimise Mootor:** `parser.py` (`fetch_articles(source_url, ...)`, `discover_source(url)`, `detect_dynamic_js_shell(...)`, `find_domain_rss_suggestion(...)` ja `extract_article_content(url)`)
- **MCP Server:** `mcp_server.py` (`/mcp` otspunkt, `TOOLS` (19 tk), `RESOURCES` (5 tk), `RESOURCE_TEMPLATES` (3 tk), `PROMPTS` (5 tk), JSON-RPC käitleja)
- **Andmebaasi Ühenduste Haldus:** `lugeja.py` (`get_db_connection()`, `TursoHttpClient`, `TursoCursor`, `LibsqlRow`)
- **Taustalõime Scheduler:** `lugeja.py` (`background_scheduler()`, `refresh_all_sources(..., user_id=...)`)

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
.venv/bin/python -m py_compile lugeja.py parser.py mcp_server.py

# 4. Lokaalne arenduskäivitus
.venv/bin/python lugeja.py

# 5. Tootmiskäivitus (Railway / Render / Gunicorn)
gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile - lugeja:app
```

---

## 5. Arhitektuurilised Mustrid ja Konventsioonid

### 5.1. Material Design 3 Control Plane Dashboard
* **Värvipalett:** Seemnevärv smaragdroheline (`#358D4D`).
  * Taust: `--md-sys-color-background: #0F1511`
  * Tonaalsed konteinerid:
    * Madal: `--md-sys-color-surface-container-low: #171D19`
    * Standard: `--md-sys-color-surface-container: #1B211D`
    * Kõrgem: `--md-sys-color-surface-container-high: #252B27`
    * Kõrgeim: `--md-sys-color-surface-container-highest: #303632`
  * Primaarne aktsent: `--md-sys-color-primary: #8BD69E`, konteiner `--md-sys-color-primary-container: #155229`
  * Tertsiaarne aktsent (Admin): `--md-sys-color-tertiary: #FFB951`, konteiner `--md-sys-color-tertiary-container: #633F00`
* **Halduslaua Sektsioonid (`index.html`):**
  1. **Päis (Header):** Brändi logo, "MCP Juhtpaneel" staatusmärk, reaalajas pöörleva ikooniga taustauuenduse nupp ning kasutaja kujuga ikooniga konto nupp (`#btnUserMenu`; väljalogimine asub kasutajaprofiili modaalis).
  2. **Diagnostika Kaardid (Overview KPIs):** Allikate koguarv, tehisintellektile kättesaadavate lugemata artiklite arv, "Loe hiljem" salvestatud lugude arv ning viimase voo uuenduse aeg koos aktiivse andmebaasi mootoriga (Turso või SQLite WAL).
  3. **Administraatori Kontode Ülevaade (Admin Users Overview — ainult adminile):** Kokkuvolditav (vaikimisi avatud, olek säilitatakse brauseri mälus) ja tertsiaarse merevaigukarva aktsendiga sektsioon (`#sectionAdminUsers`), mis kuvab Lugejasse registreeritud kontode koguarvu, administraatorite arvu, aktiivse MCP võtmega kontode arvu, allikate koguarvu üle kõigi kasutajate ning otsitava kasutajate tabeli (`#adminUsersTable`: kasutajanimi, roll, e-post, allikate arv, lugemata artiklid, märksõnafiltrid, MCP olek, liitumise ja viimase sünkroonimise aeg ning tavakasutajate kustutamise tegevus kinnitusmodaaliga `#adminDeleteUserModal`; administraatori kontod on kustutamise eest kaitstud). Tavakasutajatele peidetud nii mallis kui kliendis ning kaitstud `@admin_required` dekoraatoriga.
  4. **Allikate Haldus (Sources Table):** Kokkuvolditav (vaikimisi avatud, olek säilitatakse brauseri mälus) sektsioon (`#sectionSources`): reaalajas otsinguriba, allika logo/favicon, nimi ja URL, sildid tonaalsete pill-märkidena, lugemata uudiste loendur, OPML 2.0 eksport (`lugeja_tellimused_YYYYMMDD_HHMMSS.opml`) ja import, allika lisamise nupp ning ridade tegevused (muutmine ja kustutamine modaalis).
  5. **Pealkirjade Märksõnafiltrid (Keyword Blacklist):** Kokkuvolditav (vaikimisi avatud, olek säilitatakse brauseri mälus) sektsioon (`#sectionKeywords`): ignoreeritavate märksõnade kiibid koos eemaldusnupuga, uue märksõna lisamise sisestusväli ning musta nimekirja eksport (`.txt`) ja import (`.txt` või `.json` modaalis).
  6. **"Loe hiljem" Artiklid (Read Later Table):** Noolega avatav ja peidetav (vaikimisi peidetud, olek säilitatakse brauseri mälus) kompaktne kaart artiklite pealkirjade, otselingi, allika nime, salvestamise aja ja eemaldamisnupuga.
  7. **MCP Seadistuskeskus (MCP Hub):** Kokkuvolditav (vaikimisi avatud, olek säilitatakse brauseri mälus) sektsioon (`#sectionMcp`): Server URL, OAuth Client ID, peidetav/kuvatav API võti koos ühe-kliki kopeerimisega, Token URL, valmis Claude Desktop / Cursor JSON konfigureerimislõik ning **Reaalajas MCP Ping Test** nupp, mis kontrollib JSON-RPC `ping` päringuga serveri reageerimisaega millisekundites.
  8. **Värskeimate Uudiste Eelvaade (Live Feed Preview):** Kokkuvolditav (vaikimisi avatud, olek säilitatakse brauseri mälus) diagnostiline tabel (`#sectionRecent`) viimase 10 sünkroonitud uudisega üle kõigi allikate.
* **Mobiilisõbralik Paigutus (`≤ 768px` ja `≤ 380px`):**
  * Kõik andmetabelid (`#adminUsersTable`, `#sourcesTable`, `#readLaterTable`, `#recentArticlesTable`) teisenduvad mobiilivaates automaatselt CSS Grid-põhisteks M3 kaartideks ilma horisontaalse külgkerimiseta (tühjad sildiread `.cell-empty` peidetakse automaatselt).
  * Diagnostika KPI kaardid joonduvad kompaktsesse `2×2` ruudustikku (väga kitsal ekraanil `≤ 380px` ühte tulpa).
  * Sektsioonide tegevusnupud, MCP seadistusväljade read (`.mcp-input-row`), modaalaknad ja kasutajaprofiili tegevused kohanduvad täislaiusele ning sisendväljad kasutavad mobiilil `1rem` (`16px`) tekstisuurust iOS Safari automaatse sissesuumimise vältimiseks.

### 5.2. Hübriidne Andmebaasi Arhitektuur (SQLite & Turso HTTP Pipeline)
* **Automaatne režiimivalik:** Kui `TURSO_DATABASE_URL` puudub, kasutatakse kohalikku faili `lugeja.db` WAL režiimis. Kui URL on olemas, suunatakse päringud automaatselt Turso pilve-SQLite HTTPS Pipeline v2 otspunkti (`/v2/pipeline`).
* **Miks mitte `libsql-python`?** Välditakse C/Rust teegi mitmelõimelisi hangumisi (GitHub Issue #113). Turso HTTP Pipeline kasutab standardset HTTPS-i (`requests`), toetab rangeid ajalõppe (15 s) ja on 100% stabiilne.
* **HTTP Ühenduste Bassein (Connection Pooling):** Failis `lugeja.py` hoiab `threading.local()` igas lõimes avatuna `requests.Session` objekti koos `requests.adapters.HTTPAdapter` basseiniga (*HTTP Keep-Alive*), hoides kokku 50–150 ms iga päringu kohta TCP ja TLS 1.3 kätluste arvelt.
* **`LibsqlRow` & `TursoCursor`:** Tagavad standardse `sqlite3` API-ga identse liidese (`fetchone()`, `fetchall()`, `execute()`, sõnastiku teisendus `dict(row)`).

### 5.3. Dünaamilised Sildid (Tags) vs Kategooriad
* Jäik 1:N kategooriate tabel (`categories`) on eemaldatud.
* Igal allikal on veerg `tags TEXT DEFAULT ''`, mis sisaldab komaga eraldatud silte (nt `uudised, tehnoloogia, it`).
* **Siltide normaliseerimine:** Funktsioon `clean_tags(tags_input)` eemaldab ääretühikud, väiketähestab ja eemaldab duplikaadid sisestusjärjekorda säilitades (kuni 30 tähemärki sildi kohta).
* **SQL filtreerimine:** Päringutes kasutatakse täpset stringikontrolli:
  `instr(',' || replace(s.tags, ' ', '') || ',', ',' || :tag || ',') > 0`
* **OPML 2.0 sünkroonsus:** Ekspordil salvestatakse sildid standardse XML `<outline category="tag1, tag2">` atribuudi sisse ja impordil loetakse see tagasi allika siltideks.

### 5.4. Kahetasandiline Pealkirjade Märksõnafilter ja Musta Nimekirja I/O
* Kasutaja saab määrata ignoreeritavaid märksõnu (kuni 50 märksõna kasutaja kohta, max 80 tähemärki).
* **Tasand 1 (SQL):** Päringusse lisatakse dünaamiliselt `AND (title NOT LIKE ? ESCAPE '\')` tingimused, kus metamärgid `%`, `_` ja `\` on korrektselt varjestatud.
* **Tasand 2 (Python):** Pythonis kontrollitakse pealkirju `casefold()` meetodiga, mis toetab Unicode'i täielikku teisendust (sh eesti täpitähed `ä, ö, ü, õ, š, ž`).
* **Musta nimekirja Eksport (`/api/filters/keywords/export`):** Laadib alla puhta `.txt` tekstifaili (`lugeja_marksonad_YYYYMMDD_HHMMSS.txt`), kus iga märksõna on eraldi real.
* **Musta nimekirja Import (`/api/filters/keywords/import`):** Toetab faili üleslaadimist (`.txt` või `.json`) või teksti kleepimist. Normaliseerib ja deduplitseerib kirjed `casefold()` alusel ning lisab olemasolevatele (arvestades 50 märksõna ülempiiri).

### 5.5. "Loe hiljem" Artiklite Elutsükkel ja Kustutamine
* **Püsivus:** Kui artikkel märgitakse "Loe hiljem" staatusesse (`is_read_later = 1`), säilib see andmebaasis sõltumata uudisvoo perioodilisest puhastusest (`prune_unread_articles`).
* **Lõplik Kustutamine:** Kui artikkel eemaldatakse hiljem lugemisest (kas veebiliidese nupuga või MCP tööriistaga `remove_read_later`), kustutatakse see andmebaasist lõplikult (`DELETE FROM articles`) ja selle URL lisatakse tabelisse `deleted_articles`. See välistab artikli taasilmumise järgmise RSS sünkroonimise käigus.
* Veebiliides ja MCP server järgivad 100% identset reeglit.

### 5.6. Artiklite Säilitamise ja Kärpimise Reeglid (`prune_unread_articles`)
* **Kesksed Konstandid:** Määratud failis `lugeja.py` (`MAX_UNREAD_PER_SOURCE = 1000`, `MAX_READ_PER_SOURCE = 250` ja `DELETED_ARTICLES_RETENTION_DAYS = 30`), mida saab vajadusel keskkonnamuutujatega üle defineerida.
* **Lugemata Artiklid:** Iga allika kohta hoitakse alles kuni 1000 viimast lugemata uudist (`max_unread = 1000`). Vanemad kärbitakse tagantpoolt ja nende URL-id lisatakse tabelisse `deleted_articles`.
* **Loetud Artiklid:** Iga allika kohta säilitatakse kuni 250 viimast loetud uudist (`max_read = 250`), tagades piisava otsinguajaloo veebiliideses ja MCP tööriistas `search_news` ilma loetud uudiste kohese kadumiseta.
* **Kustutatud Artiklite Aegumine (TTL):** Tabeli `deleted_articles` kirjed aeguvad 30 päeva möödumisel (`DELETED_ARTICLES_RETENTION_DAYS = 30`). RSS voogude sünkroonimisel filtreeritakse ja laaditakse mällu vaid viimase 30 päeva kustutatud URL-id ning vanemad kirjed kärbitakse automaatselt taustal (`created_at < datetime('now', '-30 days')`), hoides tabeli alati kompaktsena ja säästes Turso võrgumahtu.
* **Käivituspuhastus:** Funktsioon `init_db()` kontrollib stardil loetud artiklite mahtu (`MAX_READ_PER_SOURCE`) ja puhastab vananenud kirjed tabelist `deleted_articles`.

### 5.7. Deterministlik Ajavööndite Haldus
* Avaldamisajad teisendatakse serveris alati deterministlikult ajavööndisse `Europe/Tallinn` (`zoneinfo.ZoneInfo("Europe/Tallinn")`) kujule `YYYY-MM-DD HH:MM:SS`, sõltumata sellest, kas server asub UTC pilves (Railway / Render) või arendaja lokaalses masinas.
* Kliendirakendus (`app.js`) kuvab ajatempli otse kujul `AAAA-KK-PP TT:MM` ilma brauseripoolse lisanduva ajavööndi nihketa.

### 5.8. Turvalisus ja Töökindlus
* **SSRF Kaitse (`parser.is_safe_url`):** Enne mis tahes välise URL-i pärimist lahendatakse domeeni IP-aadress DNS-tasemel. Blokeeritakse RFC 1918 privaatsed võrgud, tagasisideaadressid (`127.0.0.1`, `localhost`, `::1`), multisaated ja pilve metaandmete otspunktid (`169.254.169.254`, `metadata.google.internal`).
* **Teenusetõkestusrünnete (DoS) vältimine (`parser.safe_http_get`):** Välisallikate vastuse maht on piiratud 8 MB-ga (`MAX_RESPONSE_BYTES`). Üle 8 MB vastused katkestatakse koheselt. Andmed loetakse 32 KB voogedastuse tükkidena range 7–10 s ajalõpuga.
* **XXE Kaitse:** OPML XML failide parsimisel kasutatakse eranditult turvalist `defusedxml.ElementTree` parserit koos täiendava `<!ENTITY` ja `<!DOCTYPE` kontrolliga.
* **XSS ja CSP:** Kõik URL-id puhastatakse lubatud protokollide (`http://`, `https://`) kontrolliga. HTML mallis rakendatakse ranget `Content-Security-Policy` päist.

### 5.9. Allika Tuvastamise Diagnostika ja Tummade Allikate Tõkestamine
* Allika lisamisel (`POST /api/sources`, MCP `add_source`) ja URL-i muutmisel (`PUT /api/sources/<id>`) kontrollib `parser.discover_source(url)` juba allalaetud HTML-i peal kohe ka kraapimise tulemust (`articles_count`).
* Kui `<head>` sildist RSS/Atom voogu ei leita ja HTML-kraapimine tagastab `0` artiklit:
  1. `parser.detect_dynamic_js_shell(html_text, soup)` kontrollib universaalselt kliendipoolse JavaScripti / SPA kesta tunnuseid (`Next.js`, `Nuxt`, `SvelteKit`, `Remix`, tühjad `#root`/`#app` juurkonteinerid jms).
  2. `parser.find_domain_rss_suggestion(soup, url)` otsib lehe `<a>` linkidest ja domeeni standardsetelt teedelt (`/rss`, `/feed`, `/rss.xml`, `/feed.xml`) reaalajas kontrollitud töötavat RSS-voogu (`suggested_rss_url`).
  3. `lugeja.build_source_discovery_warning(meta)` tagastab vaikimisi `422` hoiatuse (`warning_code`: `dynamic_js`, `no_articles` või `fetch_failed`), vältides "tummade" allikate vaikimisi salvestamist. Halduslaua modaalis kuvatakse M3 merevaigukarva hoiatusriba koos ühe-kliki nupuga **„Kasuta leitud uudisvoogu”** ning valikuga **„Lisa sellegipoolest”** (`force: true`).

### 5.10. Universaalne JSON-voogude ja Reddit API Tugi (`parse_json_feed`)
* **Täielik JSON Feedide Tugi:** Süsteem võimaldab allikana lisada mis tahes JSON-kujulisi uudisvooge:
  1. **Reddit Listing API (nt `https://www.reddit.com/r/Eesti/.json`):** Tuvastab objekti `{"kind": "Listing", "data": {"children": [...]}}`. Postituse kanooniliseks URL-iks määratakse Reddit arutelulõim (`urljoin('https://www.reddit.com', permalink)`), toetatud on nii eelvaatepildid (`preview.images[0].source.url`), pisipildid (`thumbnail`) kui ka postituse otselingid. Avaldamisaeg teisendatakse väljast `created_utc` (Unix timestamp) deterministlikult Tallinna ajavööndisse.
  2. **Standardne JSON Feed (jsonfeed.org v1 ja v1.1):** Tuvastab `version` või `items` massiivi, loeb `title`, `url`/`external_url`, `image`/`banner_image` (või `<img src>` elemendi `content_html` seest) ning teisendab `date_published` (ISO 8601) Tallinna ajavööndisse.
  3. **Üldised JSON / REST API Uudistevood:** Toetatud on loendid juurobjektis või võtmetes `items`, `articles`, `posts`, `entries`, `data`, `stories`, `news`, `results`.
* **Tagasiühilduvus ja Andmebaasi Lihtsus:** Kõik JSON-vood salvestatakse andmebaasis `is_rss = 1` lipuga (tähistades struktureeritud voogu vastandina HTML-lehe kraapimisele), mistõttu olemasolevas andmebaasiskeemis pole vaja teha migratsioone.
* **Automaatne Avastamine ja Soovitused:**
  - Funktsioon `_iter_alternate_feed_urls` tuvastab HTML lehtede `<link rel="alternate" type="application/feed+json">` ja `application/json` viited.
  - Kui kasutaja sisestab Reddit alamkogu aadressi ilma `.json` lõputa (nt `https://www.reddit.com/r/Eesti`), pakub `find_domain_rss_suggestion` automaatselt töötavat `.json` otspunkti.

### 5.11. MCP Lugemata Uudiste Lehitsemine ja Allikapõhine Tasakaalustamine
* **Suurendatud Päringumaht (kuni 200 artiklit):** AI agendid saavad tööriistaga `get_unread_news` pärida korraga kuni 200 artiklit (vaikimisi 30), võimaldades mitme päeva uudiste kogunemisel teha ühe korraga tervikliku kokkuvõtte.
* **Lehitsemise Tugi (`offset`):** Toetab täisarvulist nihet `offset` (vaikimisi 0). Järgmise lehe nihe arvutatakse rangelt andmebaasist loetud ridade arvu järgi (`offset + len(rows)`), vältides duplikaatartiklite tekkimist Pythoni taseme märksõnafiltri rakendumisel.
* **Allikapõhine Tasakaalustamine (`limit_per_source`):** Kui kasutajal on palju allikaid ja mõni portaal postitab väga tihedalt, tagab valikuline parameeter `limit_per_source` (1..50) aknafunktsiooniga `ROW_NUMBER() OVER (PARTITION BY a2.source_id ORDER BY a2.published_at DESC, a2.id DESC)`, et igast allikast võetakse kuni määratud arv värskeid lugusid ilma, et üks aktiivne allikas kogu limiidi hõivaks.
* **Deterministlik Lehitsemise Juhendamine:** Päring arvutab alati filtritele vastavate lugemata uudiste koguarvu (`total_unread`). Järgmise lehe vihje kuvatakse agendile ainult siis, kui eelmine päring tagastas täismahus lehe (`len(rows) == limit`) ning andmebaasis on veel lugemata artikleid järel.

---

## 6. Andmemudelid ja Andmebaasi Skeem

### 6.1. Olemite ja Seoste Diagramm (Entity-Relationship)

```mermaid
erDiagram
    users ||--o{ sources : "tellib"
    users ||--o{ keyword_filters : "seadistab"
    users ||--o{ password_resets : "algatab"
    sources ||--o{ articles : "sisaldab"
    sources ||--o{ deleted_articles : "kustutatud"

    users {
        int id PK
        string username UK
        string password_hash
        string email
        int is_admin
        string api_token UK
        datetime created_at
    }
    sources {
        int id PK
        int user_id FK
        string name
        string url
        int is_rss
        string logo_url
        string tags
        datetime last_polled_at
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
    deleted_articles {
        int source_id PK, FK
        string url PK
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
* `api_token` (TEXT UNIQUE)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)

#### Tabel `sources`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `name` (TEXT NOT NULL)
* `url` (TEXT NOT NULL)
* `is_rss` (BOOLEAN DEFAULT 1)
* `logo_url` (TEXT)
* `tags` (TEXT DEFAULT '')
* `last_polled_at` (DATETIME)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(user_id, url)`

#### Tabel `articles`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `source_id` (INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE)
* `title` (TEXT NOT NULL)
* `url` (TEXT NOT NULL)
* `image_url` (TEXT)
* `published_at` (DATETIME)
* `is_read` (BOOLEAN DEFAULT 0)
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

#### Tabel `deleted_articles`
* `source_id` (INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE)
* `url` (TEXT NOT NULL)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Primaarvõti:* `PRIMARY KEY(source_id, url)`

### 6.3. Andmebaasi Indeksid
* `idx_sources_user` – `sources(user_id)`
* `idx_sources_tags` – `sources(tags)`
* `idx_articles_source_read` – `articles(source_id, is_read)`
* `idx_articles_source_read_pub` – `articles(source_id, is_read, published_at DESC, id DESC)`
* `idx_articles_published` – `articles(published_at DESC)`
* `idx_articles_read_later` – `articles(is_read_later)`
* `idx_users_email_nocase` – `users(email COLLATE NOCASE) WHERE email IS NOT NULL`
* `idx_users_username_nocase` – `users(username COLLATE NOCASE)`
* `idx_users_api_token` – `users(api_token) WHERE api_token IS NOT NULL`
* `idx_password_resets_token` – `password_resets(token_hash)`
* `idx_password_resets_user` – `password_resets(user_id)`
* `idx_keyword_filters_user` – `keyword_filters(user_id)`
* `idx_deleted_articles_created` – `deleted_articles(created_at)`
* `idx_deleted_articles_source_created` – `deleted_articles(source_id, created_at)`

---

## 7. REST API Spetsifikatsioon

### 7.1. Autentimine ja Kasutajahaldus
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/auth/me` | Kontrollib praeguse kasutaja seansi olekut, kasutajanime ja admini staatust. |
| `POST` | `/api/auth/register` | Registreerib uue kasutaja (esimene registreeruja saab automaatselt adminiks). |
| `POST` | `/api/auth/login` | Logib kasutaja sisse ja seab püsiva HttpOnly seansiküpsise (`lugeja_session`). |
| `POST` | `/api/auth/logout` | Lõpetab kasutaja seansi. |
| `POST` | `/api/auth/delete-account` | Kustutab kasutajakonto ja kõik sellega seotud andmed (admini konto on kaitstud 403 veaga ning admini liideses on nupp peidetud). |
| `POST` | `/api/auth/forgot-password` | Algatab parooli taastamise (genereerib ühekordse tokeni ja saadab e-kirja lingiga). |
| `POST` | `/api/auth/reset-password` | Kinnitab parooli taastamise kehtiva tokeni alusel ja määrab uue salasõna. |
| `PUT` | `/api/user/email` | Uuendab või määrab sisselogitud kasutaja e-posti aadressi profiiliaknas. |

### 7.2. Diagnostika ja Ülevaade
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/diagnostics` | Tagastab süsteemi ülevaate: `total_sources`, `total_unread`, `total_read_later`, `last_polled_at`, `is_refreshing`, `database` (`"Turso"` või `"SQLite"`), `keyword_filters_count` ning `recent_articles` (viimased 10 uudist). |
| `GET` | `/api/admin/users` | Ainult administraatorile (`@admin_required`, tavakasutajale `403`). Tagastab kõigi registreeritud kontode koondnumbrid (`total_users`, `admin_count`, `regular_users_count`, `mcp_active_count`, `total_sources_all`, `total_unread_all`) ning kasutajate loendi (`users`: `id`, `username`, `email`, `is_admin`, `is_current_user`, `has_mcp_token`, `created_at` Tallinna ajas, `sources_count`, `unread_count` toored lugemata artiklid enne märksõnafiltreid, `read_later_count`, `keyword_filters_count`, `last_polled_at`) ilma parooliräside ja API võtmeteta, kasutades indeksipõhiseid alampäringuid. |
| `DELETE` | `/api/admin/users/<id>` | Ainult administraatorile (`@admin_required`). Kustutab valitud tavakasutaja konto ja kõik sellega seotud andmed (`deleted_articles`, `articles`, `sources`, `password_resets`, `keyword_filters`, `users`) ühes aatomilises tehingus. Enda ja kõigi administraatorite kontode kustutamine on blokeeritud (`403`). |

### 7.3. Allikad ja Tellimused
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/sources` | Tagastab kasutaja allikad koos lugemata uudiste arvu, siltide (`tags`) ja massiiviga `tags_list`. |
| `POST` | `/api/sources` | Lisab uue andmeallika (URL, nimi, valikuline `tags`, `force`). Kui lehelt ei leita artikleid ega RSS-voogu (nt dünaamiline JS/SPA kest), tagastab `422` hoiatuse koos võimaliku domeeni RSS-soovitusega (`suggested_rss_url`). Eduka lisamise järel tõmbab 20 viimast lugu. |
| `PUT` | `/api/sources/<id>` | Uuendab andmeallika nime, URL-i ja silte (`tags`). URL-i muutmisel kontrollib uue aadressi loetavust (v.a `force=true`). |
| `DELETE` | `/api/sources/<id>` | Eemaldab andmeallika ja sellega seotud artiklid. |
| `GET` | `/api/export/opml` | Genereerib ja laadib alla kasutaja tellimused OPML 2.0 XML failina (`lugeja_tellimused_YYYYMMDD_HHMMSS.opml`; sildid kirjutatakse `category` atribuuti). |
| `POST` | `/api/import/opml` | Impordib tellimused ja sildid OPML failist ning käivitab taustauuenduse (iga uue allika kohta laaditakse 20 viimast uudist). |

### 7.4. Pealkirjade Märksõnafiltrid (Keyword Filters) ja Import/Eksport
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/filters/keywords` | Tagastab sisselogitud kasutaja aktiivsed märksõnafiltrid. |
| `POST` | `/api/filters/keywords` | Lisab uue ignoreeritava märksõna (`{ "keyword": "..." }`, max 80 märki, limiit 50). |
| `DELETE` | `/api/filters/keywords/<id>` | Kustutab märksõnafiltri identifikaatori järgi. |
| `GET` | `/api/filters/keywords/export` | Laadib alla kasutaja märksõnade musta nimekirja `text/plain` failina (`lugeja_marksonad_YYYYMMDD_HHMMSS.txt`). |
| `POST` | `/api/filters/keywords/import` | Impordib märksõnad failist (`.txt`, `.json`) või tekstiväljalt, normaliseerib ja deduplitseerib `casefold()` alusel (max 50). |

### 7.5. Artiklid ja "Loe hiljem"
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/articles` | Tagastab artiklid filtreerituna (`source_id`, `tag`, `include_read=0\|1`, `read_later=0\|1`). |
| `GET` | `/api/articles/read-later` | Tagastab puhta nimekirja kasutaja "Loe hiljem" artiklitest koos allika nime ja URL-iga. |
| `DELETE` | `/api/articles/<id>/read-later` | Eemaldab artikli "Loe hiljem" nimekirjast, kustutab selle tabelist `articles` ja salvestab URL-i tabelisse `deleted_articles`. |
| `POST` | `/api/articles/<id>/open` | Märgib artikli loetuks otselingil klikkimisel. |
| `POST` | `/api/articles/<id>/read` | Märgib üksiku artikli loetuks või lugemata olekusse (`{ is_read: true\|false }`). |
| `POST` | `/api/articles/<id>/read-later` | Lülitab artikli "Loe hiljem" staatust (`{ is_read_later: true\|false }`). Eemaldamisel kustutab lõplikult. |
| `POST` | `/api/articles/read-batch` | Märgib artiklite massiivi loetuks (max 500 ID-d). |
| `POST` | `/api/articles/read-all` | Märgib kindla allika või sildi artiklid loetuks (`?source_id=<id>` või `?tag=<tag>`). |
| `POST` | `/api/refresh` | Käivitab väliste allikate kraapimise taustalõimes (päisenupust). |
| `GET` | `/api/refresh/status` | Tagastab hetkel käimasoleva taustauuenduse staatuse (`{ is_refreshing: true\|false }`). |

---

## 8. Model Context Protocol (MCP) ja OAuth 2.1 Spetsifikatsioon

Lugeja sisaldab pilvepõhist Streamable HTTP MCP serverit (`/mcp`), mis vastab ametlikule spetsifikatsioonile `2025-03-26` (ühildub ka `2024-11-05` klientidega) ja suhtleb standardse JSON-RPC 2.0 protokolliga. Lisaks toetatakse nii staatilisi Bearer tokeneid (Claude Desktop, Cursor, Antigravity) kui ka täielikku OAuth 2.1 autoriseerimisserverit PKCE-ga (Google Gemini Connected Apps / Enterprise).

### 8.1. HTTP ja OAuth Otspunktid
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET, OPTIONS` | `/mcp` | MCP teenuse staatus, transpordikiht, toetatud versioonid ja metaandmed. |
| `POST` | `/mcp` | MCP Streamable HTTP JSON-RPC 2.0 otspunkt (`initialize`, `tools/list`, `tools/call`, `resources/list`, `prompts/list`, `ping`). Nõuab Bearer tokenit. Puudumisel tagastab 401 koos `WWW-Authenticate: Bearer realm="Lugeja MCP", resource_metadata="..."`. |
| `GET, OPTIONS` | `/.well-known/oauth-authorization-server` | RFC 8414 OAuth 2.0 / 2.1 serveri metaandmete avastamine (Google Gemini poolt avastatav). |
| `GET, OPTIONS` | `/.well-known/openid-configuration` | OpenID Connect / OAuth metaandmete ühilduvusotspunkt. |
| `GET, OPTIONS` | `/.well-known/oauth-protected-resource` | RFC 9207 OAuth Protected Resource Metadata (toetab ka `/.well-known/oauth-protected-resource/mcp` alamteed). |
| `POST, OPTIONS` | `/oauth/register` | RFC 7591 Dynamic Client Registration klientidele (nt Google Gemini registreerib kliendi). |
| `GET, POST` | `/oauth/authorize` | OAuth 2.1 nõusolekuleht (Consent Page) M3 tumedas stiilis (PKCE koodivahetuseks). |
| `POST, OPTIONS` | `/oauth/token` | RFC 6749 & RFC 7636 tokenivahetus (`grant_type=client_credentials` ja `grant_type=authorization_code`). |
| `POST, OPTIONS` | `/oauth/revoke` | RFC 7009 tokeni tühistamise otspunkt. |
| `GET` | `/api/user/mcp-token` | Tagastab sisselogitud kasutaja kehtiva MCP ligipääsutokeni ja otspunkti aadressi. |
| `POST` | `/api/user/mcp-token` | Genereerib ja salvestab kasutajale uue unikaalse MCP ligipääsutokeni (`lugeja_mcp_...`). |

### 8.2. MCP Tööriistad (19 Tööriista) ja Annotatsioonid

Kõik tööriistad sisaldavad ametlikke MCP käitumisvihjeid (`annotations`: `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), mis võimaldavad AI klientidel (nt Gemini, Claude, Cursor) lugemistoiminguid turvaliselt käivitada ilma liigsete dialoogideta:

#### Uudiste Lugemine, Otsing ja Analüüs
1. **`get_unread_news`**: Tagastab kasutaja viimased lugemata artiklid koos lehitsemise, allikapõhise tasakaalustamise, ajalise filtreerimise ja teemade klastrite toega.
   - Parameetrid: `limit` (vaikimisi 30, max 200), `offset` (vaikimisi 0), `limit_per_source` (valikuline piirang allika kohta, max 50), `hours_ago` (valikuline ajaline piirang tundides, nt 12 või 24), `tag` (valikuline filtri silt), `source_id` (valikuline allika ID), `format` (`"markdown"` või `"json"`), `cluster_topics` (boolean, vaikimisi `false`).
   - Vihjed: `readOnlyHint: true`.
2. **`search_news`**: Otsib artikleid pealkirja või allika nime järgi.
   - Parameetrid: `query` (otsingusõna), `limit` (vaikimisi 10, max 30), `unread_only` (ainult lugemata, vaikimisi `false`), `format` (`"markdown"` või `"json"`).
   - Vihjed: `readOnlyHint: true`.
3. **`read_article_fulltext`**: Tõmbab turvaliselt veebist artikli puhta täisteksti (koos 15-minutilise vahemäluga), eemaldades reklaamid ja küpsisebännerid.
   - Parameetrid: `url` (artikli URL) või `article_id` (artikli ID), `max_chars` (vaikimisi 8000, 0 = piiramatu), `lead_only` (valikuline juhtlõikude režiim).
   - Vihjed: `readOnlyHint: true`.
4. **`get_read_later`**: Tagastab kasutaja "Loe hiljem" nimekirja kuuluvad artiklid.
   - Parameetrid: `limit` (vaikimisi 20, max 50).
   - Vihjed: `readOnlyHint: true`.

#### Oleku ja Salvestamise Haldus
5. **`mark_as_read`**: Märgib artiklite massiivi loetuks.
   - Parameetrid: `article_ids` (täisarvude massiiv `[id1, id2, ...]`).
   - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
6. **`mark_all_as_read`**: Märgib korraga loetuks kõik või valitud kriteeriumitele (sildi, allika või vanuse järgi) vastavad lugemata artiklid.
   - Parameetrid: `tag` (valikuline sildi kitsendus), `source_id` (valikuline allika ID), `older_than_hours` (valikuline vanusepiirang tundides).
   - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
7. **`save_read_later`**: Lisab artikli kasutaja "Loe hiljem" nimekirja.
   - Parameetrid: `article_id` (täisarv).
   - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
8. **`remove_read_later`**: Eemaldab artikli "Loe hiljem" nimekirjast ja kustutab selle andmebaasist (salvestades URL-i tabelisse `deleted_articles`).
   - Parameetrid: `article_id` (üksik ID) või `article_ids` (massiiv).
   - Vihjed: `readOnlyHint: false`, `destructiveHint: true`, `idempotentHint: true`.
9. **`refresh_feeds`**: Käivitab taustal kõigi kasutaja allikate uudistevoo sünkroonimise.
   - Parameetrid: puuduvad.
   - Vihjed: `readOnlyHint: false`.

#### Allikate Autonoomne Isehaldus ja Diagnostika
10. **`list_sources`**: Tagastab tellitud uudisallikad koos siltide ja lugemata uudiste arvuga.
    - Parameetrid: `tag` (valikuline filtri silt).
    - Vihjed: `readOnlyHint: true`.
11. **`add_source`**: Tellib kasutajale uue uudisallika (RSS/Atom voog, JSON-voog nagu Reddit `.json` või JSON Feed v1/v1.1, või HTML lehekülg). Kui leht osutub tühjaks või kliendipoolse JavaScriptiga SPA kestaks, tagastab selgitava veateate ja võimaliku domeeni RSS-voo soovituse.
    - Parameetrid: `url` (allika veebiaadress), `name` (valikuline nimi), `tags` (valikuline komaga eraldatud siltide string, nt "uudised, tehnoloogia"), `force` (valikuline boolean sundlisamiseks).
    - Vihjed: `readOnlyHint: false`.
12. **`update_source`**: Uuendab olemasoleva uudisallika nime, silte või veebiaadressi ilma allikat ja artiklite ajalugu kustutamata.
    - Parameetrid: `source_id` (allika ID), `name` (valikuline uus nimi), `tags` (valikulised uued sildid), `url` (valikuline uus voo aadress).
    - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
13. **`remove_source`**: Kustutab uudisallika ja kõik sellega seotud artiklid.
    - Parameetrid: `source_id` (allika ID).
    - Vihjed: `readOnlyHint: false`, `destructiveHint: true`.
14. **`preview_source`**: Testib ja eelvaatab uudisvoogu või veebilehte enne selle tellimist ilma andmebaasi salvestamata. Tagastab voo nime, tüübi (RSS/JSON/HTML), leitud artiklite arvu ja kuni 3 näidispealkirja.
    - Parameetrid: `url` (testitav URL).
    - Vihjed: `readOnlyHint: true`, `openWorldHint: true`.
15. **`get_system_status`**: Tagastab süsteemi ja allikate tervisekontrolli ülevaate: allikate koguarv, lugemata uudised, 'Loe hiljem' maht, viimase sünkroonimise aeg ja mittetöötavad/tühjad uudisallikad.
    - Parameetrid: puuduvad.
    - Vihjed: `readOnlyHint: true`.

#### Märksõnafiltrite Autonoomne Isehaldus
16. **`list_keyword_filters`**: Tagastab sisselogitud kasutaja aktiivsed pealkirjade märksõnafiltrid.
    - Parameetrid: puuduvad.
    - Vihjed: `readOnlyHint: true`.
17. **`add_keyword_filter`**: Lisab uue ignoreeritava märksõna pealkirjade musta nimekirja.
    - Parameetrid: `keyword` (sõna või fraas, max 80 märki).
    - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
18. **`add_keyword_filters`**: Lisab mitu ignoreeritavat märksõna korraga.
    - Parameetrid: `keywords` (stringide massiiv, nt `["reklaam", "kollane", "kõmuleht"]`).
    - Vihjed: `readOnlyHint: false`, `idempotentHint: true`.
19. **`remove_keyword_filter`**: Eemaldab märksõnafiltri ID või märksõna teksti järgi.
    - Parameetrid: `filter_id` (valikuline filtri ID) või `keyword` (valikuline märksõna tekst).
    - Vihjed: `readOnlyHint: false`, `destructiveHint: true`.

### 8.3. MCP Ressursid, Ressursimallid ja Valmispromptid
* **Staatilised Ressursid (`resources`):**
  * `lugeja://feed/unread` – viimased lugemata uudised reaalajas tekstina.
  * `lugeja://feed/read-later` – hiljem lugemiseks salvestatud artiklid.
  * `lugeja://sources` – tellitud allikad koos siltide ja lugemata loenduritega.
  * `lugeja://filters` – aktiivsete pealkirjade ignoreerimise märksõnafiltrite loetelu.
  * `lugeja://status` – süsteemi ja allikate tervisekontrolli ülevaade.
* **Dünaamilised Ressursimallid (`resourceTemplates`):**
  * `lugeja://tags/{tag}/unread` – kindla sildiga lugemata artiklid.
  * `lugeja://sources/{source_id}/articles` – konkreetse uudisallika viimased artiklid.
  * `lugeja://articles/{article_id}/content` – konkreetse artikli puhas täistekst.
* **Valmispromptid (`prompts`):**
  * `daily_briefing` – päevakokkuvõte koos allikate süvaanalüüsiga (aktsepteerib argumente `tag` ja `hours_ago`).
  * `topic_digest` – teemapõhine uudiste analüüs ja allikate võrdlus (argument `topic`).
  * `clean_feed_inbox` – uudistevoo müra ja klikisööda analüüs ning uute märksõnafiltrite soovitused.
  * `curate_tags` – tellitud allikate auditeerimine ja loogilise sildistussüsteemi soovitused.
  * `fact_check_digest` – uudissündmuse kajastuste võrdlemine mitme väljaande vahel (argument `event_topic`).

### 8.4. Kliendi Konfiguratsiooni Näidis (Claude Desktop / Cursor / Antigravity)
```json
{
  "mcpServers": {
    "lugeja": {
      "url": "https://lugeja.up.railway.app/mcp",
      "headers": {
        "Authorization": "Bearer lugeja_sinu_genereeritud_voti"
      }
    }
  }
}
```

---

## 9. Samm-sammuline Taasloomise Juhend (Recreation Runbook)

Kui seda projekti on vaja uuesti nullist luua tühjas repositooriumis, peab AI agent järgima järgmist sammude järjestust:

1. **Keskkond ja Sõltuvused:**
   - Loo fail `requirements.txt`: `flask>=3.0.0`, `requests>=2.31.0`, `feedparser>=6.0.10`, `beautifulsoup4>=4.12.0`, `gunicorn>=21.0.0`, `defusedxml>=0.7.1`, `python-dotenv>=1.0.0`.
   - Loo virtuaalkeskkond `.venv` ja paigalda paketid.
2. **Voogude Parsimise ja Kraapimise Mootor (`parser.py`):**
   - Loo `is_safe_url(url)` DNS kontrolliga (blokeeri RFC 1918, loopback, multisaated).
   - Loo `safe_http_get(url)` voogedastusega (max 8 MB limiit, ajalõpp 7–10 s).
   - Implementeeri `extract_article_content(url)` puhta täisteksti kraapimiseks.
   - Implementeeri RSS/Atom ja JSON voogude parsimine (`parse_json_feed`, Reddit `.json`, JSON Feed v1/v1.1), BeautifulSoup4 kraapimine, dünaamilise SPA/JS kesta tuvastus (`detect_dynamic_js_shell`) ja domeeni RSS-soovituste otsing (`find_domain_rss_suggestion`) ajavööndiga `Europe/Tallinn`.
3. **Andmebaasikiht ja Server (`lugeja.py`):**
   - Implementeeri `TursoHttpClient`, `TursoCursor` ja `LibsqlRow` koos `requests.Session` ühenduste basseiniga.
   - Loo `init_db()` funktsioon tabelite (`users`, `sources` veeruga `tags`, `articles`, `keyword_filters`, `password_resets`, `deleted_articles`) ja indeksite initsialiseerimiseks.
   - Implementeeri sessioonipõhine autentimine, paroolide räsimine PBKDF2 abil ja parooli taastamine tokeniga.
   - Implementeeri taustalõim `background_scheduler()` allikate perioodiliseks pärimiseks `ThreadPoolExecutor` abil, puhastades loetud artikleid iga allika kohta maksimaalselt 250 viimase loetud looni ja lugemata artikleid kuni 1000 looni (`prune_unread_articles`) ning ignoreerides tabelis `deleted_articles` olevaid kirjeid.
   - Registreeri REST API otspunktid (sh `/api/diagnostics`, `/api/admin/users`, `/api/filters/keywords/export`, `/api/filters/keywords/import`, `/api/articles/read-later`).
   - Registreeri MCP serveri blueprint (`app.register_blueprint(mcp_bp)`).
4. **Model Context Protocol (MCP) Server (`mcp_server.py`):**
   - Loo Streamable HTTP JSON-RPC 2.0 otspunkt (`/mcp`, toetatud protokollid `2025-03-26` ja `2024-11-05`).
   - Implementeeri Bearer tokeni ja OAuth 2.1 autentimine.
   - Implementeeri 19 MCP tööriista (lugemine, otsing, salvestamine, mass-loetuks märkimine, allikate isehaldus ja redigeerimine, diagnostika, eelvaade ja märksõnafiltrite isehaldus).
   - Implementeeri staatilised ressursid (`lugeja://...`), dünaamilised ressursimallid (`resourceTemplates`) ja 5 valmisprompti (`daily_briefing`, `topic_digest`, `clean_feed_inbox`, `curate_tags`, `fact_check_digest`).
5. **Kasutajaliides (Control Plane Frontend):**
   - Loo `templates/index.html` Jinja2 mall Material Design 3 halduslaua struktuuriga (diagnostika, administraatori registreeritud kontode ülevaade, allikate tabel, märksõnade must nimekiri, loe hiljem tabel, MCP hub koos reaalajas ping testiga ja modaalaknad).
   - Loo `static/css/style.css` M3 disainisüsteemi tokenite, tonaalsete pindade, tabelite, märkide, koodiplokkide, modaalide ning täielikult responsiivse mobiilivaatega (`≤ 768px` CSS Grid mobiilikaardid tabelite asemel).
   - Loo `static/js/app.js` halduslaua loogikaga: andmete pärimine, allikate ja filtrite CRUD (sh SPA/JS hoiatused ja leitud RSS-voo kiirvalik), OPML eksport/import, märksõnade eksport/import, reaalajas JSON-RPC ping test ja reaalajas sünkroonimine.
6. **PWA ja Offline Tugi:**
   - Loo `static/manifest.json`, `static/icons/` ja `static/sw.js`.
7. **Verifitseerimine:**
   - Käivita `.venv/bin/python -m py_compile lugeja.py parser.py mcp_server.py`.
   - Käivita testserver ja veendu, et kõik REST API ja MCP JSON-RPC meetodid (sh `ping`, `tools/list`, `tools/call`) toimivad veatult.

---

## 10. Paigaldamine ja Pilvekeskkond (Render.com, Railway.com ja Turso)

### 10.1. Turso Pilve-SQLite Seadistamine (turso.tech)
```bash
turso db create lugeja
turso db show lugeja --url
# URL on kujul: libsql://lugeja-[sinu-tiim].turso.io
turso db tokens create lugeja
```

### 10.2. Railway.com Paigaldamine
Railway tuvastab repositooriumi juures oleva `railway.toml` faili:
- **`builder`**: `NIXPACKS` (paigaldab Pythoni sõltuvused failist `requirements.txt`).
- **`startCommand`**: `gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile - lugeja:app`
- `--workers 1`: Välistab mitme taustalõime dubleeriva käivitamise ja andmebaasi lukustuskonfliktid.
- `--threads 4`: Tagab samaaegsete päringute kiire teenindamise.
- `--timeout 120`: Hoiab ära aeglaste uudisvoogude või mahuka OPML impordi ajal ajalõpud.
- **`healthcheckPath`**: `/`

### 10.3. Pilvekeskkonna Muutujad (Environment Variables)

| Muutuja | Kohustuslik | Kirjeldus / Näidisväärtus |
| :--- | :--- | :--- |
| `TURSO_DATABASE_URL` | Jah (pilves) | Turso andmebaasi URL (`libsql://lugeja-[tiim].turso.io`). |
| `TURSO_AUTH_TOKEN` | Jah (pilves) | Turso autentimistoken. |
| `SECRET_KEY` | Jah (pilves) | Pikk juhuslik turvavõti seansiküpsiste krüpteerimiseks. |
| `DATABASE_PATH` | Ei | Kohaliku SQLite faili asukoht, nt Railway Persistent Volume puhul (`/data/lugeja.db`). |
| `APP_URL` | Ei | Rakenduse avalik baas-URL parooli taastamise linkide jaoks (nt `https://lugeja.up.railway.app`). |
| `ALLOWED_HOSTS` | Ei | Komaga eraldatud lubatud Host-päiste loend Host Header Injection tõkestamiseks. |
| `MCP_API_KEY` | Ei | Globaalne administraatori API võti MCP serveri otspunktile (`/mcp`). |
| `MCP_CLIENT_SECRET` | Ei | Valikuline OAuth 2.1 `client_credentials` kliendisaladus MCP serverile. |
| `SESSION_COOKIE_SECURE` | Ei | Küpsise `Secure` lipp (`1`/`true` HTTPS keskkonnas). |
| `TRUST_PROXY` / `TRUST_CLOUDFLARE` | Ei | Pöördproksi (`X-Forwarded-For` / `CF-Connecting-IP`) usaldamine kliendi IP tuvastamisel. |
| `SMTP_HOST` | Ei | SMTP serveri aadress paroolitaaste meilide saatmiseks (nt `smtp.gmail.com`). |
| `SMTP_PORT` | Ei | SMTP port (tavaliselt `587` või `465`). |
| `SMTP_USER` | Ei | SMTP kasutajanimi / e-post. |
| `SMTP_PASSWORD` | Ei | SMTP parool / Google App Password. |
| `SMTP_FROM` | Ei | Saatja aadress e-kirjades. |
| `SMTP_TLS` / `SMTP_SSL` | Ei | STARTTLS (`true`) või otse-SSL (`true`) krüpteering. |

---

## 11. Agendi Piirangud ja Kokkulepped (Agent Boundaries)

* **Dokumentatsiooni Sünkroonsus:** Iga kord, kui lisatakse või muudetakse andmemudeleid, REST API otspunkte, keskkonnamuutujaid või arhitektuurilisi mustreid, **tuleb koheselt uuendada nii `README.md` kui ka `AGENTS.md`**.
* **`README.md` Eesmärk:** `README.md` on suunatud inimestele ja AI klientide kasutajatele (ülevaade, MCP seadistusnäited Cursorile/Claude'ile/Antigravityle, praktilised kasutuspromptid) ega tohi sisaldada koodisisest lekkeinfot (muutujate nimesid, DOM ID-sid, tehnilisi siseklasse). Tehniline arhitektuur ja koodi sise-eeskirjad kuuluvad eranditult faili `AGENTS.md`.
* **Sõltuvuste Poliitika:** Ära lisa uusi kolmandate osapoolte teeke ilma otsese põhjenduseta. Eelista alati standardteeke (`sqlite3`, `zoneinfo`, `secrets`, `threading`).
* **Koodistiil ja Ligipääsetavus:** Säilita puhas Vanilla JavaScript ja Vanilla CSS ilma väliste raamistiketa. CSS klassid peavad järgima M3 disainikeelt.
* **Turvalisus:** Ära kunagi salvesta ega avalikusta paroole, API võtmeid ega tootmissaladusi dokumentatsioonis või repositooriumi failides.
