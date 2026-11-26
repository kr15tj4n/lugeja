# Lugeja

MCP-keskne uudisteteenus (*headless news feed engine*) koos Material Design 3 haldusliidesega (*Control Plane*) RSS/Atom/JSON voogude ja veebiuudiste kogumiseks, filtreerimiseks ning AI agentidele vahendamiseks.

---

## Põhiomadused

- **MCP-keskne uudistemootor**: Standardne Streamable HTTP Model Context Protocol (MCP) JSON-RPC 2.0 server (19 spetsialiseeritud tööriista, sh teemade klastrid, lehitsemine, allikapõhine tasakaalustus, ressursimallid, promptid ja OAuth 2.1 tugi).
- **Agentide isehaldav võimekus**: AI agendid (Gemini, Claude, Cursor, Antigravity) saavad uudiste lugemise, klasterdamise ja analüüsi kõrval ise hallata ja redigeerida allikaid ning märksõnafiltreid.
- **Material Design 3 Control Plane (PWA)**: Mobiilisõbralik tume smaragdroheline halduslaud allikate, siltide, kokkuvolditava "Loe hiljem" nimekirja, MCP võtmete ja diagnostika jälgimiseks nii arvutis kui ka telefonis.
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
