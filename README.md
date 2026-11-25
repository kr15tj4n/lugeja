# Lugeja

Kiire, minimalistlik ja kaasaegne MCP-keskne uudisteteenus (*headless news feed engine*) koos Material Design 3 haldusliidesega (*Control Plane*) RSS/Atom/JSON voogude ja veebiuudiste kogumiseks, filtreerimiseks ning AI agentidele vahendamiseks.

---

## Põhiomadused

- **MCP-keskne uudistemootor**: Standardne Streamable HTTP Model Context Protocol (MCP) JSON-RPC 2.0 server (15 tööriista, sh lehitsemine ja allikapõhine tasakaalustus, ressursid, promptid ja OAuth 2.1 tugi).
- **Agentide isehaldav võimekus**: AI agendid (Gemini, Claude, Cursor, Antigravity) saavad uudiste lugemise ja analüüsi kõrval ise hallata allikaid ja märksõnafiltreid.
- **Material Design 3 Control Plane (PWA)**: Mobiilisõbralik tume smaragdroheline halduslaud allikate, siltide, kokkuvolditava "Loe hiljem" nimekirja, MCP võtmete ja diagnostika jälgimiseks nii arvutis kui ka telefonis.
- **Dünaamilised sildid (tags)**: Paindlik mitme sildiga allikate rühmitamine ja filtreerimine jäikade kategooriate asemel.
- **Kahetasandiline märksõnafilter**: Ebasoovitavate uudiste peitmine Unicode-toega reeglitega koos musta nimekirja impordi ja ekspordiga (.txt / .json).
- **Universaalne uudiste tugi**: Standardne RSS/Atom ja JSON-voogude tugi (sh Reddit .json ja JSON Feed v1/v1.1), automaatne veebikraapimine ning nutikas hoiatus koos voo soovitusega dünaamiliste lehtede puhul.
- **OPML 2.0 import ja eksport**: Tellimuste ja siltide sujuv varundamine ning üleviimine teistest uudiselugejatest.
- **Mitme kasutaja ja hübriidandmebaas**: Lokaalne SQLite (WAL) ja pilvepõhine Turso (libSQL HTTP Pipeline v2) ühenduste basseiniga.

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

Põhjalik arhitektuuri spetsifikatsioon, andmebaasi skeem, REST API otspunktid, MCP tööriistade nimekiri, pilvepaigalduse juhend (Render, Railway, Turso) ning juhised tehisintellekti agentidele asuvad failis:

👉 **[AGENTS.md](AGENTS.md)**
