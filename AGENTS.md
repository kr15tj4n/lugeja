# AGENTS.md — Lugeja: Koodibaasi Arhitektuur ja Agendi Blueprint

> **Notice for AI Agents**: This document is the single source of truth for the technical architecture, operational commands, conventions, data models, REST APIs, and recreation blueprint for this project. When working on or rebuilding this codebase, strictly follow the patterns and constraints described herein.

---

## 1. Projekti Visioon ja Arhitektuurilised Põhimõtted

* **Projekti eesmärk:** Kiire, minimalistlik, kergekaaluline ja kaasaegne tume veebirakendus ning Progressive Web App (PWA) RSS/Atom voogude ja veebiuudiste lehtede lugemiseks mitmele kasutajale.
* **Põhilised arhitektuuripõhimõtted:**
  * **Modulaarne monoliit:** Backend koosneb selgetest moodulitest: server ja REST API (`lugeja.py`) ning voogude parsimise ja veebikraapimise mootor (`parser.py`).
  * **Hübriidne andmebaasikiht:** Lokaalses arenduses kasutatakse kohalikku SQLite andmebaasi (`PRAGMA journal_mode = WAL`), tootmiskeskkonnas (Railway.com / Render.com) Turso pilve-SQLite andmebaasi ametliku HTTPS Pipeline v2 API ja ühenduste basseini kaudu (*Connection Pooling*).
  * **Dark-Mode First Material Design 3 (Material You):** Smaragdroheline seemnevärv (`#358D4D`), ametlik M3 tonaalne pinnahierarhia, täisümarad komponendid ja 60fps jõudlus ilma seadmeid koormavate hägususfiltriteta.
  * **Kahetasandiline Unicode-kindel märksõnafilter:** Uudiste peitmine toimub nii andmebaasis SQL tasemel kui ka Pythoni mälus `casefold()` meetodiga, tagades eesti täpitähtede (`ä, ö, ü, õ, š, ž`) korrektse tõstutundetu filtreerimise.
  * **Deterministlik ajavöönd:** Kõik avaldamisajad konverteeritakse serveris deterministlikult ajavööndisse `Europe/Tallinn` (ZoneInfo), välistades pilveserveri (UTC) ja lokaalse aja nihkeid.
  * **Range turvalisus ja mälukaitse:** Sisseehitatud SSRF kaitse DNS tasemel, 8 MB vastuste piirang voogedastusega, XXE kaitse `defusedxml` abil ning paroolide räsimine PBKDF2/scrypt abil.
  * **Pilvepõhine Model Context Protocol (MCP) ja OAuth 2.1 server:** Sisseehitatud kaasaegne Streamable HTTP server (`/mcp`, spetsifikatsioon `2025-03-26`), mis võimaldab AI agentidel (nt Google Gemini, Claude, Cursor, Antigravity) JSON-RPC 2.0, standardse OAuth 2.1 (PKCE) ja Bearer tokeni abil lugeda uudisvoogu, otsida artikleid, ekstraktida puhast täisteksti, märkida lugusid loetuks ning hallata 'Loe hiljem' nimekirja (salvestada ja kustutada).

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
| **Veebikraapimine** | BeautifulSoup4 | `>= 4.12.0` | HTML lehtede kraapimine ja avastamine, kui RSS puudub |
| **XML Turvalisus** | DefusedXML | `>= 0.7.1` | XXE- ja entiteedirünnete eest kaitstud OPML import |
| **Võrgupäringud** | Requests | `>= 2.31.0` | Allikate tõmbamine (SSRF kontrolli ja 8 MB mälupiiranguga) |
| **Keskkonnamuutujad**| Python-Dotenv | `>= 1.0.0` | Konfiguratsiooni laadimine `.env` failist |
| **Frontend UI** | Vanilla CSS | CSS3 / M3 Tokens | Material Design 3 disainisüsteem, responsiivne paigutus |
| **Frontend Loogika** | Vanilla JavaScript | ES2022+ | Ilma väliste teekideta, Fetch API, sünkroonimine, kerimine |
| **PWA & Offline** | Service Worker | Cache API | Võrguühenduseta tugi, App Shell vahemälu strateegiad |
| **MCP Protokoll** | Streamable HTTP | `2025-03-26` (JSON-RPC 2.0) | Tehisintellekti agentide liides uudiste pärimiseks, otsinguks ja analüüsiks |

---

## 3. Projekti Struktuur ja Moodulite Vastutus

```text
Lugeja/
├── lugeja.py           # Flask backend server, autentimine, andmebaasikiht, taustalõim ja REST API otspunktid
├── parser.py           # RSS/Atom voogude parsimine, HTML veebikraapimine (BS4), SSRF kaitse ja ajavööndi teisendus
├── mcp_server.py       # MCP Streamable HTTP JSON-RPC 2.0 server (tööriistad, ressursid, promptid)
├── lugeja.db           # Kohalik SQLite andmebaas (vaikimisi, kui Turso pole seadistatud)
├── railway.toml        # Railway pilveplatvormi konfiguratsioon (Nixpacks, Gunicorn käivitus ja tervisekontroll)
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
- **Voogude ja Kraapimise Mootor:** `parser.py` (`fetch_articles(source_url, ...)`, `discover_source(url)` ja `extract_article_content(url)`)
- **MCP Server:** `mcp_server.py` (`/mcp` otspunkt, `TOOLS`, `RESOURCES`, `PROMPTS`, JSON-RPC käitleja)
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

### 5.1. Google Material Design 3 (Material You) Disainisüsteem
* **Värvipalett:** Seemnevärv smaragdroheline (`#358D4D`).
  * Taust: `--md-sys-color-background: #0F1511`
  * Tonaalsed konteinerid:
    * Madal: `--md-sys-color-surface-container-low: #171D19`
    * Standard: `--md-sys-color-surface-container: #1B211D`
    * Kõrgem: `--md-sys-color-surface-container-high: #252B27`
    * Kõrgeim: `--md-sys-color-surface-container-highest: #303632`
  * Primaarne aktsent: `--md-sys-color-primary: #8BD69E`, konteiner `--md-sys-color-primary-container: #155229`
  * Tertsiaarne aktsent (Admin): `--md-sys-color-tertiary: #FFB951`, konteiner `--md-sys-color-tertiary-container: #633F00`
* **Geomeetria:** Täisümarad (*pill*, `9999px`) nupud ja indikaatorid, hõljuv täisümar pill-kujuline (`pill shape`, `9999px`) mobiilijaluse menüüriba (`.top-bar`), `16px` uudistekaardid, `28px` modaalaknad ja külgriba sahtel.
* **PWA paigaldamise nupp ja mobiilijalus:** PWA paigaldusnupp on vaikimisi rangelt peidetud (`#btnInstallPwa:not(.can-install)`, `#topBarItemInstallPwa:not(.can-install) { display: none !important; }`) ja kuvatakse ainult siis, kui rakendus on installimata ning brauser väljastab paigaldusviiba (`beforeinstallprompt`). Paigaldatud rakenduse või eraldiseisva akna (`display-mode: standalone`) puhul nuppu ei kuvata. Mobiilijaluse menüü on hõljuv pill-kujuline kapsel (`pill shape`, `9999px`, kõrgus `72px`, laius kuni `490px`), mis asetseb ekraani alaservast mugaval kõrgusel ning on taustalehest selgelt eristumiseks viidud tumedamale obsidiaani toonile (`#0B100D`) koos smaragdse piirjoone ja sügava varjuga. Menüüribal kuvatakse järjestuses „Allikad“, „Loe kohe“, „Loe hiljem“, „Uuenda“, „Konto“ (ning vajadusel „Paigalda“). Nuppudelt on eemaldatud elliptiline taustavärv (sh kasutajakonto nupult mobiilimenüüs, mis kuvab teistega analoogset puhast 22px ikooni ilma eraldiseisva taustaringita): valitud nupu ikoon koos selle all paikneva tekstiga kuvatakse primaarses smaragdrohelises toonis. Värskendamise ajal näidatakse „Uuenda“ ikoonil ilma nupu taustavärvita sujuvat ühtlase primaarse rohelise värviga pöörlevat animatsiooni (`spin`). „Loe kohe“ ja „Loe hiljem“ nuppude päises asub pisike reaalajas sünkroniseeritud loendur (badge), mis tõstab esile lugemata ja hiljem lugemiseks salvestatud uudiste arvu primaarse smaragdrohelise aktsendiga. Ikoon koos tekstiga on menüüribal vertikaalselt ja horisontaalselt täpselt tsentreeritud. Tekstisildile vajutamisel delegeeritakse klikk sujuvalt vastavale ikooninupule.
* **Põhimenüü ikoonide vihjetekstid (Tooltips):** Töölauavaates on päise ikooninuppude peale hiirega liikudes kuvatav info (atribuudid `title` ja `aria-label`) viidud samadeks mobiilijaluse siltide tekstidega („Allikad“, „Uuenda“, „Konto“, „Paigalda“).
* **Kasutajakonto modaalaken ja olekud:** Profiiliakna tegevusnupud asuvad kahes reas (esimeses reas „Värskenda“ ja „Logi välja“, teises reas „Ekspordi“ ja „Impordi“) kasutajainfo ja MCP paneeli vahel. Nende järel paikneb AI & MCP seadistuste paneel („MCP seadistamine“), mis on kujundatud ruumisäästliku kokkuvolditava akordion-kaardina (vaikimisi suletud olekus `collapsed`, päises sujuva pöörleva nooleindikaatoriga). Avatuna kuvatakse kasutajale valmis kopeeritavad Server URL, OAuth Client ID, OAuth Client Secret ja Token URL väärtused koos võtme kuvamise/peitmise ja roteerimise võimalusega täislaiuses servast-servani paigutusega. Profiiliakna sulgemisel taastatakse akordion automaatselt kokkuvolditud olekusse. Turvalisuse tagamiseks tühjendatakse tundlikud MCP API väljad brauseri mälust väljalogimisel, konto kustutamisel ja seansi aegumisel. Sisendväljad on ekraanilugejate jaoks seotud korrektsete `<label for="...">` atribuutidega. Akordioni all asub pealkirjade märksõnafilter (sisestusväljal infotekst „Märksõna mida ignoreerida...“). Uudisvoo sünkroonimisel kuvatakse nupul pulseeriv esiletõstetud taust ja pöörlev laadimisikoon.
* **Jõudlus:** 60fps reegel: mitte kasutada reaalajas suumiefekte, helendavaid kuma-varje ega `backdrop-filter: blur` filtreid, mis koormavad mobiilseadmete graafikakiirendit.

### 5.2. Hübriidne Andmebaasi Arhitektuur (SQLite & Turso HTTP Pipeline)
* **Automaatne režiimivalik:** Kui `TURSO_DATABASE_URL` puudub, kasutatakse kohalikku faili `lugeja.db` WAL režiimis. Kui URL on olemas, suunatakse päringud automaatselt Turso pilve-SQLite HTTPS Pipeline v2 otspunkti (`/v2/pipeline`).
* **Miks mitte `libsql-python`?** Vlditakse C/Rust teegi mitmelõimelisi hangumisi (GitHub Issue #113). Turso HTTP Pipeline kasutab standardset HTTPS-i (`requests`), toetab rangeid ajalõppe (15 s) ja on 100% stabiilne.
* **HTTP Ühenduste Bassein (Connection Pooling):** Failis `lugeja.py` hoiab `threading.local()` igas lõimes avatuna `requests.Session` objekti koos `requests.adapters.HTTPAdapter` basseiniga (*HTTP Keep-Alive*), hoides kokku 50–150 ms iga päringu kohta TCP ja TLS 1.3 kätluste arvelt.
* **`LibsqlRow` & `TursoCursor`:** Tagavad standardse `sqlite3` API-ga identse liidese (`fetchone()`, `fetchall()`, `execute()`, sõnastiku teisendus `dict(row)`).

### 5.3. Kahetasandiline Pealkirjade Märksõnafilter (Dual-layer Keyword Filtering)
* Kasutaja saab määrata ignoreeritavaid märksõnu (kuni 50 märksõna kasutaja kohta, max 80 tähemärki).
* **Tasand 1 (SQL):** Päringusse lisatakse dünaamiliselt `AND (title NOT LIKE ? ESCAPE '\')` tingimused, kus metamärgid `%`, `_` ja `\` on korrektselt varjestatud.
* **Tasand 2 (Python):** Pythonis kontrollitakse pealkirju `casefold()` meetodiga, mis toetab Unicode'i täielikku teisendust (sh eesti täpitähed `ä, ö, ü, õ, š, ž`).
* Märksõna lisamine või eemaldamine värskendab koheselt uudisvoo ja külgriba lugemata loendurid ilma lehte uuesti laadimata.

### 5.4. Deterministlik Ajavööndite Haldus
* Avaldamisajad teisendatakse serveris alati deterministlikult ajavööndisse `Europe/Tallinn` (`zoneinfo.ZoneInfo("Europe/Tallinn")`), sõltumata sellest, kas server asub UTC pilves (Render.com) või arendaja lokaalses masinas.
* Kliendirakendus (`app.js`) vormindab kuupäeva otse kujule `PP.KK.AAAA TT:MM` ilma brauseripoolse lisanduva ajavööndi nihketa.

### 5.5. Turvalisus ja Töökindlus
* **SSRF Kaitse (`parser.is_safe_url`):** Enne mis tahes välise URL-i pärimist lahendatakse domeeni IP-aadress DNS-tasemel. Blokeeritakse RFC 1918 privaatsed võrgud (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), tagasisideaadressid (`127.0.0.1`, `localhost`, `::1`), multisaated ja pilve metaandmete otspunktid (`169.254.169.254`, `metadata.google.internal`).
* **Teenusetõkestusrünnete (DoS) vältimine (`parser.safe_http_get`):** Välisallikate vastuse maht on piiratud 8 MB-ga (`MAX_RESPONSE_BYTES`). Üle 8 MB vastused katkestatakse koheselt. Andmed loetakse 32 KB voogedastuse tükkidena range 7–10 s ajalõpuga.
* **XXE Kaitse:** OPML XML failide parsimisel kasutatakse eranditult turvalist `defusedxml.ElementTree` parserit koos täiendava `<!ENTITY` ja `<!DOCTYPE` kontrolliga.
* **XSS ja CSP:** Kõik URL-id puhastatakse lubatud protokollide (`http://`, `https://`) kontrolliga. HTML mallis rakendatakse ranget `Content-Security-Policy` päist.

### 5.6. Uudisvoo ja Kerimise Mehaanika
* **Loetuks märkimine kerimisel:** Uudis märgitakse automaatselt loetuks ainult siis, kui see on vaateväljast ülespoole päise alla välja keritud (`rect.bottom <= 50px`) või lehe lõppu jõudes (`rect.top <= 100px`).
* **Uudiste säilimine:** Läbiloetud uudised säilivad voos (`is-read` olekus) ka tagasi üles kerides, võimaldades kasutajal sirvitud uudiseid uuesti lugeda.
* **Tagasi üles nool (Scroll to Top FAB):** Nool kuvatakse ekraanile alles siis, kui uudisvoo viimane uudis on keritud ekraani ülaserva (`rect.top <= topThreshold`).
* **Mobiilimenüü kerimislukk:** Kui allikate külgriba on mobiilivaates avatud, on taustal olev uudistevoog ja dokumendi keha liikumatu (`position: fixed`, `overflow: hidden`, `overscroll-behavior: contain`), tagades, et menüüd sirvides taustaleht kaasa ei liigu.
* **Mobiilijaluse sujuv peitmine allikate avamisel:** Kui allikate menüü (külgriba sahtel) mobiilis avatakse, libiseb jaluse menüüriba (`.top-bar`) sujuvalt ekraani alla peitu (`translateY(...)`), tagades täieliku fookuse allikate nimekirjale. Allikate menüü sulgumisel libiseb jalus automaatselt tagasi vaatesse.
* **Allikapõhine loetuks märkimine ja varasemad uudised:** Üldine nupp „Märgi kõik kuvatavad lood loetuks“ ja üldine nupp „Vaadatud“ on eemaldatud peamenüüst. Nupud „Kuva varasemad“ (`.btn-group-toggle-read`) ja „Märgi loetuks“ (`.btn-group-mark-read`) asuvad kõrvuti iga andmeallika päises, kusjuures nuppu „Märgi loetuks“ kuvatakse ainult siis, kui allikal on reaalselt lugemata uudiseid (kui uusi uudiseid pole või kõik lood on loetud, nuppu ei kuvata). Kui üksikul allikal uusi uudiseid pole, on ka päisest silma nupp peidetud ning varasemate lugude vaatamine toimub kaardi sisese nupu kaudu. Iga andmeallika kohta hoitakse andmebaasis alles maksimaalselt 25 viimati loetud uudist (lugemata uudiseid kuni 500; hiljem lugemiseks salvestatud artiklid ei kustu kunagi). Kärbitud artiklite URL-id lisatakse tabelisse `deleted_articles`, vältides nende uuesti tõmbamist RSS-voost.
* **„Loe hiljem“ reeglid ja kustutamine:** „Loe hiljem“ nimekirjas kuvatakse salvestatud artiklid alati puhtalt nagu tavalised lugemata uudised ilma loetud staatuse ega tuhmumiseta. Selles vaates ei kuvata allika päises ega lugude kõrval nuppu „Märgi loetuks“ ega „Kuva varasemad“ ning artiklite avamisel või kerimisel ei arvestata ega muudeta loetud staatust. Tühja loendi korral ei kuvata abiteksti. Kui artikkel eemaldatakse hiljem lugemisest (järjehoidja nupule vajutades veebiliideses või MCP serveri `remove_read_later` kaudu), hajutatakse ja tõmmatakse kaardi kõrgus sujuvalt kokku (`.is-removing`, `opacity` ja `max-height` animatsioon), kustutatakse uudis andmebaasist lõplikult (`DELETE FROM articles`) ja selle URL salvestatakse tabelisse `deleted_articles`, et välistada loo uuesti lisandumist RSS uuendamisel. Veebiliides ja MCP server käituvad identselt: hiljem lugemise märke eemaldamine kustutab artikli andmebaasist.
* **Tühja oleku tsentreeritud paigutus ja kiirtegevused:** Kui uudisvoog on tühi (nii „Kõik allikad“ vaates kui ka üksiku allika, kategooria või „Loe hiljem“ vaates), tsentreeritakse sisu vertikaalselt ja horisontaalselt ekraanile (`.feed-container.has-empty-state`, `min-height: calc(100dvh - ...)`). Kuvatakse puhas smaragdrohelise ikoonikonteineriga sümbol ilma segavate animatsioonideta ega üleliigse abitekstita ning kontekstuaalsed nupud: esmased smaragdrohelised nupud (`btn btn-primary`: „Värskenda kohe“, „Vaata uudiseid“ või silma ikooniga „Kuva varasemad“ ja „Kõik allikad“). Üksiku allika vaates kuvatakse pealkirjana „[Allika nimi] - kõik loetud“. Mobiilivaates on „Kõik allikad“, „Loe hiljem“ ja üksiku allika tühioleku vaate kaardi raamid, päis ja taust eemaldatud (`border: none`, `background: transparent`, `box-shadow: none`), kuvades sümboli ja nupud puhtalt lehe taustal. Üksiku allika vaates varasemate lugude vaatamisest naastes taastatakse sujuvalt algne nuppudega tühi olek. Tühja oleku korral eemaldatakse uudisvoo lõpuni kerimiseks mõeldud 100vh alaserva polster (`padding-bottom`), tagades esteetilise, tasakaalustatud ja mobiilile optimeeritud vaate ilma ebaloomuliku musta tühimikuta.
* **Sujuv Marquee:** Kui allika nimi külgribal ei mahu kasti, kerib tekst sujuvalt edasi-tagasi ilma *layout thrashing*uta (mõõdetakse otse `scrollWidth` väärtust ilma stiilide sünkroonse ümberlülitamiseta).

### 5.7. Universaalne Veebikraapimine ja Kaardipõhine Pildituvastus
* **Universaalne HTML Kraapimine (`parser.py`):** Kui allikal puudub standardne RSS/Atom voog, kasutatakse BeautifulSoup4-põhist universaalset heuristilist kraapimist (`scrape_articles_from_html`).
* **Jälgimisparameetrite eemaldamine (`strip_tracking_params`):** Artiklite URL-idest eemaldatakse ainult turundus- ja analüütikaparameetrid (`utm_*`, `fbclid`, `gclid`, `ref`, `source`, `itm_*`), säilitades sisulised parameetrid (nt `?id=123`, `?p=456`).
* **Kaardi Piiride Tuvastamine (Card Containment in `find_image_for_card`):**
  * Pildi otsing ei tohi väljuda konkreetse artiklikaardi piiridest.
  * Mööda vanemaid (`curr.parent`, kuni 5 taset) liikudes peatatakse otsing kohe, kui jõutakse lehe struktuursete konteineriteni (`header`, `footer`, `nav`, `aside`, `main`, `body`, `html`).
  * Otsing peatatakse kohe, kui konteineris on rohkem kui üks pealkiri (`headings = curr.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6'], limit=2)` tagab $O(1)$ jõudluse) või teisi pika tekstiga artiklilinke (`has_other_articles`).
  * Kui jõutakse semantilise `<article>` märgendini, töödeldakse see viimase lubatud kaardina ja otsing peatatakse (`break`).
  * Esmalt kontrollitakse, kas pilt või `<picture>` element asub otse lingi sees või sama artikli URL-ile viitavas paralleellinkis.
  * Kui tekstilisel uudisel koondlehel oma kaardi sees pilti ei ole, tagastatakse puhtalt `None` (välistades lehe või veeru päise-, reklaam- või bännerpildi eksliku omistamise).
* **Mitte-artikli Piltide ja Kohatäidete Filter (`IGNORE_IMG_REGEX`):**
  * Piiritletud regulaaravaldis (`(?:[._/-](?:ad|advert|banner|b%c3%a4nner|logo|icon|button|btn|avatar|profile|author|spacer|placeholder)[._/-]|1x1|pixel|tracking|tracker|blank\.gif|data:image)`) välistab bännerid, reklaamid, logod ja autorite profiilipildid, vältides valepositiivseid vasteid legitiimsetes sõnades (nt `upload`, `road`, `head`, `lead`).
* **CDN `srcset` Turvaline Parsimine:**
  * `<source>` ja `<img>` elementide `srcset` väärtused parsitakse spetsifikatsioonikohase regulaaravaldisega `re.split(r',\s+', ...)`, vältides komasid sisaldavate dünaamiliste CDN URL parameetrite (nt Thumbor, Delfi CDN `/filters:format(webp),quality(85)/`) vigast tükeldamist.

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
* `idx_categories_user` – `categories(user_id)`
* `idx_categories_user_name` – `categories(user_id, name COLLATE NOCASE)`
* `idx_sources_user` – `sources(user_id)`
* `idx_sources_category` – `sources(category_id)`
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

---

## 7. REST API Spetsifikatsioon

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
| `POST` | `/api/articles/<id>/open` | Märgib artikli loetuks artiklilingil klikkimisel. |
| `POST` | `/api/articles/<id>/read` | Märgib üksiku artikli loetuks või lugemata olekusse (`{ is_read: true\|false }`). |
| `POST` | `/api/articles/<id>/read-later` | Lülitab artikli "Loe hiljem" staatust (`{ is_read_later: true\|false }`). Märke eemaldamisel (`is_read_later: false`) kustutatakse artikkel andmebaasist ja salvestatakse URL tabelisse `deleted_articles`. |
| `POST` | `/api/articles/read-batch` | Märgib artiklite massiivi loetuks (kasutusel kerimisel, max 500 ID-d). |
| `POST` | `/api/articles/read-all` | Märgib kindla allika või kategooria artiklid loetuks (`?source_id=<id>` või `?category_id=<id>`). |
| `POST` | `/api/refresh` | Käivitab väliste allikate kraapimise taustalõimes (päisenupust või kiirklahviga `r`). |
| `GET` | `/api/refresh/status` | Tagastab hetkel käimasoleva taustauuenduse staatuse (`{ is_refreshing: true\|false }`). |

### 7.5. Model Context Protocol (MCP) ja OAuth 2.1 Autoriseerimisserver

Lugeja sisaldab pilvepõhist Streamable HTTP MCP serverit (`/mcp`), mis vastab ametlikule spetsifikatsioonile `2025-03-26` (ühildub ka `2024-11-05` klientidega) ja suhtleb standardse JSON-RPC 2.0 protokolliga. Lisaks toetatakse nii staatilisi Bearer tokeneid (Claude Desktop, Cursor, Antigravity) kui ka täielikku OAuth 2.1 autoriseerimisserverit PKCE-ga (Google Gemini Connected Apps / Enterprise).

#### HTTP ja OAuth Otspunktid
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET, OPTIONS` | `/mcp` | MCP teenuse staatus, transpordikiht, toetatud versioonid ja metaandmed. |
| `POST` | `/mcp` | MCP Streamable HTTP JSON-RPC 2.0 otspunkt (`initialize`, `tools/list`, `tools/call`, `resources/list`, `prompts/list`, `ping`). Nõuab Bearer tokenit. Puudumisel tagastab 401 koos `WWW-Authenticate: Bearer realm="Lugeja MCP", resource_metadata="..."`. |
| `OPTIONS` | `/mcp` | CORS preflight päringute käsitleja (lubab päised `Authorization`, `Content-Type`, `Accept`). |
| `GET, OPTIONS` | `/.well-known/oauth-authorization-server` | RFC 8414 OAuth 2.0 / 2.1 serveri metaandmete avastamine (avastatav Google Gemini poolt). |
| `GET, OPTIONS` | `/.well-known/openid-configuration` | OpenID Connect / OAuth metaandmete ühilduvusotspunkt. |
| `GET, OPTIONS` | `/.well-known/oauth-protected-resource` | RFC 9207 OAuth Protected Resource Metadata (viitab Lugeja autoriseerimisserverile ja `/mcp` ressursile). |
| `POST, OPTIONS` | `/oauth/register` | RFC 7591 Dynamic Client Registration klientidele (nt Google Gemini registreerib kliendi ja saab `client_id`). |
| `GET, POST` | `/oauth/authorize` | OAuth 2.1 nõusolekuleht (Consent Page) tumedas Material Design 3 stiilis. Toetab sisselogitud sessiooni või parooliga kinnitamist ning väljastab ühekordse autoriseerimiskoodi. |
| `POST, OPTIONS` | `/oauth/token` | RFC 6749 & RFC 7636 tokenivahetus. Toetab nii `grant_type=client_credentials` (Google Gemini serveriühendus ja masin-masin) kui ka `grant_type=authorization_code` (brauseripõhine PKCE). |
| `POST, OPTIONS` | `/oauth/revoke` | RFC 7009 tokeni tühistamise otspunkt. |
| `GET` | `/api/user/mcp-token` | Tagastab sisselogitud kasutaja kehtiva MCP ligipääsutokeni ja otspunkti aadressi. |
| `POST` | `/api/user/mcp-token` | Genereerib ja salvestab kasutajale uue unikaalse MCP ligipääsutokeni (`lugeja_mcp_...`). |

#### Toetatud MCP Tööriistad (Tools) ja Annotatsioonid
Kõik tööriistad sisaldavad ametlikke MCP käitumisvihjeid (`annotations`: `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`), mis võimaldavad AI klientidel (nt Gemini, Claude, Cursor) lugemistoiminguid automaatselt ilma kasutajalt iga kord kinnitust küsimata käivitada:
1. **`get_unread_news`**: Tagastab kasutaja viimased lugemata artiklid (`limit`, valikuline `category`, `source_id`). Kasutaja pealkirjade märksõnafiltrid rakendatakse automaatselt (`readOnlyHint: true`).
2. **`search_news`**: Otsib artikleid pealkirja või allika nime järgi (`query`, `limit`, `unread_only`). Rakendab samuti märksõnafiltreid (`readOnlyHint: true`).
3. **`read_article_fulltext`**: Tõmbab turvaliselt veebist artikli puhta täisteksti (`url` või `article_id`), eemaldades reklaamid, menüüd ja küpsisebännerid (`readOnlyHint: true`).
4. **`get_read_later`**: Tagastab kasutaja "Loe hiljem" nimekirja kuuluvad artiklid (`limit`, `readOnlyHint: true`).
5. **`mark_as_read`**: Märgib artiklite massiivi loetuks (`article_ids: [id1, id2, ...]`, `readOnlyHint: false`).
6. **`save_read_later`**: Lisab artikli kasutaja "Loe hiljem" nimekirja (`article_id`, `readOnlyHint: false`).
7. **`remove_read_later`**: Eemaldab artikli kasutaja "Loe hiljem" nimekirjast ja kustutab selle andmebaasist (`article_id`, valikuline `article_ids`, `readOnlyHint: false`, `destructiveHint: true`, `idempotentHint: true`). URL salvestatakse tabelisse `deleted_articles`.
8. **`list_sources`**: Tagastab tellitud uudisallikad, nende kategooriad ja lugemata uudiste arvud (`category`, `readOnlyHint: true`).
9. **`refresh_feeds`**: Käivitab taustal kõigi kasutaja allikate uudistevoo sünkroonimise (`readOnlyHint: false`).

#### MCP Ressursid ja Valmispromptid
* **Ressursid**: `lugeja://feed/unread` (lugemata uudised), `lugeja://feed/read-later` (hiljem lugemiseks), `lugeja://sources` (allikad).
* **Promptid**: `daily_briefing` (päevakokkuvõte koos allikate süvaanalüüsiga) ja `topic_digest` (teemapõhine uudiste analüüs ja allikate võrdlus).

#### Autentimise Meetodid

##### 1. Google Gemini Serveriühendus (OAuth Client ID ja Client Secret / Client Credentials)
Kui Gemini nõuab serveriga ühendumisel eelnevalt määratud Client ID ja Client Secret volitusi:
* **Server URL**: `https://lugeja.up.railway.app/mcp`
* **OAuth Client ID**: kasutajanimi (nt `kristjan`, toetatud on ka `lugeja`)
* **OAuth Client Secret**: kasutaja personaalne MCP API võti (või `MCP_API_KEY` keskkonnamuutujast)
* **Token URL**: `https://lugeja.up.railway.app/oauth/token`
* **Authorization URL**: `https://lugeja.up.railway.app/oauth/authorize`

Kõik need väärtused koos mugavate kopeerimisnuppudega on kuvatud otse Lugeja kasutajaprofiili modaalaknas („Konto“ -> „MCP seadistamine“). Gemini teeb otspunktile `/oauth/token` masin-masin päringu (`grant_type=client_credentials`), saab Bearer tokeni ning loob kohese ühenduse.

##### 2. Google Gemini Brauseripõhine Volitus (OAuth 2.1 + PKCE)
Kui klient toetab interaktiivset brauseri autoriseerimist, avastatakse serveri aadress `/.well-known/oauth-authorization-server` kaudu:
1. Gemini suunab kasutaja aadressile `/oauth/authorize?client_id=...&redirect_uri=...&code_challenge=...&code_challenge_method=S256&state=...`. Otspunkt aktsepteerib dünaamiliselt registreeritud kliente (`/oauth/register`), Google Gemini standardseid kliente ning kasutajanime `client_id`-na, kontrollides rangelt HTTPS redirect-aadressi ja kohustuslikku PKCE-d.
2. Kasutaja kinnitab ligipääsu Lugeja smaragdrohelisel nõusolekulehel (olemasoleva seansi või parooliga sisselogimise teel).
3. Lugeja suunab brauseri tagasi Gemini callback-aadressile ühekordse koodiga (`code`) ja väljastaja identifikaatoriga (`iss`).
4. Gemini vahetab koodi ja `code_verifier` abil turvaliselt tokeni vastu otspunktis `/oauth/token`.

##### 3. Claude Desktop, Cursor ja Antigravity (Staatiline Bearer Token)
AI kliendi seadistusfaili näidis (`claude_desktop_config.json` või Cursor/Antigravity MCP seaded):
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

Turvalise staatilise võtme genereerimine terminalis või profiiliaknas:
```bash
python3 -c "import secrets; print(f'lugeja_{secrets.token_hex(24)}')"
```

---

## 8. Samm-sammuline Taasloomise Juhend (Recreation Runbook)

Kui seda projekti on vaja uuesti nullist luua tühjas repositooriumis, peab AI agent järgima järgmist sammude järjestust:

1. **Keskkond ja Sõltuvused:**
   - Loo fail `requirements.txt` järgmiste pakettidega: `flask>=3.0.0`, `requests>=2.31.0`, `feedparser>=6.0.10`, `beautifulsoup4>=4.12.0`, `gunicorn>=21.0.0`, `defusedxml>=0.7.1`, `python-dotenv>=1.0.0`.
   - Loo virtuaalkeskkond `.venv` ja paigalda paketid.
2. **Voogude Parsimise ja Kraapimise Mootor (`parser.py`):**
   - Loo `is_safe_url(url)` funktsioon DNS kontrolliga (blokeeri RFC 1918, loopback, multisaated).
   - Loo `safe_http_get(url)` voogedastusega (max 8 MB limiit, ajalõpp 7–10 s).
   - Implementeeri `extract_article_content(url)` artikli puhta teksti eraldamiseks BeautifulSoup4 abil (reklaamide, menüüde ja skriptide eemaldamine).
   - Implementeeri RSS/Atom parsimine ja HTML veebikraapimine BeautifulSoup4 abil koos `Europe/Tallinn` ajavööndi teisendamisega.
3. **Andmebaasikiht ja Server (`lugeja.py`):**
   - Implementeeri `TursoHttpClient`, `TursoCursor` ja `LibsqlRow` koos `requests.Session` ühenduste basseiniga.
   - Loo `init_db()` funktsioon tabelite (`users` koos veeruga `api_token`, `categories`, `sources`, `articles`, `keyword_filters`, `password_resets`, `deleted_articles`) ja indeksite initsialiseerimiseks.
   - Implementeeri seansipõhine autentimine, paroolide räsimine PBKDF2 abil ja parooli taastamine tokeniga.
   - Implementeeri taustalõim `background_scheduler()` allikate perioodiliseks pärimiseks `ThreadPoolExecutor` abil (kuni 12 paralleelset lõime), puhastades loetud artikleid iga allika kohta maksimaalselt 25 viimase loetud looni (`prune_unread_articles`) ja ignoreerides tabelis `deleted_articles` olevaid kirjeid.
   - Registreeri MCP serveri blueprint (`app.register_blueprint(mcp_bp)`).
4. **Model Context Protocol (MCP) Server (`mcp_server.py`):**
   - Loo Streamable HTTP JSON-RPC 2.0 otspunkt (`/mcp`, toetatud protokollid `2025-03-26` ja `2024-11-05`).
   - Implementeeri Bearer tokeni autentimine (`MCP_API_KEY` keskkonnamuutuja ja `users.api_token` andmebaasist).
   - Implementeeri MCP tööriistad (`get_unread_news`, `search_news`, `read_article_fulltext`, `get_read_later`, `mark_as_read`, `save_read_later`, `remove_read_later`, `list_sources`, `refresh_feeds`).
   - Implementeeri ressursid (`lugeja://...`) ja valmispromptid (`daily_briefing`, `topic_digest`).
5. **Kasutajaliides (Frontend):**
   - Loo `templates/index.html` Jinja2 mall semantilise struktuuri, modaalakende (sh kokkuvolditava akordionina kujundatud MCP seadistus) ja ligipääsetavusega.
   - Loo `static/css/style.css` Material Design 3 disainisüsteemi tokenite, tonaalsete konteinerite, hõljuva 72px pill-kujulise mobiilimenüü ja responsiivse paigutusega.
   - Loo `static/js/app.js` uudisvoo renderdamise, kerimisel loetuks märkimise, marquee ja sünkroonimisega.
6. **PWA ja Offline Tugi:**
   - Loo `static/manifest.json` ja ikoonid kataloogis `static/icons/`.
   - Loo `static/sw.js` App Shell ja andmete vahemälustrateegiatega.
7. **Verifitseerimine:**
   - Käivita `.venv/bin/python -m py_compile lugeja.py parser.py mcp_server.py`.
   - Käivita testserver `.venv/bin/python lugeja.py` ja kontrolli kõiki otspunkte (sh `GET /mcp` ja `POST /mcp`).

---

## 9. Paigaldamine ja Pilvekeskkond (Render.com, Railway.com ja Turso)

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
   * **Start Command:** `gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile - lugeja:app`
4. Lisa keskkonnamuutujad (**Environment Variables**), vaata tabelit allpool.

### 9.3. Railway.com Paigaldamine
1. Loo konto aadressil [railway.com](https://railway.com) ja alusta uut projekti (**New Project** -> **Deploy from GitHub repo**).
2. Railway tuvastab automaatselt repositooriumi juures asuva `railway.toml` faili ja rakendab ehituse ning käivituse seadistused:
   * **`builder`**: `NIXPACKS` (tuvastab automaatselt Pythoni sõltuvused failist `requirements.txt`).
   * **`startCommand`**: `gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile - lugeja:app`
   * `--workers 1`: Välistab mitme taustalõime (`background_scheduler`) dubleeriva käivitamise ja mälu lukustuse konfliktid.
   * `--threads 4`: Tagab samaaegsete HTTP päringute kiire teenindamise ka siis, kui üks lõim ootab väliseid RSS päringuid.
   * `--timeout 120`: Hoiab ära töötaja ootamatu sulgemise aeglaste uudisvoogude või mahuka OPML impordi ajal.
   * `--access-logfile - --error-logfile -`: Suunab logid otse reaalajas Railway konsooli.
   * **`healthcheckPath`**: `/` (kontrollib veebirakenduse toimivust enne liikluse suunamist).
3. Seadista avalik domeen: Teenuse vaates **Settings** -> **Networking** -> **Generate Domain** (või seo kohandatud domeen).
4. Lisa teenuse keskkonnamuutujad (**Variables**), vaata tabelit allpool.

### 9.4. Pilvekeskkonna Muutujad (Environment Variables)

| Muutuja | Kohustuslik | Kirjeldus / Näidisväärtus |
| :--- | :--- | :--- |
| `TURSO_DATABASE_URL` | Jah (pilves) | Turso andmebaasi URL (`libsql://lugeja-[tiim].turso.io`). |
| `TURSO_AUTH_TOKEN` | Jah (pilves) | Turso autentimistoken. |
| `SECRET_KEY` | Jah (pilves) | Pikk juhuslik turvavõti seansiküpsiste krüpteerimiseks. |
| `DATABASE_PATH` | Ei | Kohaliku SQLite faili asukoht, nt Railway Persistent Volume puhul (`/data/lugeja.db`). |
| `APP_URL` | Ei | Rakenduse avalik baas-URL parooli taastamise linkide jaoks (nt `https://lugeja.up.railway.app`). |
| `ALLOWED_HOSTS` | Ei | Komaga eraldatud lubatud Host-päiste loend Host Header Injection tõkestamiseks (Render ja Railway domeenid tuvastatakse automaatselt). |
| `MCP_API_KEY` | Ei | Globaalne administraatori API võti MCP serveri otspunktile (`/mcp`). |
| `SMTP_HOST` | Ei | SMTP serveri aadress paroolitaaste meilide saatmiseks (nt `smtp.gmail.com`). |
| `SMTP_PORT` | Ei | SMTP port (tavaliselt `587`). |
| `SMTP_USER` | Ei | SMTP kasutajanimi / e-post. |
| `SMTP_PASSWORD` | Ei | SMTP parool / Google App Password. |
| `SMTP_FROM` | Ei | Saatja aadress e-kirjades. |
| `SMTP_TLS` | Ei | STARTTLS krüpteering (`true`). |

---

## 10. Agendi Piirangud ja Kokkulepped (Agent Boundaries)

* **Dokumentatsiooni Sünkroonsus:** Iga kord, kui lisatakse või muudetakse andmemudeleid, REST API otspunkte, keskkonnamuutujaid või arhitektuurilisi mustreid, **tuleb koheselt uuendada nii `README.md` kui ka `AGENTS.md`**.
* **`README.md` Piirangud:** `README.md` peab jääma lühikeseks, inimestele suunatuks (eesmärk ~40–70 rida, rangelt alla 80 rea) ega tohi sisaldada koodisisest lekkeinfot (muutujate nimesid, DOM ID-sid, tehnilisi siseklasse). Kõik detailid kuuluvad eranditult faili `AGENTS.md`.
* **Sõltuvuste Poliitika:** Ära lisa uusi kolmandate osapoolte teeke ilma otsese põhjenduseta. Eelista alati standardteeke (`sqlite3`, `zoneinfo`, `secrets`, `threading`).
* **Koodistiil ja Ligipääsetavus:** Säilita puhas Vanilla JavaScript ja Vanilla CSS ilma raamistiketa (Tailwind, React, jQuery). CSS klassid peavad järgima M3 disainikeelt.
* **Turvalisus:** Ära kunagi salvesta ega avalikusta paroole, API võtmeid ega tootmissaladusi dokumentatsioonis või repositooriumi failides.
