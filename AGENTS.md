# Lugeja: Projekti Spetsifikatsioon ja Arendusjuhend

See dokument kirjeldab veebirakenduse **Lugeja** täielikku tehnilist spetsifikatsiooni, arhitektuuri, funktsionaalsust, andmemudelit, API-sid ja arenduspõhimõtteid.

---

## 1. Ülevaade ja Visioon

* **Projekti nimi:** Lugeja
* **Mis see on?** Kiire, kergekaaluline, minimalistlik ja kaasaegne tume veebirakendus ning Progressive Web App (PWA) RSS voogude ja veebiuudiste lehtede lugemiseks mitmele kasutajale.
* **Disainifilosoofia (Google Material Design 3 / Material You):** 
  * *Dark-Mode First* M3 (*Material You*) disainikeel smaragdrohelise seemnevärviga (`#358D4D`).
  * **M3 tonaalne pinnahierarhia (Tonal Surface Containers):** sügav M3 tumeroheline-grafiit taust (`--md-sys-color-background: #0F1511`), madal konteiner (`--md-sys-color-surface-container-low: #171D19`), standardkonteiner (`--md-sys-color-surface-container: #1B211D`), kõrgem konteiner (`--md-sys-color-surface-container-high: #252B27`) ja kõrgeim konteiner (`--md-sys-color-surface-container-highest: #303632`).
  * **M3 Primaarne ja Tertsiaarne värvipalett:** ere smaragdroheline aktsent (`--md-sys-color-primary: #8BD69E`) koos tonaalse konteineriga (`--md-sys-color-primary-container: #155229` ja `--md-sys-color-on-primary-container: #A6F2B8`) ning soe merevaigutoonis tertsiaarne palett (`--md-sys-color-tertiary: #FFB951` ja `--md-sys-color-tertiary-container: #633F00`) funktsioonidele "Loe hiljem" ja administraatori staatusele.
  * **M3 geomeetria ja komponendid:** täisümarad (*pill-shaped*, `9999px`) nupud, navigatsioonisahtli aktiivsed indikaatorid ja märgised, `16px` ümarate nurkadega M3 uudistekaardid ning `28px` nurkadega M3 dialoogiaknad.
  * **60fps jõudlus:** teadlikult on loobutud seadmeid koormavatest rasketest efektidest (nt `backdrop-filter: blur`, pidev reaalajas suumimine ja helendavad kuma-varjud), tagades maksimaalse sujuvuse ja välkkiire laadimise ka vanematel mobiilseadmetel.
  * Selge visuaalne hierarhia ning ametlik M3 tüpograafia (`Roboto` ja `Roboto Mono`).

---

## 2. Projekti Struktuur

```text
Lugeja/
├── lugeja.py           # Flask backend server, autentimine, taustalõim ja REST API otspunktid
├── parser.py           # RSS/Atom voogude parsimine ja HTML veebikraapimine (BeautifulSoup4)
├── lugeja.db           # Kohalik SQLite andmebaas (vaikimisi, kui Turso pole seadistatud)
├── requirements.txt    # Pythoni sõltuvused (Flask, requests, feedparser, beautifulsoup4, gunicorn, defusedxml, python-dotenv)
├── README.md           # Lihtne ja ülevaatlik projekti tutvustus ning käivitusjuhend (Render + Turso)
├── AGENTS.md           # Käesolev projekti spetsifikatsioon ja arendusjuhend
├── static/             # Kliendipoolsed staatilised failid
│   ├── css/
│   │   └── style.css   # Rakenduse CSS disainisüsteem, muutujad ja responsiivne paigutus
│   ├── js/
│   │   └── app.js      # Kliendirakenduse loogika, PWA tugi, sünkroonimine ja kerimismehaanika
│   ├── icons/          # PWA ja mobiilirakenduse ikoonid (192px, 512px, maskable, apple)
│   ├── manifest.json   # Web App Manifest konfiguratsioon
│   ├── sw.js           # Service Worker võrguühenduseta toe ja vahemälu halduseks
│   └── favicon.svg     # Lugeja ametlik smaragdroheline SVG ikoon
└── templates/
    └── index.html      # Jinja2 peamine HTML lehemall
```

---

## 3. Põhifunktsioonid ja Kasutajaliides

### 3.1. Ühtne ülemine päiseriba (Top Bar)
* **Fikseeritud 64px kõrgune tume päiseriba:** Püsib ekraani ülaservas ja hoiab lehe struktuuri stabiilsena.
* **Vasakus servas:**
  * Külgriba peitmise ja avamise nupp (`#btnToggleSidebar`).
  * Lugeja ametlik smaragdroheline SVG logo ja pealkiri.
* **Paremas servas (ikooninupud):**
  * **Paigalda rakendus** (`#btnInstallPwa`, ekraan ja nool): kuvatakse dünaamiliselt brauserites, mis toetavad PWA paigaldamist (`beforeinstallprompt` sündmus).
  * **Kuva ka loetud uudised** (`#btnToggleRead`, silma ikoon): lülitatav nupp, mis aktiivses olekus helendab roheliselt. Sisselülitatuna kuvatakse iga allika kohta kuni viimased 100 uudist.
  * **Märgi kõik loetuks** (`#btnMarkAllRead`, linnukese ikoon): märgib hetkel kuvatavad uudised ühe klikiga loetuks.
  * 🔄 **Uuenda** (`#btnRefresh`, pöörlevate noolte ikoon): käivitab allikate täieliku veebikraapimise ja RSS-kontrolli koos sujuva animatsiooniga (kiirklahv `r`).
  * 👤 **Kasutajakonto ringikujuline nupp** (`#btnUserMenu`): kuvab kasutaja initsiaali rohelise äärisega ringi sees. Vajutamisel avaneb kasutajaprofiili ja statistika aken.

### 3.2. Kasutajaprofiili ja Statistika aken (User Profile Modal)
Avaneb päise kasutajanupule vajutades:
* **Kasutaja info:** initsiaaliga avatar, kasutajanimi, rollimärgis (`Admin` või `Kasutaja`) ja konto loomise kuupäev.
* **Statistika paneel:**
  * **Tellitud:** tellitud allikate koguarv.
  * **Kat.:** kasutaja loodud kategooriate koguarv.
  * **Sirvitud:** voos loetuks märgitud ja mööda keritud uudiste koguarv.
  * **Loetud ja lugemise määr (%):** reaalajas loendur uudistest, millel kasutaja on eraldi klikkinud, et artiklit avada ja lugeda (avatud lood) koos lugemise protsendiga kogu voost.
  * **Aktiivseim ja Loetuim kõrvuti:** standardse 2-veerulise ruudustiku kastides kõrvuti (aktiivseim toob välja voogu enim panustava allika ning loetuim enim avatud allika). Kui allika nimi on pikem kui kast (nii mobiilis kui töölaual), kerib tekst kasti sees vaikselt ja sujuvalt edasi-tagasi (`marquee`), tagades kogu nime täieliku loetavuse.
  * **Seadmete kasutus (Mobiil vs Arvuti) graafiline riba:**
    * Vasakul mobiili ikoon ja kasutusprotsent, paremal arvuti ikoon ja kasutusprotsent.
    * Riba kuvab sujuva mitmeastmelise värvigradiendi (`linear-gradient`), mis pehmelt hajub domineeriva seadme rohelisest aktsendist (`#358D4D`) tumedasse tooni.
    * Reaalajas seadmetuvastus ja külastuste/avamiste registreerimine (`device_mobile_count` ja `device_desktop_count`).
* **Alumised tegevusnupud (kõik kõrvuti ühes reas ja joondatud Statistika kasti järgi):**
  * `[ Ekspordi ]` – laadib alla standardse `lugeja_tellimused.opml` XML faili.
  * `[ Impordi ]` – võimaldab importida tellimusi mis tahes OPML/XML failist koos kategooriatega ning käivitab taustauuenduse (üleslaadimisel kuvab olekut `Impordin...`; igale uuele allikale imporditakse taustal **20 viimast uudist** lugemata olekus).
  * `[ Logi välja ]` – lõpetab turvaliselt kasutajasessiooni ja suunab sisselogimisele.
  * `[ Kustuta ]` (tavakonto puhul) – punane kustutamisnupp koos kinnitusaknaga, mis eemaldab konto ja kõik sellega seotud andmed. Administraatori (`Admin`) konto puhul seda nuppu ei kuvata ning ülejäänud kolm nuppu (`Ekspordi`, `Impordi`, `Logi välja`) jagavad omavahel võrdselt kogu rea laiuse ja joonduvad täpselt Statistika kasti järgi.

### 3.3. Vasak külgriba (Sidebar) ja sujuv peitmine
* **Täislaiuses olek (290px):**
  * Ülaosas jaotis **"Allikad"** koos rippmenüüga nupuga **"+ Lisa"** (`#btnOpenAddDropdown`), millest saab mugavalt valida kas **"Lisa uus allikas"** või **"Lisa uus kategooria"**.
  * Allikate loendi alguses on nupp **"Kõik allikad"** koos koondloenduriga.
  * Vahetult selle all asub **"Loe hiljem"** link koos järjehoidja ikooniga ja loenduriga. Aktiivses olekus on nii ikoon kui ka tekst ühtses soojas M3 tertsiaarses toonis (`--md-sys-color-on-tertiary-container` / `--md-sys-color-tertiary`).
  * **Kategooriate hierarhia:**
    * Kasutaja loodud kategooriad kuvatakse teemaplokkidena koos kategooria nime, haldusnuppude ja selle alla kuuluvate allikate loeteluga.
    * Ilma kategooriata allikad kuvatakse vahetult ja puhtalt otse kategooriate nimekirja järel (ilma vahepealkirjata).
    * Iga andmeallika juures kuvatakse: allika nimi, lugemata uudiste loendur (`nav-badge`), allika muutmise pliiatsinupp ning kustutamise ristinupp (puhtad ilma taustaraamideta ikoonid). Kui allika nimi ei mahu ikooni ja lugemata loenduri vahele ära, kerib tekst rahulikult paremalt vasakule ja tagasi (`marquee`) koos pehme servahajutusega (`mask-image`), tagades nime täieliku loetavuse ilma *layout thrashing*uta (mõõdetakse otse `scrollWidth` väärtust ilma stiilide sünkroonse ümberlülitamiseta).
* **Kokkuklapitud olek (72px rail):**
  * Külgriba liigub sujuvalt vasakule (`0.3s cubic-bezier`) ja päise triibunupp lülitub roheliseks aktiivseks olekuks.
  * Menüü peitu minemisel lülitub uudisvoog automaatselt kõigi allikate valikule.
  * Kuvatakse keskele joondatult: **"+"** lisamisnupp, **Kõik allikad** RSS ikoon loenduriga ja **Loe hiljem** järjehoidja ikoon loenduriga.
  * Eelistus salvestatakse veebilehitseja mällu (`localStorage`).
* **Mobiilne sahtelmenüü:**
  * Mobiilis avaneb külgriba hõljuva sahtlina koos taustakattega (`.sidebar-overlay`).
  * Menüü sulgub automaatselt väljapoole menüüd vajutades, päise menüünupule vajutades või Escape-klahviga.
  * Avatud menüüga on taustal asuva lehe kerimine lukustatud, samal ajal kui menüü enda sisu kerib sujuvalt.

### 3.4. Andmeallikate ja kategooriate haldus (CRUD)
* **Puhas algolek:** Uue andmebaasi loomisel ei lisata ühtegi demoallikat ega -kategooriat.
* **Allika lisamine ja OPML import:** Tuvastab sisestatud URL-i põhjal automaatselt RSS-voo või kraabib veebilehe. Lisamisel või OPML-ist importimisel laaditakse iga uue allika kohta **20 viimast uudist** lugemata olekus. Allika lisamisel saab valida olemasoleva kategooria või luua uue kategooria rippmenüüst.
* **Allika muutmine:** Pliiatsiikoon avab eeltäidetud akna nime, aadressi ja kategooria muutmiseks.
* **Allika kustutamine:** Avab selge kinnitusdialoogi koos hoiatusega.
* **Kategooriate haldus:** Kategooria kustutamisel jäävad selle allikad alles (liiguvad kategooriata allikateks).

### 3.5. Uudistevoog, pisipildid ja loetuks märkimise mehaanika
* **Struktureeritud esitus ja ajavöönd:** Uudised kuvatakse rühmitatuna andmeallikate kaupa ning allika sees kronoloogiliselt kuupäeva ja kellaaja järgi (`PP.KK.AAAA TT:MM`, Eesti kohalikus ajas). Nii serveri taustalõimes kui parseris ([`parser.py`](file:///home/kristjan/Scripts/Lugeja/parser.py)) konverteeritakse avaldamisajad deterministlikult ajavööndisse `Europe/Tallinn` (ZoneInfo), tagades identse kellaaja sõltumata sellest, kas server asub UTC pilves (Render.com) või arendaja lokaalses masinas. Frontend ([`app.js`](file:///home/kristjan/Scripts/Lugeja/static/js/app.js)) vormindab kuupäeva otse ilma brauseripoolse topelt-nihketa, toetades ka murdsekunditega ja ISO formaadis ajatempleid. Allikagrupi päises kuvatakse allika ikoon puhtalt ilma ümbritseva taustaraamita ning allika nimi on ikooniga samas elegantses rohelises aktsenttoonis (`--md-sys-color-primary`, `#8BD69E`).
* **Kompaktsed vahed:** Allikagruppide vaheline tühi ala on viidud kompaktseks (`0.75rem` töölaual, `0.5rem` mobiilis).
* **Mobiilivaate lai uudisvoog:** Uudisvoo konteineri (`.feed-container`) külgmised servavahed mobiilis on `0.375rem` (~6px), tänu millele ulatuvad uudistekaardid peaaegu ekraani servadeni, jättes vaid minimaalse ja puhta vahe ekraani äärega.
* **Pisipildid (Thumbnails):** Artiklite juures kuvatakse kvaliteetseid pisipilte (pärit RSS-voost `media:content`/`enclosure` või veebikraapimisest `og:image`). Pildi puudumisel või laadimisveal peidetakse pisipildi plokk automaatselt, et hoida uudise paigutus kompaktne ja puhas.
* **"Loe hiljem" funktsionaalsus:**
  * Iga uudise juures on merevaigukollaselt helendav järjehoidja nupp (`.btn-read-later`).
  * Külgmenüüs "Loe hiljem" lingile vajutades kuvatakse voos kõik hiljem lugemiseks salvestatud uudised.
  * **Andmebaasi säilimise garantii:** Hiljem lugemiseks märgitud lood (`is_read_later = 1`) säilivad andmebaasis alati ega kustu automaatse puhastuse käigus.
* **Piirangud ja andmemahu haldus:** Iga allika kohta hoitakse andmebaasis alles maksimaalselt kuni 500 lugemata uudist ja kuni 100 loetud uudist (uute lisandumisel puhastatakse vanemad tagantpoolt). Loetud uudiste vaates kuvatakse iga allika kohta viimased 100 uudist. Hiljem lugemiseks märgitud uudised (`is_read_later = 1`) säilivad alati ega kuulu kärpimisele.
* **Loetuks märkimine kerimisel ja tühja voo vaade:** Uudis märgitakse automaatselt loetuks ainult siis, kui see on vaateväljast ülespoole päise alla välja keritud (`rect.bottom <= 50px`) või lehe lõppu jõudes (`rect.top <= 100px`). Uudisvoo lõpus on vaba kerimisruum (`calc(100vh - 20px)` / `calc(100svh - 20px)`), tagades viimase uudise sujuva liikumise üle päiseriba ilma hüplemiseta. Kui uudisvoo kerimine on jõudnud lõppu ning keritakse tagasi lehe algusesse või vajutatakse tagasi üles hüppavale noolenupule (`#btnScrollTop`), kuvatakse automaatselt standardne tühja voo vaade ("Uudiseid pole praegu kuvada"), vältides juba läbiloetud vanade uudiste kuvamist.
* **Tagasi algusesse kerimise nool (Scroll-to-top FAB):** Uudisvoo lõpu poole ilmub all paremas nurgas diskreetne noolenupp (`#btnScrollTop`), mis libistab vaate sujuvalt tagasi üles ja kuvab loetud voo järel tühja oleku lehe.
* **Tühja voo vaade ja "Värskenda kohe":** Tühja voo korral kuvatakse teade koos nupuga "Värskenda kohe", mis teeb kiire andmebaasipäringu.
* **Allika vahetamisel kerimisasendi lähtestamine:** Teisele allikale või kategooriale klikkides lähtestatakse kerimisriba alati lehe päisesse (`window.scrollTo({ top: 0, behavior: 'instant' })`), vältides eelmise allika kerimisasendist tulenevat uudiste tahtmatut loetuks märkimist.
* **Klaviatuuri kiirklahvid:**
  * `r` – Käivitab uudisvoo täieliku veebikraapimise ja uuendamise (ainult ilma fookuseta tekstiväljadel ning ilma modifikaatoriteta, et mitte segada brauseri tavapärast lehe värskendamist Ctrl+R / Cmd+R).
  * `Escape` – Sulgeb kõik avatud modaalaknad, lisamise rippmenüü ja mobiilse külgmenüü.

---

## 4. Tehnoloogiad ja Arhitektuur

* **Backend:**
  * **Python (Flask, Gunicorn):** REST API otspunktid, OPML genereerimine/parsimine ja staatiliste failide serveerimine.
  * **Andmebaas:** Hübriidne tugi: lokaalselt SQLite (`lugeja.db`, WAL režiim) ja pilves (Render.com) **Turso** pilve-SQLite ametliku HTTP Pipeline API kaudu.
  * **Andmete hankimine:** `requests`, `feedparser` (RSS/Atom), `BeautifulSoup4` (HTML veebikraapimine) ja `defusedxml` (turvaline OPML XML parsimine).
  * **Taustatööd ja kahetasandiline värskendamine:**
    * **Väline veebikraapimine ja RSS-kontroll:** Serveri taustalõim (`background_scheduler`) kontrollib allikaid iga 30 minuti järel (1800 s) ning käsitsi päisenupu vajutamisel või klahviga `r` (`POST /api/refresh`).
    * **Paralleelne hankimine ja lõimeturvalisus:** Allikate pärimine toimub asünkroonselt `ThreadPoolExecutor` abil (kuni 12 paralleelset lõime). Kasutajapõhine olekuhaldus (`active_user_refreshes`) hoiab ära sama kasutaja paralleelsed kattuvad värskendused, samas kui erinevad kasutajad saavad värskendada sõltumatult.
    * **Kiire andmebaasi sünkroonimine (`syncFeedFromDb()`):** Tühja vaate "Värskenda kohe" nupp, brauseri 5 min automaattaimer ja rakenduse taustalt naasmine sünkroonivad uudised koheselt andmebaasist (<100 ms) ilma väliseid portaale korduvalt pärimata. Lisaks tagab `syncSidebarUnreadCountsFromArticles()`, et külgriba loendurid uuenevad koheselt koos uudisvooga.
* **Frontend:**
  * **Struktuur:** Jinja2 mall (`templates/index.html`).
  * **Stiilid:** Puhas Vanilla CSS (`static/css/style.css`), CSS muutujad, responsiivne disain ilma Tailwindita ja väliste teekideta.
  * **Loogika:** Puhas Vanilla JavaScript (`static/js/app.js`), Fetch API, IntersectionObserver, klaviatuuri kiirklahvid (`Escape`, `r`).
* **PWA & Offline:**
  * Web App Manifest (`static/manifest.json`).
  * Service Worker (`static/sw.js`) vahemälustrateegiatega.
  * Kõrgresolutsioonilised ikoonid (`static/icons/`).

---

## 5. REST API Otspunktid

### 5.1. Autentimine ja Kasutajahaldus
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/auth/me` | Kontrollib praeguse kasutaja seansi olekut, kasutajanime ja admini staatust. |
| `POST` | `/api/auth/register` | Registreerib uue kasutaja (esimene registreerija saab automaatselt adminiks). |
| `POST` | `/api/auth/login` | Logib kasutaja sisse ja seab püsiva HttpOnly seansiküpsise (`lugeja_session`). |
| `POST` | `/api/auth/logout` | Lõpetab kasutaja seansi. |
| `POST` | `/api/auth/delete-account` | Kustutab kasutajakonto ja kõik temaga seotud andmed (admini konto on kaitstud 403 veaga). |
| `POST` | `/api/auth/forgot-password` | Algatab parooli taastamise (genereerib ühekordse tokeni ja saadab e-kirja lingiga). |
| `POST` | `/api/auth/reset-password` | Kinnitab parooli taastamise kehtiva tokeni alusel ja määrab uue salasõna. |
| `PUT` | `/api/user/email` | Uuendab või määrab sisselogitud kasutaja e-posti aadressi profiiliaknas. |
| `GET` | `/api/user/stats` | Tagastab konto vanuse, avatud lood (`opened_count`), sirvitud uudised, aktiivseima ja loetuima allika ning seadmete statistika. |
| `POST` | `/api/user/device` | Salvestab seansi seadmetüübi külastuse (`{ "device": "mobile" \| "desktop" }`). |

### 5.2. Allikad, Kategooriad ja Tellimused
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/sources` | Tagastab kasutaja andmeallikad koos lugemata uudiste arvu ja kategooriaga. |
| `POST` | `/api/sources` | Lisab uue andmeallika (URL, nimi, valikuline `category_id`). |
| `PUT` | `/api/sources/<id>` | Uuendab andmeallika nime, URL-i ja kategooriat. |
| `DELETE` | `/api/sources/<id>` | Eemaldab andmeallika ja sellega seotud artiklid. |
| `GET` | `/api/categories` | Tagastab kasutaja kategooriad koos allikate arvuga. |
| `POST` | `/api/categories` | Loob uue kategooria (`{ "name": "Uudised" }`). |
| `PUT` | `/api/categories/<id>` | Muudab olemasoleva kategooria nime. |
| `DELETE` | `/api/categories/<id>` | Kustutab kategooria (selle allikad jäävad alles ilma kategooriata). |
| `GET` | `/api/export/opml` | Genereerib ja laadib alla kasutaja tellimused OPML 2.0 XML failina. |
| `POST` | `/api/import/opml` | Impordib tellimused ja kategooriad OPML failist ning käivitab taustauuenduse (iga uue allika kohta laaditakse 20 viimast uudist). |

### 5.3. Artiklid ja Uudistevoog
| Meetod | Otspunkt | Kirjeldus |
|---|---|---|
| `GET` | `/api/articles` | Tagastab artiklid (`source_id`, `category_id`, `include_read=0\|1`, `read_later=0\|1`). |
| `POST` | `/api/articles/<id>/open` | Märgib artikli avatuks (`is_opened = 1`), loetuks ja registreerib seadmetüübi. |
| `POST` | `/api/articles/<id>/read` | Märgib üksiku artikli loetuks või lugemata olekusse (`{ is_read: true\|false }`). |
| `POST` | `/api/articles/<id>/read-later` | Lülitab artikli "Loe hiljem" staatust (`{ is_read_later: true\|false }`). |
| `POST` | `/api/articles/read-batch` | Märgib artiklite massiivi loetuks (kasutusel kerimisel). |
| `POST` | `/api/articles/read-all` | Märgib kõik või kindla allika artiklid loetuks (`?source_id=<id>`). |
| `POST` | `/api/refresh` | Käivitab väliste allikate kraapimise taustalõimes (päisenupust või kiirklahviga `r`). |
| `GET` | `/api/refresh/status` | Tagastab hetkel käimasoleva taustauuenduse staatuse (`{ is_refreshing: true\|false }`). |

---

## 6. Andmebaasi Struktuur

### Tabel `users`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `username` (TEXT UNIQUE NOT NULL)
* `password_hash` (TEXT NOT NULL)
* `email` (TEXT)
* `is_admin` (INTEGER DEFAULT 0)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* `device_mobile_count` (INTEGER DEFAULT 0)
* `device_desktop_count` (INTEGER DEFAULT 0)

### Tabel `categories`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `name` (TEXT NOT NULL)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)
* *Unikaalsus:* `UNIQUE(user_id, name)`

### Tabel `sources`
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

### Tabel `articles`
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

### Tabel `password_resets`
* `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
* `user_id` (INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE)
* `token_hash` (TEXT NOT NULL)
* `expires_at` (DATETIME NOT NULL)
* `used_at` (DATETIME)
* `created_at` (DATETIME DEFAULT CURRENT_TIMESTAMP)

### Andmebaasi Indeksid (Performance & Kiirpärimine)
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

---

## 7. Andmebaasi Arhitektuur ja Pilveintegratsioon (SQLite & Turso)

Lugeja kasutab **hübriidset andmebaasilahendust**, mis võimaldab rakendust käivitada sujuvalt nii kohalikus masinas kui ka pilveteenustes (nt Render.com):

### 7.1. Automaatne andmebaasi valik
* **Kohalik režiim (vaikimisi):** Kui keskkonnamuutujat `TURSO_DATABASE_URL` ei ole määratud, kasutatakse kohalikku faili `lugeja.db` Pythoni standardse `sqlite3` mooduli kaudu. Ühendustele rakendatakse automaatselt `PRAGMA journal_mode = WAL` ja `PRAGMA foreign_keys = ON`, mis tagab paralleelsed mittelukustuvad lugemised taustauuenduste ajal.
* **Pilverežiim (Turso):** Kui `TURSO_DATABASE_URL` ja `TURSO_AUTH_TOKEN` on määratud, suhtleb rakendus otse Turso pilve-SQLite andmebaasiga ametliku HTTPS Pipeline API kaudu (`/v2/pipeline`).

### 7.2. Miks Turso pilves (Render.com) vajalik on?
* Render.com tasuta plaanidel on ajutine kettasüsteem (*ephemeral storage*), mis lähtestatakse iga uue koodiversiooni paigaldamisel (*deploy*) või serveri unest ärkamisel.
* Turso pilve-SQLite tagab andmete (kasutajad, allikad, kategooriad, loetud staatused ja järjehoidjad) püsiva säilimise sõltumata serveri unetsüklitest või koodiuuendustest.

### 7.3. Koodi ühilduvuskiht (`TursoHttpClient` ja `TursoCursor`)
Failis `lugeja.py` on implementeeritud kergekaaluline ja stabiilne HTTP klient Turso ametliku `/v2/pipeline` otspunktiga suhtlemiseks:
* **Miks mitte `libsql-python` teek?** LibSQL-i C/Rust teegis esineb teadaolev viga (GitHub Issue #113), kus kaugühenduse voog ja kursorid võivad mitmelõimelises keskkonnas või puhverserverite taga hanguda. Turso HTTP Pipeline kasutab standardset HTTPS-i (`requests` teek), toetab rangeid ajalõppe (`timeout=15s`) ja ei hangu kunagi.
* **`LibsqlRow`:** Tagab tõstutundetu veergude lugemise, indeksi järgi lugemise, turvalise `.get()` meetodi ning sõnastikuks teisendamise.
* **`TursoCursor` ja `TursoHttpClient`:** Pakuvad standardse `sqlite3` API-ga identseid meetodeid (`cursor()`, `execute()`, `executemany()`, `fetchone()`, `fetchall()`, `commit()`, `close()`).
* **Veakindlus ja `RETURNING id`:** Haldab ohutult tehingute olekuid ning kasutab `RETURNING id` lauseid uute kirjete ID-de koheseks kättesaamiseks.
* **HTTP ühenduste bassein (Connection Pooling):** Kasutab lõimepõhist `requests.Session` seanssi (`threading.local()`) koos `requests.adapters.HTTPAdapter` ühenduste basseiniga. See hoiab HTTPS ühenduse Turso pilveserveriga avatuna (*HTTP Keep-Alive*), elimineerides korduvad TCP ja TLS 1.3 kätlused ning kiirendades andmebaasipäringuid 50–150 ms võrra iga päringu kohta.

---

## 8. Progressive Web App (PWA) ja Offline Arhitektuur

### 8.1. Service Worker ja vahemälustrateegiad (`/sw.js`)
Service Worker tagab välkkiire avanemise ja võrguühenduseta toe:
1. **App Shell (Cache First):**
   * Rakenduse tuumikfailid (`/`, CSS, JS, manifest, ikoonid) vahemälustatakse paigaldamisel (`lugeja-shell-v22`).
   * Staatilised failid (`style.css`, `app.js`) kasutavad HTML-is dünaamilist versiooniparameetrit (`?v=22`), mis tagab uute koodiversioonide paigaldamisel vahemälu kohese värskendamise.
   * Lehe avamisel tagastatakse need koheselt lokaalsest vahemälust.
2. **API andmed (Network First with Cache Fallback & No-Cache päised):**
   * Server (`lugeja.py`) tagastab kõigile `/api/` otspunktidele `Cache-Control: no-cache, no-store, must-revalidate, max-age=0` päised.
   * Service Worker ja kliendi Fetch API sooritavad päringud `cache: 'no-store'` režiimis ja ajatempliga, välistades vananenud loendurite kuvamise.
   * Võrguühenduse puudumisel (*offline*) tagastatakse vahemälust viimati edukalt laaditud andmed (`lugeja-data`).
3. **Staatilised ressursid (Stale-While-Revalidate):**
   * Pildid ja ikoonid kuvatakse koheselt vahemälust ning uuendatakse taustal.

### 8.2. Web App Manifest ja Ikoonid
* `/manifest.json` määrab: `display: "standalone"`, `start_url: "/"`, `theme_color: "#0F1511"`, `background_color: "#0F1511"`.
* Ikoonid kataloogis `static/icons/`:
  * `icon-192.png` ja `icon-512.png` (standardne töölaua ja mobiili avaekraan).
  * `icon-maskable-192.png` ja `icon-maskable-512.png` (Androidi adaptiivsed ikoonid).
  * `apple-touch-icon.png` (iOS Safari jaoks).

---

## 9. Paigaldamine ja Arendusjuhised

### 9.1. Virtuaalkeskkonna loomine ja sõltuvused
```bash
# Virtuaalkeskkonna loomine
python3 -m venv .venv
source .venv/bin/activate

# Sõltuvuste paigaldamine
pip install -r requirements.txt
```

### 9.2. Rakenduse käivitamine kohapeal
```bash
python3 lugeja.py
```
Rakendus on kättesaadav aadressil: `http://127.0.0.1:5000`

### 9.3. Keskkonnamuutujad
| Muutuja | Vaikimisi | Kirjeldus |
|---|---|---|
| `TURSO_DATABASE_URL` | *puudub* | Turso andmebaasi aadress (nt `libsql://lugeja-org.turso.io`). Vajalik tootmises. |
| `TURSO_AUTH_TOKEN` | *puudub* | Turso andmebaasi autentimistoken. Vajalik tootmises. |
| `SECRET_KEY` | *dünaamiline `secrets.token_hex(32)`* | Flaski seansiküpsiste krüptovõti (soovitatav määrata püsivaks tootmises). |
| `PORT` | `5000` | Veebiserveri kuulamise port. |
| `APP_URL` | *puudub* | Rakenduse avalik baas-URL parooli taastamise linkide jaoks. |
| `ALLOWED_HOSTS` | *puudub* | Komaga eraldatud lubatud Host-päiste loend Host Header Injection rünnete tõkestamiseks. |
| `TRUST_CLOUDFLARE` | `false` | Cloudflare'i `CF-Connecting-IP` päise usaldamine kiiruspiirangutes (`true`/`false`). |
| `TRUST_PROXY` | `false` (Renderis automaatselt `true`) | Pöördpuhverserveri `X-Forwarded-For` päise usaldamine kiiruspiirangutes. |
| `SESSION_COOKIE_SECURE` | *automaatne Renderis / HTTPS keskkonnas* | Määrab HttpOnly seansiküpsisele `Secure` lipu. |
| `SMTP_HOST` | *puudub* | SMTP serveri aadress parooli taastamise kirjade saatmiseks (puudumisel logitakse link konsooli). |
| `SMTP_PORT` | `587` | SMTP port (587 TLS jaoks, 465 SSL jaoks). |
| `SMTP_USER` | *puudub* | SMTP kasutajanimi / e-post. |
| `SMTP_PASSWORD` | *puudub* | SMTP salasõna / rakenduse parool. |
| `SMTP_FROM` | `SMTP_USER` / `noreply@lugeja.app` | Saatja aadress e-kirjades. |
| `SMTP_TLS` | `true` | Kasutatakse STARTTLS krüpteeringut (`true`/`false`). |
| `SMTP_SSL` | `false` | Kasutatakse otsest SSL ühendust pordil 465 (`true`/`false`). |

### 9.4. Paigaldamine Renderis ja Tursos (Tootmiskeskkond)
1. **Turso andmebaas:**
   * Loo andmebaas: `turso db create lugeja`
   * Hangi URL: `turso db show lugeja --url`
   * Loo autentimistoken: `turso db tokens create lugeja`
2. **Render.com Web Service:**
   * **Build Command:** `pip install -r requirements.txt`
   * **Start Command:** `gunicorn lugeja:app`
   * **Environment Variables:**
     * `TURSO_DATABASE_URL` = `<turso_url>`
     * `TURSO_AUTH_TOKEN` = `<turso_token>`
     * `SECRET_KEY` = `<suvaline_pikk_turvavõti>`
     * `SMTP_HOST` = `smtp.gmail.com`
     * `SMTP_PORT` = `587`
     * `SMTP_USER` = `<sinu_email@gmail.com>`
     * `SMTP_PASSWORD` = `<16_kohaline_rakenduse_parool>`
     * `SMTP_FROM` = `<sinu_email@gmail.com>`
     * `SMTP_TLS` = `true`

---

## 10. Turvalisus ja Töökindlus (Security & Robustness)

Rakenduses on koodiauditi käigus juurutatud mitmetasandiline turva- ja stabiilsusarhitektuur:

### 10.1. Päringute valideerimine ja SSRF kaitse (`parser.is_safe_url`)
* Veebikraapimisel ja RSS-allikate lisamisel valideeritakse URL-i sihtkoht DNS-tasemel enne võrguühenduse loomist.
* **Täielikult blokeeritud:**
  * Privaatsed võrguaadressid (RFC 1918: `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`).
  * Kohalikud tagasisideaadressid (loopback: `127.0.0.1`, `::1`, `localhost`).
  * Link-local ja multisaate aadressid (`169.254.0.0/16`, `224.0.0.0/4`).
  * Pilveteenuste sisemised metainfo otspunktid (`metadata.google.internal`, AWS/GCP `instance-data`).

### 10.2. Mälukaitse ja teenusetõkestusrünnete (DoS) vältimine (`parser.safe_http_get`)
* **Vastuse mahupiirang:** Välisallikate allalaadimisel on kehtestatud range 8 MB ülempiir (`MAX_RESPONSE_BYTES`). Üle 8 MB vastused katkestatakse koheselt, vältides serveri mälu (RAM) ammendumist.
* **Voogedastusega lugemine:** Andmed loetakse 32 KB tükkidena (`stream=True`), hoides mälukasutuse minimaalsena.
* **Ajalõpud:** Rangelt piiratud päringuajalõpp (7 sekundit tavalisel pärimisel, 10 sekundit avastamisel).

### 10.3. Turvaline XML parsimine (XXE kaitse)
* OPML failide importimisel kasutatakse turvalist `defusedxml.ElementTree` parserit, mis kaitseb XML External Entity (XXE), XML Entity Expansion ("Billion Laughs") ja DTD rünnete eest.
* Täiendavalt kontrollitakse enne parsimist faili toorandmetes `<!ENTITY` ja `<!DOCTYPE` deklaratsioone ning faili maksimaalne maht on piiratud 10 MB-ga.

### 10.4. Seansiturvalisus, turvapäised ja krüptograafia
* **HTTP Turvapäised:** Rakenduses on seadistatud range `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` ja `Referrer-Policy: strict-origin-when-cross-origin`.
* **Küpsiste lipud:** `SESSION_COOKIE_HTTPONLY = True` (kaitse XSS rünnakute vastu) ja `SESSION_COOKIE_SAMESITE = 'Lax'` (CSRF leevendus). `SESSION_COOKIE_SECURE` lülitatakse automaatselt sisse Renderi pilvekeskkonnas (`RENDER` keskkonnamuutuja olemasolul) või kui `SESSION_COOKIE_SECURE=true`, samas kui lokaalsel arendusel lubatakse turvalist seansi hoidmist üle HTTP ilma brauseripoolse küpsiste hülgamiseta.
* **Paroolide räsimine ja poliitika:** Kasutatakse standardset `werkzeug.security` (PBKDF2/scrypt) soolaga räsimist minimaalse pikkusega 8 tähemärki.
* **Seansside tühistamine (Session Revocation):** Parooli muutmisel valideeritakse igal päringul kasutaja parooli räsi versioon (`pwd_version`), muutes kõik varasemad seansid teistes seadmetes koheselt kehtetuks.
* **Püsiv turvavõti mitme töötajaga serveris:** Kui `SECRET_KEY` pole määratud, salvestatakse genereeritud võti faili `.secret_key`, tagades mitme Gunicorni töölõime vahel seansside stabiilse säilimise.

### 10.5. Salvestatud XSS ja Host Header Injection tõkestamine
* **URL-ide range puhastamine (Sanitization):** Kõik RSS-voogudest ja kraapimisest hangitud artiklite ning piltide lingid valideeritakse nii backendis (`parser.py`) kui ka frontendis (`sanitizeUrl` ja `sanitizeImageUrl`), lubades ainult `http://` ja `https://` protokolle ning blokeerides `javascript:` ja teised potentsiaalselt ohtlikud skeemid.
* **Usaldusväärne baas-URL (Host Header Injection kaitse):** Parooli taastamislingid genereeritakse turvaliselt funktsiooniga `get_trusted_base_url()`, mis eelistab keskkonnamuutujat `APP_URL` ja valideerib päringu hosti lubatud domeenide loendi vastu.
* **Päringute kiirusepiirang (Rate Limiting):** Sisselogimisel, registreerimisel ja parooli taastamisel rakendatakse IP-põhist kiirusepiirangut (5–10 katset minutis), hoides ära jõuründeid ja meilisüsteemi ülekoormamist.

### 10.6. Andmebaasi terviklikkus ja rünnete ennetus
* **Aatomilised transaktsioonid Turso pilves:** `TursoHttpClient.execute_transaction()` koondab mitmeosalised tehingud (nt konto kustutamine) ühte aatomilisse `BEGIN ... COMMIT` torujuhtmesse, tagades andmete terviklikkuse võrguhäirete korral.
* **Parameetriseeritud päringud:** Kõik SQL päringud (nii kohalikus SQLite-is kui ka Turso Pipeline API-s) kasutavad parameetreid (`?`), välistades SQL-süstimise.
* **Andmebaasivigade maskeerimine:** 500 veavastustes logitakse tehnilised vead turvaliselt serveripoolsesse logisse, kuvades kliendile üldise ja turvalise teate ilma andmebaasistruktuuri lekitamata.
* **Päringumahtude piiramine:** Mass-loetuks märkimise otspunktis (`/api/articles/read-batch`) valideeritakse ID-d rangelt täisarvudeks ning piiratakse päring korraga kuni 500 ID-ga, vältides SQLite muutujate ülempiiri (`SQLITE_MAX_VARIABLE_NUMBER`) ületamist.
* **SQLite WAL režiim:** Lokaalne režiim kasutab Write-Ahead Loggingut ja välisvõtmete kontrolle (`PRAGMA foreign_keys = ON`), tagades andmete terviklikkuse kaskaadkustutamisel.

### 10.7. Parooli taastamise turvalisus (Password Recovery)
* **Kasutajate loetlemise (User Enumeration) vältimine:** Otspunkt `/api/auth/forgot-password` tagastab alati identse üldise eduteate sõltumata sellest, kas kasutajanimi või e-post eksisteerib või kas kontol on e-posti aadress määratud.
* **Tokeni räsimine andmebaasis:** Taastamislinkides kasutatavat 32-baidist turvalist koodi (`secrets.token_urlsafe(32)`) ei salvestata andmebaasis kunagi lihttekstina, vaid ainult SHA-256 räsi kujul (`token_hash`), kaitstes kasutajaid andmebaasi lekke korral.
* **Ajaliselt piiratud kehtivus ja ühekordne kasutus:** Taastamislink aegub automaatselt 1 tunni möödumisel ning märgitakse pärast edukat paroolivahetust koheselt kasutatuks (`used_at = CURRENT_TIMESTAMP`), välistades korduskasutuse rünnakud (*replay attack*).
* **SMTP arenduse fallback:** Kui keskkonnamuutujat `SMTP_HOST` pole seadistatud, prinditakse taastamislink selgelt serveri konsooli/terminali, vältides e-kirja saatmise tõrkeid kohalikus arenduses.

