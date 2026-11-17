# Lugeja

Kiire, kaasaegne ja minimalistlik tumeda teemaga veebirakendus ning Progressive Web App (PWA) RSS-voogude ja veebiuudiste lugemiseks mitmele kasutajale.

---

## Põhiomadused

- **Universaalne uudiste tugi**: Standardne RSS/Atom voogude tugi ja automaatne veebikraapimine lehtedelt, millel voog puudub.
- **Material You (M3) tume teema**: Kiire ja sujuv smaragdroheline M3 tonaalne kujundus töölauale ja mobiilile.
- **PWA ja võrguühenduseta režiim**: Paigaldatav iseseisva rakendusena töölauale ja mobiili avaekraanile koos võrguühenduseta vahemäluga.
- **Mitme kasutaja tugi ja statistika**: Turvaline sessioonihaldus, administraatori roll ning eluaegne lugemisstatistika.
- **Pealkirjade filter**: Soovimatute teemade ja märksõnade automaatne peitmine uudisvoost.
- **"Loe hiljem" ja kategooriad**: Teemapõhised kategooriad ja püsivad järjehoidjad.
- **OPML 2.0 import ja eksport**: Lihtne tellimuste varundamine ja üleviimine teistest uudiselugejatest.
- **Model Context Protocol (MCP)**: Sisseehitatud võrgupõhine MCP server (HTTP/SSE) tehisintellekti assistentidele (Claude Desktop, Cursor, Antigravity).

---

## Kiirkäivitus (Quickstart)

```bash
# Klooni repositoorium ja seadista virtuaalkeskkond
git clone https://github.com/kr15tj4n/Lugeja.git
cd Lugeja
python3 -m venv .venv
source .venv/bin/activate

# Paigalda sõltuvused ja käivita rakendus
pip install -r requirements.txt
python3 lugeja.py
```

Ava veebilehitsejas [http://localhost:5000](http://localhost:5000). Esimene registreeritud kasutaja saab administraatori staatuse.

---

## MCP Serveri seadistus (Claude Desktop, Cursor, Claude Code)

```json
{
  "mcpServers": {
    "lugeja": {
      "type": "http",
      "url": "https://lugeja.onrender.com/mcp"
    }
  }
}
```

---

## Tehniline dokumentatsioon ja arhitektuur

Põhjalik arhitektuuri spetsifikatsioon, andmebaasi skeem, REST ja MCP API otspunktid, pilvepaigalduse juhend (Render + Turso) ning juhised tehisintellekti agentidele asuvad failis:

👉 **[AGENTS.md](AGENTS.md)**
