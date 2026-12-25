# Pripojené služby

K Redimo Domov sa dá pripojiť ďalší server alebo zariadenie v domácej sieti, napríklad televízna služba. Dom potom vie, čo robí,
smie ju ovládať a povie vám, keď vás na niečo upozorní. Rozhranie je otvorené, službu môže napísať ktokoľvek.

Prvá časť je pre domácnosť, zvyšok pre autora služby. Vzor, ktorý sa dá spustiť aj skopírovať, je
[skusky/sluzba_vzor.py](../skusky/sluzba_vzor.py).

**Stav:** rozhranie je napísané a odskúšané so vzorovou službou v testoch. Krok `17-sluzby`, ktorý ho pripraví, prešiel na virtuálnom
počítači s Proxmoxom. Žiadna služba sa cez neho v skutočnom Home Assistante ešte nepripojila, ani vzorová, ani od iného autora.

## Pre domácnosť

### Pripojenie
1. Na službe otvorte pripojenie k Redimo Domov. Ukáže adresu a kód s 12 znakmi.
2. Vo svojom termináli na počítači domácnosti spustite `bin/domov sluzba pridaj <adresa>`. Agent to za vás urobiť nemôže.
3. Prečítajte si, čo služba vie, a pri každej veci, ktorú chce o dome vedieť, rozhodnite, či smie. Potom opíšte kód.
4. Správca domácnosti pripojenie do piatich minút potvrdí vo svojom telefóne.

`bin/domov sluzba stav` ukáže pripojené služby a čo smú vedieť. `bin/domov sluzba odober <meno>` službu odpojí a dom zabudne jej kľúč.

### Čo služba smie
- **O dome vie len to, čo ste jej dovolili:** či zvoní budík, či je tichý režim, či znie poplach a či asistentka práve hovorí. Vždy len
  áno alebo nie. Mená, miestnosti, zariadenia ani rozhovory sa nedozvie.
- **Dom nikdy neovláda.** Nemá doň prístup, ozýva sa jej dom.
- Povel jej môže dať ten, kto smie ovládať dom. Ak službu v Home Assistante zaradíte do izby, smie to aj člen s právom len na tú izbu. Účet
  v Home Assistante, ktorý nie je členom domácnosti, jej skripty nespustí.
- Citlivý povel, napríklad mazanie, vždy čaká na potvrdenie v telefóne. Platí to aj vtedy, keď ho služba za citlivý neoznačila, ale jeho
  meno hovorí o dverách, bráne, alarme, vode či kotle.
- Upozornenie príde správcom do telefónu a začína sa názvom služby. Znenie viet ste videli pri pripojení a služba ho sama nezmení.

### Keď sa niečo pokazí
- **Služba sa neozýva:** dom funguje ďalej, napíše vám to raz a službu hľadá sám, aj keď dostala inú adresu. Po hodine bez výpadku by o
  ďalšom zase napísal.
- **Hlási sa iný kľúč:** dom takému zariadeniu nič neposiela a napíše vám to. Ak ste službu vymenili alebo preinštalovali, pripojte ju znova.
- **Služba sa aktualizovala a zmenila povely:** fungujú tie, ktoré ostali rovnaké. Nové jej povolíte novým pripojením.
- **Dom ju po zmene adresy nenašiel:** je asi v inej časti siete. Pripojte ju znova na novej adrese.

### Kde ju nájdete
V Home Assistante má zariadenie s entitami `binary_sensor.redimo_domov_sluzba_<meno>_spojenie`, `…_zdravie` a s hodnotami, ktoré hlási.
Každý povel je skript `script.redimo_domov_sluzba_<meno>_<povel>`, dá sa dať na obrazovku aj do automatizácie. Vety, ktoré vám dom pri
pripojení ukázal, môžete povedať alebo napísať.

## Pre autora služby

### Ako spolu hovoria
- Služba počúva na HTTPS v domácej sieti, predvolene na porte 8443. TLS 1.2 alebo novšie, certifikát si vydá sama.
- **Kľúč TLS vytvorte raz a uložte.** Dom si pamätá jeho odtlačok (SHA-256 z verejného kľúča SPKI, base64url bez `=`). Certifikát s tým
  istým kľúčom obnoviť môžete, nový kľúč znamená nové pripojenie.
- Pýta sa vždy dom. Služba sa k domu nepripája a nič od neho nežiada.
- Požiadavky aj odpovede sú JSON objekty v UTF-8. Odpoveď má kód 200 a hlavičku `Content-Length`. Presmerovanie, iný kód ani odpoveď po
  častiach (chunked) dom neprijme.
- Popis má najviac 32 KiB, iná odpoveď 16 KiB. Celá odpoveď musí prísť do 5 sekúnd, na povel do 8 sekúnd.
- Po pripojení posiela dom hlavičku `Authorization: Redimo <kľúč>`. Bez nej alebo so zlým kľúčom odpovedzte 401.

| Cesta | Kľúč | Načo |
|---|---|---|
| `GET /.well-known/redimo-sluzba.json` | nie | popis služby |
| `POST /redimo/v1/parovanie` | nie | pripojenie kódom |
| `POST /redimo/v1/stav` | áno | každých 15 sekúnd a hneď po zmene v dome |
| `POST /redimo/v1/povel` | áno | povel |

### Popis
```json
{
  "redimo_sluzba": 1,
  "meno": "vzorka",
  "nazov": "Vzorka",
  "verzia": "1.0.0",
  "vety": {"pustam": "Púšťam to.", "nahrane": "Nahrávka je hotová."},
  "stavy": [{"meno": "hlasitost", "nazov": "Hlasitosť", "druh": "cislo", "jednotka": "%"}],
  "upozornenia": ["nahrane"],
  "povely": [
    {
      "meno": "pusti",
      "nazov": "Pustiť kanál",
      "citlive": false,
      "polia": [{"meno": "kanal", "nazov": "Kanál", "druh": "cislo", "od": 1, "do": 99}],
      "povie": [{"veta": "pusti na vzorke jednotku", "polia": {"kanal": 1}}],
      "hotovo": "pustam"
    }
  ],
  "chce": ["budik"]
}
```

Povinné sú prvé štyri polia. Pole, ktoré tu nie je, je chyba a popis sa odmietne celý.

| Pole | Tvar a strop |
|---|---|
| `meno` | malé písmená bez diakritiky a číslice, 2 až 24 znakov; po pripojení sa nemení |
| `nazov` | do 40 znakov; prvé slovo aspoň tri písmená a nie také, ktorým sa ovláda dom (svetlo, alarm, zapni…) |
| `verzia` | čísla oddelené bodkami |
| `vety` | najviac 40, meno a veta do 160 znakov; všetko, čo má dom za službu povedať |
| `stavy` | najviac 16; `druh` je `text` (do 120 znakov), `cislo` alebo `ano_nie`; číslo smie mať `jednotka` %, °C, min, s, dB, W, kWh, MB alebo GB; mená `spojenie` a `zdravie` sú obsadené |
| `upozornenia` | najviac 16 mien z `vety` |
| `povely` | najviac 24 |
| `povely.polia` | najviac 6; `druh` je `cislo` (`od`, `do`), `vyber` (`moznosti`, najviac 20 po 40 znakov), `ano_nie` alebo `text` (do 100 znakov); s `"povinne": false` smie pole chýbať |
| `povely.povie` | najviac 8 viet, ktoré človek povie; dve až osem slov, bez interpunkcie, do 60 znakov, s prvým slovom z názvu služby (skloňovať sa smie jeho koniec) |
| `povely.hotovo` | meno vety z `vety`, ktorú dom povie po úspechu |
| `povely.citlive` | `true` pri všetkom, čo sa nedá vrátiť alebo stojí peniaze |
| `chce` | čo chce služba o dome vedieť: `budik`, `ticho`, `poplach`, `rozhovor` |

**Vety sú údaje, nie šablóny.** Obyčajný slovenský text na jednom riadku: písmená, číslice a bežná interpunkcia. Odkaz, adresa stránky,
zátvorky `{ } [ ] < >` ani riadiace znaky v ňom nesmú byť. Premenné sa nedosádzajú: každú možnosť, ktorú má človek povedať, vypíšte ako
vlastnú vetu s hodnotami polí.

### Pripojenie kódom
Služba zobrazí kód: 12 náhodných znakov z `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`, platí 15 minút a na jedno spárovanie. Kód po sieti nikdy
nejde, obe strany len dokážu, že ho poznajú.

Dôkaz je HMAC-SHA-256 v malých šestnástkových číslach. Kľúčom je kód bez pomlčiek, správou týchto šesť riadkov spojených znakom `\n`:
`redimo-sluzba/v1`, kto dokazuje (`sluzba` alebo `dom`), odtlačok kľúča TLS služby, náhoda domu, náhoda služby a pri dôkaze domu SHA-256
z nového kľúča v šestnástkových číslach (pri dôkaze služby prázdny riadok).

1. Dom pošle `{"krok": "zaciatok", "nahoda_domu": "<64 znakov hex>"}`. Služba odpovie `{"nahoda_sluzby": "<64 znakov hex>",
   "dokaz": "…"}`. Môže to prísť viac ráz, zakaždým dajte novú náhodu.
2. Dom pošle `{"krok": "koniec", "nahoda_sluzby": "…", "kluc": "…", "dokaz": "…"}`. Služba dôkaz overí, kľúč uloží, kód zahodí a odpovie
   `{"ok": true}`. Po piatich zlých pokusoch kód zrušte.

Keď kód zobrazený nie je, odpovedzte 403. Nový kľúč nahradí starý.

### Stav
Dom pošle `{"dom": {"budik": false}}`. Sú v tom len signály, ktoré správca dovolil a ktoré dom práve vie. Čo chýba, to neplatí. Keď sa dom
minútu neozve, prestaňte sa riadiť posledným.

Služba odpovie:
```json
{"zdravie": "ok", "stavy": {"hlasitost": 40}, "upozornenia": [{"cislo": 1767323045000, "veta": "nahrane"}]}
```
- `zdravie` je `ok`, `pozor` alebo `chyba`.
- Hodnota, ktorá nemá sľúbený tvar, bude v dome neznáma. To isté platí pre stav, ktorý v odpovedi chýba.
- `upozornenia` je najviac 8 posledných. `cislo` musí rásť aj po reštarte, hodí sa čas v milisekundách. Dom každé povie raz, najviac 6 za
  hodinu. Čo sa stalo pred pripojením, nepovie.

### Povel
Dom pošle `{"povel": "pusti", "polia": {"kanal": 1}}`. Služba odpovie `{"ok": true}` alebo `{"ok": false}` a smie pridať `"veta"` s menom
vety z popisu. Vlastný text sem nepatrí, dom ho nepovie.

Odpovedzte, až keď viete, ako to dopadlo. Povel, na ktorý odpoveď neprišla, dom neopakuje a človeku povie, že nevie, ako to dopadlo.

### Nová adresa
Aby vás dom našiel aj na inej adrese, odpovedajte na otázky mDNS na `_redimo-sluzba._tcp.local` záznamom PTR a záznamom SRV s portom, meno
inštancie bez diakritiky. Adresu si dom vezme z odpovede a pred čímkoľvek ďalším overí váš kľúč.

### Nová verzia
Keď zmeníte povel, pre dom je to nový povel a čaká na nové pripojenie. Nezmenené fungujú ďalej. Samotná zmena `verzia` nevadí.
