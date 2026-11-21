# Lugeja

Kiire, kaasaegne ja minimalistlik tumeda teemaga veebirakendus ning Progressive Web App (PWA) RSS-voogude ja veebiuudiste lugemiseks mitmele kasutajale.

---

## Põhiomadused

- **Universaalne uudiste tugi**: Standardne RSS/Atom voogude tugi ja automaatne veebikraapimine lehtedelt, millel voog puudub.
- **Material You (M3) tume teema**: Kiire ja sujuv smaragdroheline M3 tonaalne kujundus töölauale ja mobiilile.
- **PWA ja võrguühenduseta režiim**: Paigaldatav iseseisva rakendusena töölauale ja mobiili avaekraanile koos võrguühenduseta vahemäluga.
- **Mitme kasutaja tugi**: Turvaline sessioonihaldus, parooli taastamine ja administraatori roll.
- **Pealkirjade filter**: Soovimatute teemade ja märksõnade automaatne peitmine uudisvoost.
- **"Loe kohe", "Loe hiljem" ja allikad**: Kiire ligipääs lugemata ja salvestatud lugudele koos loenduritega, teemapõhised kategooriad ja allikapõhine haldus.
- **OPML 2.0 import ja eksport**: Lihtne tellimuste varundamine ja üleviimine teistest uudiselugejatest.
- **AI ja MCP tugi**: Sisseehitatud pilvepõhine Model Context Protocol (Streamable HTTP) server koos OAuth 2.1 toega tehisintellekti agentidele (Google Gemini, Claude, Cursor, Antigravity) uudiste lugemiseks, analüüsiks ja "Loe hiljem" nimekirja halduseks.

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

## Tehniline dokumentatsioon ja arhitektuur

Põhjalik arhitektuuri spetsifikatsioon, andmebaasi skeem, REST API otspunktid, pilvepaigalduse juhend (Render, Railway, Turso) ning juhised tehisintellekti agentidele asuvad failis:

👉 **[AGENTS.md](AGENTS.md)**
