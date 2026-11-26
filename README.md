# Lugeja

MCP-keskne uudisteteenus (*headless news feed engine*) koos Material Design 3 haldusliidesega (*Control Plane*) RSS/Atom/JSON voogude ja veebiuudiste kogumiseks, filtreerimiseks ning AI agentidele vahendamiseks.

---

## Põhiomadused

- **MCP-keskne uudistemootor**: Standardne Streamable HTTP Model Context Protocol (MCP) JSON-RPC 2.0 server (19 spetsialiseeritud tööriista, sh teemade klastrid, lehitsemine, allikapõhine tasakaalustus, ressursimallid, promptid ja OAuth 2.1 tugi).
- **Agentide isehaldav võimekus**: AI agendid (Gemini, Claude, Cursor, Antigravity) saavad uudiste lugemise, klasterdamise ja analüüsi kõrval ise hallata ja redigeerida allikaid ning märksõnafiltreid.
- **Material Design 3 Control Plane (PWA)**: Mobiilisõbralik tume smaragdroheline halduslaud allikate, siltide, kokkuvolditava "Loe hiljem" nimekirja, MCP võtmete, diagnostika ning administraatorile mõeldud registreeritud kontode ülevaate jälgimiseks nii arvutis kui ka telefonis.
- **Dünaamilised sildid (tags)**: Paindlik mitme sildiga allikate rühmitamine ja filtreerimine jäikade kategooriate asemel.
- **Kahetasandiline märksõnafilter**: Ebasoovitavate uudiste peitmine Unicode-toega reeglitega koos musta nimekirja impordi ja ekspordiga (.txt / .json).
- **Universaalne uudiste tugi**: Standardne RSS/Atom ja JSON-voogude tugi (sh Reddit .json ja JSON Feed v1/v1.1), automaatne veebikraapimine ning nutikas hoiatus koos voo soovitusega dünaamiliste lehtede puhul.
- **OPML 2.0 import ja eksport**: Tellimuste ja siltide sujuv varundamine ning üleviimine teistest uudiselugejatest.
- **Mitme kasutaja ja hübriidandmebaas**: Lokaalne SQLite (WAL) ja pilvepõhine Turso (libSQL HTTP Pipeline v2) ühenduste basseiniga.

---

## AI Kliendiga Ühendamine (MCP Konfiguratsioon)

Lugeja pakub kaasaegset Streamable HTTP MCP liidest, mis toetab nii Bearer tokeniga autentimist kui ka standardset OAuth 2.1 (PKCE) autoriseerimisvoogu.

Oma unikaalse ligipääsuvõtme leiad Lugeja veebiliidese sektsioonist **MCP Seadistuskeskus** (nupp *Kopeeri API võti*).

### Claude Desktop, Cursor, Antigravity ja Windsurf

Lisa oma AI kliendi konfiguratsioonifaili (nt Claude Desktopi `claude_desktop_config.json` või Cursori `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "lugeja": {
      "url": "https://sinu-lugeja-domeen.up.railway.app/mcp",
      "headers": {
        "Authorization": "Bearer lugeja_mcp_sinu_unikaalne_token"
      }
    }
  }
}
```

> **Märkus:** Kui testid kohalikult, on URL-iks `http://localhost:5000/mcp`.

### Google Gemini ja veebipõhised OAuth kliendid

Google Gemini ja teised brauseripõhised MCP kliendid toetavad automaatset OAuth 2.1 autoriseerimist:
1. Sisesta Gemini MCP seadistusse oma Lugeja serveri aadress: `https://sinu-lugeja-domeen.up.railway.app/mcp`.
2. Klient avastab automaatselt volitusotspunktid läbi `/.well-known/oauth-authorization-server`.
3. Kinnita Lugeja turvalises sisselogimisaknas AI ligipääs oma uudistevoole.

---

## Kuidas AI Kliendiga Lugejat Kasutada (Näited ja Promptid)

Lugeja MCP server annab AI agentidele 19 spetsialiseeritud tööriista, reaalajas ressursid ja valmispromptid. Siin on levinumad kasutusstsenaariumid:

### 1. Hommikune uudiste ülevaade ja teemade klasterdamine

AI agent suudab korraga haarata kümneid uudiseid, grupeerida mitme väljaande sama sündmuse kajastused ühtseks plokiks ning koostada kompaktse kokkuvõtte.

**Prompti näide:**
> *"Koosta mulle tänahommikune tehnoloogiauudiste ülevaade. Vali viimase 24 tunni olulisemad lood, grupeeri samateemalised kajastused kokku ja tee lühikokkuvõtted. Lõpus küsi, kas soovin need artiklid loetuks märkida."*

*Kuidas agent seda lahendab:*
- Kutsub välja `get_unread_news(tag="tehnoloogia", hours_ago=24, cluster_topics=True, limit=50)`.
- Loeb vajadusel huvipakkuvate lugude süvasisu tööriistaga `read_article_fulltext(article_id=...)`.
- Kasutaja nõusolekul märgib uudised loetuks tööriistaga `mark_all_as_read(tag="tehnoloogia", older_than_hours=24)`.

---

### 2. Uudistevoo müra analüüs ja märksõnafiltrite lisamine

Lugeja kahetasandiline Unicode-kindel filter peidab soovimatud teemad juba serveri ja andmebaasi tasemel. Agent saab aidata voogu puhtana hoida.

**Prompti näide:**
> *"Vaata läbi mu viimased 50 lugemata uudist ja otsi kollast meediat, klikisööta või tühiteemasid. Too välja leitud müramustrid ning paku 3–5 konkreetset märksõna, mida tasuks lisada musta nimekirja. Küsi enne kinnitust."*

*Kuidas agent seda lahendab:*
- Kutsub välja `get_unread_news(limit=50)`.
- Analüüsib pealkirju ja teeb ettepaneku: nt `["selgeltnägija", "kõmufotod", "horoskoop"]`.
- Pärast kasutaja heakskiitu lisab reeglid tööriistaga `add_keyword_filters(keywords=["selgeltnägija", "kõmufotod", "horoskoop"])`.

---

### 3. Uute allikate eelvaade, lisamine ja sildistamine

Agent saab kontrollida ja tellida uusi uudisvooge ilma, et peaksid veebiaadresse käsitsi brauseris uurima.

**Prompti näide:**
> *"Kontrolli veebiaadressi https://feeds.feedburner.com/oreilly/radar/atom. Kui see on toimiv voog, lisa see minu allikate hulka ja pane sellele sildid 'tehnoloogia, ai'."*

*Kuidas agent seda lahendab:*
- Testib aadressi tööriistaga `preview_source(url="...")`, veendudes, et lehelt leitakse artikleid ega tegu pole kliendipoolse tühja SPA-kestaga.
- Lisab allika tööriistaga `add_source(url="...", tags="tehnoloogia, ai")`.
- Vajadusel kohandab olemasolevaid silte tööriistaga `update_source(source_id=..., tags="...")`.

---

### 4. Teemapõhine süvaanalüüs ja mitme allika võrdlus

**Prompti näide:**
> *"Otsi minu tellitud allikatest uudiseid teemal 'Eesti majandus' ning loe nendest täistekstid. Koosta objektiivne analüüs: millistes faktides erinevad väljaanded (ERR, Äripäev, Postimees) nõustuvad, kus esineb vastuolusid ning millised on erinevad toonid ja rõhuasetused."*

*Kuidas agent seda lahendab:*
- Otsib artikleid tööriistaga `search_news(query="Eesti majandus", format="json")`.
- Hangib täispika sisu tööriistaga `read_article_fulltext(article_id=..., max_chars=5000)`.
- Koostab struktureeritud võrdluse.

---

### 5. Süsteemi tervise ja mittetöötavate voogude kontroll

**Prompti näide:**
> *"Kontrolli minu Lugeja konto ja uudisvoogude tervist. Vaata, kas mõni voog on katki või tühi."*

*Kuidas agent seda lahendab:*
- Kutsub välja `get_system_status()`.
- Raporteerib allikate koguarvu, lugemata uudised, andmebaasi mootori ja toob esile vood, kus artiklite arv on 0 või mida pole pikka aega uuendatud.

---

## MCP Tööriistade Teatmik ja Kasutusnäited (19 Tööriista)

Lugeja pakub 19 spetsialiseeritud Model Context Protocol (MCP) tööriista uudiste tarbimiseks, analüüsiks ja täielikuks autonoomseks haldamiseks. Kõik tööriistad sisaldavad ametlikke käitumisvihjeid (`readOnlyHint`, `destructiveHint`, `idempotentHint`), mis võimaldavad AI klientidel ohutuid päringuid käivitada automaatselt ilma liigsete kinnitusakendeta.

### 1. Uudiste Lugemine, Otsing ja Analüüs

#### `get_unread_news`
Pärib kasutaja tellitud allikatest lugemata uudiseid. Toetab lehitsemist (`offset`), allikapõhist tasakaalustamist (`limit_per_source`), ajafiltrit (`hours_ago`), sildifiltrit (`tag`), masinloetavat JSON-režiimi ning samateemaliste uudiste klasterdamist (`cluster_topics`). Märksõnafiltrid rakenduvad automaatselt.
* **Parameetrid:**
  - `limit` *(int, valikuline, vaikimisi 30, max 200)*: Tagastatavate artiklite arv.
  - `offset` *(int, valikuline, vaikimisi 0)*: Vahelejäetavate artiklite arv lehitsemiseks.
  - `limit_per_source` *(int, valikuline)*: Maksimaalne artiklite arv ühe allika kohta (väldib ühe aktiivse allika domineerimist).
  - `hours_ago` *(int, valikuline)*: Ainult viimase N tunni uudised (nt 12, 24, 48).
  - `tag` *(string, valikuline)*: Allika sildi filter (nt `"tehnoloogia"`).
  - `source_id` *(int, valikuline)*: Konkreetse uudisallika ID.
  - `format` *(string, valikuline)*: `"markdown"` (vaikimisi) või `"json"`.
  - `cluster_topics` *(bool, valikuline, vaikimisi false)*: Grupeerib mitme väljaande sama sündmuse kajastused ühte plokki.
* **MCP kutse näide:**
  ```json
  {
    "tag": "tehnoloogia",
    "hours_ago": 24,
    "limit_per_source": 5,
    "cluster_topics": true,
    "limit": 30
  }
  ```
* **Kasutaja prompt:** *"Too mulle viimase ööpäeva tehnoloogiauudised, grupeeri samateemalised lood ja võta igast väljaandest max 5 lugu."*

#### `search_news`
Otsib artikleid pealkirja või allika nime järgi üle kogu andmebaasi. Märksõnafiltrid rakenduvad automaatselt.
* **Parameetrid:**
  - `query` *(string, kohustuslik)*: Otsingusõna või fraas.
  - `limit` *(int, valikuline, vaikimisi 10, max 30)*: Maksimaalne tulemuste arv.
  - `unread_only` *(bool, valikuline, vaikimisi false)*: Otsib ainult lugemata uudiste hulgast.
  - `format` *(string, valikuline)*: `"markdown"` (vaikimisi) või `"json"`.
* **MCP kutse näide:**
  ```json
  {
    "query": "tehisintellekt",
    "unread_only": true,
    "limit": 10
  }
  ```
* **Kasutaja prompt:** *"Otsi minu lugemata artiklitest, mida on kirjutatud teemal 'tehisintellekt'."*

#### `read_article_fulltext`
Tõmbab turvaliselt veebist artikli puhta täisteksti (eemaldades reklaamid, küpsisebännerid ja navigatsiooni) süvaanalüüsiks või kokkuvõtte tegemiseks (koos 15-minutilise serveripoolse vahemäluga).
* **Parameetrid:**
  - `article_id` *(int, valikuline)*: Artikli ID Lugeja andmebaasis.
  - `url` *(string, valikuline)*: Artikli otselink (kui `article_id` puudub).
  - `max_chars` *(int, valikuline, vaikimisi 8000, 0 = piiramatu)*: Tähemärkide ülempiir kontekstiakna säästmiseks.
  - `lead_only` *(bool, valikuline, vaikimisi false)*: Tagastab kiireks ülevaateks vaid artikli juhtlõigu.
* **MCP kutse näide:**
  ```json
  {
    "article_id": 412,
    "max_chars": 5000
  }
  ```
* **Kasutaja prompt:** *"Loe artikli ID 412 täistekst ja too välja peamised faktid."*

#### `refresh_feeds`
Käivitab kõigi tellitud uudisvoogude sünkroonimise ja kraapimise taustalõimes.
* **Parameetrid:** Puuduvad (`{}`).
* **MCP kutse näide:**
  ```json
  {}
  ```
* **Kasutaja prompt:** *"Uuenda mu uudisvooge kohe, et näha värskeimaid uudiseid."*

---

### 2. Lugemisolek ja "Loe Hiljem" Nimekiri

#### `mark_as_read`
Märgib loetuks konkreetsed artiklid nende ID-de järgi.
* **Parameetrid:**
  - `article_ids` *(massiiv täisarvudest, kohustuslik)*: Loetuks märgitavate artiklite ID-de nimekiri.
* **MCP kutse näide:**
  ```json
  {
    "article_ids": [101, 102, 105]
  }
  ```
* **Kasutaja prompt:** *"Märgi artiklid 101, 102 ja 105 loetuks."*

#### `mark_all_as_read`
Märgib korraga loetuks kas kõik või valitud kriteeriumitele (sildi, allika või vanuse järgi) vastavad lugemata artiklid.
* **Parameetrid:**
  - `tag` *(string, valikuline)*: Märgib loetuks vaid kindla sildiga allikate uudised (nt `"tehnoloogia"`).
  - `source_id` *(int, valikuline)*: Märgib loetuks konkreetse allika uudised.
  - `older_than_hours` *(int, valikuline)*: Märgib loetuks vaid artiklid, mis on vanemad kui N tundi (nt 24 või 48).
* **MCP kutse näide:**
  ```json
  {
    "tag": "uudised",
    "older_than_hours": 24
  }
  ```
* **Kasutaja prompt:** *"Märgi loetuks kõik 'uudised' sildiga artiklid, mis on vanemad kui 24 tundi."*

#### `get_read_later`
Tagastab artiklid, mis kasutaja on salvestanud "Loe hiljem" nimekirja. Need artiklid säilivad andmebaasis püsivalt ega allu perioodilisele kärpimisele.
* **Parameetrid:**
  - `limit` *(int, valikuline, vaikimisi 20, max 50)*: Tagastatavate artiklite arv.
* **MCP kutse näide:**
  ```json
  {
    "limit": 20
  }
  ```
* **Kasutaja prompt:** *"Millised artiklid mul 'Loe hiljem' nimekirjas ootavad?"*

#### `save_read_later`
Salvestab artikli "Loe hiljem" nimekirja, tagades selle püsiva säilimise andmebaasis.
* **Parameetrid:**
  - `article_id` *(int, kohustuslik)*: Salvestatava artikli ID.
* **MCP kutse näide:**
  ```json
  {
    "article_id": 412
  }
  ```
* **Kasutaja prompt:** *"Salvesta artikkel ID-ga 412 hilisemaks lugemiseks."*

#### `remove_read_later`
Eemaldab artikli "Loe hiljem" nimekirjast ja kustutab selle andmebaasist lõplikult (salvestades URL-i 30-päevasesse `deleted_articles` filtrisse, et RSS seda tagasi ei tõmbaks).
* **Parameetrid:**
  - `article_id` *(int, valikuline)*: Eemaldatava artikli ID.
  - `article_ids` *(massiiv täisarvudest, valikuline)*: Mitme artikli ID-d korraga eemaldamiseks.
* **MCP kutse näide:**
  ```json
  {
    "article_id": 412
  }
  ```
* **Kasutaja prompt:** *"Eemalda artikkel ID 412 'Loe hiljem' nimekirjast."*

---

### 3. Uudisallikate Autonoomne Haldus ja Eelvaade

#### `list_sources`
Tagastab tellitud uudisallikate loendi koos nende ID-de, siltide, viimase uuenduse aja ja lugemata uudiste arvuga.
* **Parameetrid:**
  - `tag` *(string, valikuline)*: Filtreerib kindla sildiga allikaid (nt `"tehnoloogia"`).
* **MCP kutse näide:**
  ```json
  {
    "tag": "tehnoloogia"
  }
  ```
* **Kasutaja prompt:** *"Näita minu tellitud tehnoloogiaallikaid ja nende lugemata uudiste arvu."*

#### `preview_source`
Testib ja eelvaatab veebilehte või uudisvoogu enne selle tellimist ilma andmebaasi salvestamata. Tuvastab voo tüübi (RSS/Atom, Reddit `.json`, JSON Feed v1, HTML kraapimine), näitab leitud artiklite arvu ja näidispealkirju. Kui leht on tühi SPA kest, pakub automaatselt töötavat RSS-soovitust.
* **Parameetrid:**
  - `url` *(string, kohustuslik)*: Testitava lehe või voo veebiaadress.
* **MCP kutse näide:**
  ```json
  {
    "url": "https://feeds.feedburner.com/oreilly/radar/atom"
  }
  ```
* **Kasutaja prompt:** *"Kontrolli, kas aadressil https://feeds.feedburner.com/oreilly/radar/atom on toimiv uudisvoog."*

#### `add_source`
Tellib kasutajale uue uudisallika (RSS/Atom voo, JSON-voo või HTML lehe), määrab sildid ja käivitab selle esmase sünkroonimise.
* **Parameetrid:**
  - `url` *(string, kohustuslik)*: Uudisvoo või veebilehe veebiaadress.
  - `name` *(string, valikuline)*: Allika nimi (kui puudub, tuvastatakse automaatselt lehelt).
  - `tags` *(string, valikuline)*: Komaga eraldatud sildid (nt `"tehnoloogia, ai, uudised"`).
  - `force` *(bool, valikuline, vaikimisi false)*: Sunnib allika salvestama ka siis, kui esmasel kraapimisel artikleid ei leitud.
* **MCP kutse näide:**
  ```json
  {
    "url": "https://www.reddit.com/r/Eesti/.json",
    "name": "Reddit Eesti",
    "tags": "eesti, arutelu"
  }
  ```
* **Kasutaja prompt:** *"Lisa minu allikate hulka Reddit Eesti voog aadressilt https://www.reddit.com/r/Eesti/.json siltidega 'eesti, arutelu'."*

#### `update_source`
Muudab olemasoleva allika nime, silte või veebiaadressi ilma allikat kustutamata ja artiklite ajalugu kaotamata.
* **Parameetrid:**
  - `source_id` *(int, kohustuslik)*: Muudetava allika ID.
  - `name` *(string, valikuline)*: Uus allika nimi.
  - `tags` *(string, valikuline)*: Uued sildid komadega eraldatult (nt `"tehnoloogia, dev"`).
  - `url` *(string, valikuline)*: Uus voo aadress.
* **MCP kutse näide:**
  ```json
  {
    "source_id": 5,
    "tags": "tehnoloogia, ai, programmeerimine"
  }
  ```
* **Kasutaja prompt:** *"Uuenda allika ID 5 silte, uued sildid olgu 'tehnoloogia, ai, programmeerimine'."*

#### `remove_source`
Kustutab uudisallika ja kõik sellega seotud artiklid kasutaja profiilist.
* **Parameetrid:**
  - `source_id` *(int, kohustuslik)*: Kustutatava allika ID.
* **MCP kutse näide:**
  ```json
  {
    "source_id": 12
  }
  ```
* **Kasutaja prompt:** *"Kustuta uudisallikas ID-ga 12 minu tellimuste nimekirjast."*

---

### 4. Pealkirjade Märksõnafiltrid (Must Nimekiri)

#### `list_keyword_filters`
Tagastab kasutaja aktiivsed märksõnafiltrid koos ID-de ja lisamise ajatemplitega.
* **Parameetrid:** Puuduvad (`{}`).
* **MCP kutse näide:**
  ```json
  {}
  ```
* **Kasutaja prompt:** *"Näita minu aktiivset märksõnade musta nimekirja."*

#### `add_keyword_filter`
Lisab ühe ignoreeritava märksõna või fraasi musta nimekirja. Filter on tõstutundetu ja Unicode-kindel (toetab täpitähti `ä, ö, ü, õ`).
* **Parameetrid:**
  - `keyword` *(string, kohustuslik)*: Ignoreeritav märksõna (kuni 80 tähemärki).
* **MCP kutse näide:**
  ```json
  {
    "keyword": "horoskoop"
  }
  ```
* **Kasutaja prompt:** *"Lisa sõna 'horoskoop' minu musta nimekirja."*

#### `add_keyword_filters`
Lisab korraga mitu ignoreeritavat märksõna musta nimekirja (nt uudistevoo müra analüüsi järel).
* **Parameetrid:**
  - `keywords` *(massiiv stringidest, kohustuslik)*: Lisatavate märksõnade nimekiri.
* **MCP kutse näide:**
  ```json
  {
    "keywords": ["kõmufotod", "selgeltnägija", "kollane meedia"]
  }
  ```
* **Kasutaja prompt:** *"Lisa musta nimekirja korraga märksõnad 'kõmufotod', 'selgeltnägija' ja 'kollane meedia'."*

#### `remove_keyword_filter`
Eemaldab märksõnafiltri mustast nimekirjast kas filtri ID või märksõna teksti järgi.
* **Parameetrid:**
  - `filter_id` *(int, valikuline)*: Kustutatava filtri ID.
  - `keyword` *(string, valikuline)*: Kustutatav märksõna tekstina (kui `filter_id` pole teada).
* **MCP kutse näide:**
  ```json
  {
    "keyword": "horoskoop"
  }
  ```
* **Kasutaja prompt:** *"Eemalda märksõna 'horoskoop' mustast nimekirjast."*

---

### 5. Süsteemi Tervis ja Diagnostika

#### `get_system_status`
Tagastab süsteemi ja tellitud allikate tervisekontrolli ülevaate: tellimuste koguarv, lugemata uudised, "Loe hiljem" maht, viimase sünkroonimise aeg, aktiivne andmebaasimootor (Turso või SQLite WAL) ning mittetöötavad/tühjad uudisallikad.
* **Parameetrid:** Puuduvad (`{}`).
* **MCP kutse näide:**
  ```json
  {}
  ```
* **Kasutaja prompt:** *"Kontrolli süsteemi tervist ja raporteeri, kas mõni uudisvoog on katki või tühi."*

---

## Ressursside ja Valmispromptide Kasutamine

Kui sinu AI klient toetab MCP ressursse ja prompte (nt Cursor ja Claude):

### Reaalajas Ressursid (`@` viited)
- `@lugeja://feed/unread` — viimased lugemata uudised otse vestluse konteksti.
- `@lugeja://tags/tehnoloogia/unread` — kindla sildiga uudisvoog.
- `@lugeja://sources` — tellitud uudisallikate nimekiri koos siltidega.
- `@lugeja://status` — süsteemi diagnostika ja allikate tervis.

### Sisseehitatud MCP Promptid
- `/daily_briefing` — hommikune uudiste analüüs ja kokkuvõte.
- `/topic_digest` — süvaanalüüs konkreetsel märksõnal.
- `/clean_feed_inbox` — müra analüüs ja uute musta nimekirja filtrite leidmine.
- `/curate_tags` — allikate sildistussüsteemi korrastamine.
- `/fact_check_digest` — ühe uudissündmuse kajastuste fakti- ja toonivõrdlus.

---

## Tehniline Dokumentatsioon ja Arhitektuur

Täielik arhitektuuri spetsifikatsioon, andmemudelid, REST API otspunktid, kõigi 19 MCP tööriista skeemid, Turso pilveühenduse üksikasjad ja juhised arendajatele asuvad failis:

👉 **[AGENTS.md](AGENTS.md)**
