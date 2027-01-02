# Aplikácia Redimo Domov

Sem patria súbory aplikácie pre telefón a tablet na stene. Prinesie ich podpísané vydanie Redimo Domov, krok `15-aplikacia` ich
nahrá na stroj `mozog` a server `jadro/kardea/bin/kardea_app.py` ich podá zariadeniam. Zariadenie sa pridá pozvánkou a potom sa prihlasuje vlastným kľúčom.
Podpísaný balík pre Android sa dodáva samostatne. Keby súbory
chýbali, server beží aj bez nich a povie to.

Čo si aplikácia a server hovoria, je v [zmluve](../../docs/ROZHRANIE-APP.yaml). Tento popis dopĺňa len to, čo v nej nie je.

## Čo kam patrí

| Súbor | Adresa | Poznámka |
|---|---|---|
| `index.html` | `/app/` | obal bez jediného údaja domácnosti |
| `s/<vydanie>/…` | `/app/s/<vydanie>/…` | skripty, štýly a obrázky jedného vydania; meno priečinka je `verzia` v `dom.json` |
| iné súbory | `/app/<cesta>` | skripty len zo súborov, vložené v stránke server zakáže (`script-src 'self'`) |
| `obal/redimo-domov.apk` | `/app/redimo-domov.apk` | podpísaný balík pre Android, meno balíka je natrvalo `sk.redimo.domov` |
| `obal/vydanie.txt` | `/app/obal` | jeden riadok: číslo vydania, veľkosť, SHA-256 balíka a najstarší Android, oddelené medzerou |

Stránku `index.html` server podá presne tak, ako prišla s vydaním. Keď má `<html>` značku `data-prihlasenie="kluc"`, obrazovky
vedia, že sa tu zariadenie prihlasuje vlastným kľúčom, a nie prihlasovacou stránkou.

V `s/` má byť práve jeden priečinok so súbormi. Keď sa jeho meno líši od vydania, ktoré má stránka v sebe, obrazovka sa v pokoji
sama obnoví. Keď tam nie je žiadny alebo sú dva, `verzia` je prázdna.

Keď veľkosť alebo súčet nesedí, server vydanie neponúkne a obe adresy vrátia 404.

## Nové vydanie pre Android

Telefón a tablet si ho berú len z tohto servera, von do internetu sa nepýtajú. Najprv ho dostane jedno zariadenie. Až keď sa ním
desať minút ozýva, dostanú ho aj ostatné.

1. Obal si pri prvom spustení vytvorí 32 náhodných znakov `0-9a-f` a už ich nemení.
2. Prihlásený pravidelne posiela `POST /app/zariadenie` s poľami `csrf`, `id` (tých 32 znakov), `cislo` vydania, `samy` (1, keď sa
   vie aktualizovať bez človeka), `android`, `vysledok` posledného pokusu, `percent`, `nabija` a `teplota`. Odpoveď `{ok, obal}`
   hovorí, ktoré vydanie si smie nainštalovať práve teraz, 0 je žiadne.
3. `/app/obal` a balík si vezme bez cookie, predstaví sa hlavičkou `X-Obal` s tými istými 32 znakmi. 404 znamená, že nie je na rade.

Aké vydanie na zariadení beží, server vie z toho, čo povedalo prihlásené, nie z hlavičky `User-Agent`. Neznáme a odhlásené
zariadenie preto nedostane ani vydanie, ktoré sa už osvedčilo. Bez `X-Obal` je balík prístupný každému v domácej sieti, je to prvá
inštalácia z prehliadača.

Kto si vydanie do dvanástich hodín nestiahne, prenechá poradie inému. Keď sa prvé zariadenie hodinu po stiahnutí novým vydaním
neozve, ostatné ho nedostanú a správcovi príde raz správa. Štvrť hodiny pred budíkom a tri štvrte hodiny po ňom sa nové vydanie
neponúka. Prehľad zariadení vidí prihlásený správca na `/app/instalacia`.

Skúšobná zostava má v `User-Agent` namiesto `sk.redimo.domov/<číslo>` značku `sk.redimo.domov.skuska/<číslo>`. Ostré vydanie jej
server nikdy neponúkne, poradie nezaberie a žiadne vydanie neosvedčí.

Keď domácnosť funkčné aktualizácie odloží (`bin/domov aktualizacie odlozit`) alebo vypne, čaká aj vydanie aplikácie, ktoré tu už
je. Novšie, ktoré medzitým prinesie bezpečnostná oprava, zariadenia dostanú. Prvá inštalácia sa neodkladá nikdy.

## Pridanie zariadenia

Správca vo svojom termináli na domácom počítači spustí `bin/domov aplikacia pozvi` a vyberie, komu zariadenie patrí. QR kód platí
raz a 15 minút a je v ňom adresa v tomto tvare:

    redimo-domov://pozvanka?v=1&dom=<číslo domácnosti>&meno=domov-<štyri znaky>.local&ip=<adresa>&odtlacok=<kľúč servera>&kod=<kód>

`odtlacok` je SHA-256 z verejného kľúča servera (SPKI) v base64url bez výplne. Zariadenie sa pripojí na `meno` alebo na
číselnú adresu a spojenie prijme, len keď kľúč servera odtlačku zodpovedá. Kľúč sa pri obnove certifikátu nemení.

Dom má v sieti dve mená. Spoločné `domov.local` sa ľahko pamätá, ale má ho každý dom. Vlastné, napríklad `domov-k7m2.local`, je
odvodené z čísla domácnosti, preto je po reštarte aj po obnove zo zálohy rovnaké. Telefón, ktorý chodí do dvoch domov, má vďaka
nemu v prehliadači pre každý z nich samostatné úložisko a prihlásenie. Keď sú v jednej sieti dva domy, `domov.local` ostane
jednému z nich a druhý beží na vlastnom mene ďalej. Vlastné meno dostane dom, keď má založených členov: v certifikáte je
najneskôr do štvrť hodiny, pri pozvánke hneď.

Kto chce certifikátu veriť aj v prehliadači, stiahne si autoritu domácnosti z `/autorita.crt`; podpísať vie len tieto dve mená
a adresy domácej siete. Kto si ju stiahol skôr, než mal dom vlastné meno, stiahne si ju raz znova.

1. Zariadenie si vytvorí kľúč P-256, najlepšie v úložisku, z ktorého sa nedá vybrať.
2. `POST /zariadenie/nove` s poľami `kod`, `kluc` (SPKI v base64url), `podpis` a `nazov` vráti `{ok, id, meno}`. Ďalej stačí `id`.
3. Pri každom prihlásení `POST /zariadenie/vyzva` s poľom `id` vráti `{ok, vyzva}`. Výzva platí minútu a raz.
4. `POST /zariadenie/prihlas` s poľami `id`, `vyzva` a `podpis` nastaví prihlásenie v cookie. Token pre zmeny dá `/relacia.json`.

Podpis je ECDSA P-256 so SHA-256, zapísaný v base64url. Server prijme dva tvary: DER, ako ho dáva Android Keystore, aj `r||s`
(64 bajtov), ako ho dáva WebCrypto v prehliadači. Prevádzať ho netreba. Podpisuje sa päť riadkov spojených znakom `\n`:

    redimo-domov-aplikacia/v1
    nove                        (pri prihlásení prihlasenie)
    <číslo domácnosti>
    <odtlačok kľúča servera>
    <kód z pozvánky>            (pri prihlásení výzva)

Pozvánka vydaná v aplikácii platí raz a desať minút. Pri jej potvrdení zariadenie podpisuje výzvu s účelom
`potvrdenie`. Ak pozývate iného člena, za výzvou nasleduje šiesty riadok s jeho číslom.

Odpoveď 401 znamená prihlásiť sa znova, trvá to jednu výzvu. Keď 401 vráti už `/zariadenie/vyzva`, zariadenie je odhlásené
a treba novú pozvánku s novým kľúčom. Zoznam zariadení ukáže `bin/domov aplikacia zariadenia`, stratené odhlási `bin/domov
aplikacia odhlas <číslo>` a platí to hneď.

Prihlásené zariadenie sa odhlási aj samo: `POST /zariadenie/odhlas` s poľom `csrf` vráti `{ok}` a platí to isté, ako keď ho
odhlási správca. Kľúč si zariadenie zmaže až po tejto odpovedi.

## Zámok aplikácie a PIN tabletu

Zámok aplikácie potvrdí obal telefónu odtlačkom a výzvu podpíše samostatným kľúčom zámku.
Ak domácnosť povolí `tablet_pin`, dospelý člen si v telefóne nastaví vlastný PIN so 6 až 8 číslicami.
Obal najprv miestne overí odtlačok. Potom kľúč zariadenia podpíše výzvu z `/zariadenie/vyzva` s účelom
`pin`. Na `/app/pin/moj` sa odošle PIN, výzva a tento podpis. Overenie nepredĺži odomknutie aplikácie.

## Kto čo smie

Rozhodujú podpísané listiny členov ([CLENOVIA.md](../../docs/CLENOVIA.md)). Povel ide tou istou cestou ako hlas, cez strážcu, a čo
hlas musí nechať potvrdiť v telefóne, to potvrdzuje človek aj tu. Spoločný tablet nie je človek: vidí a ovláda bežné zariadenia,
nemení kúrenie, režimy domu, budík ani zámky a rozhovor nemá. Rozhovor má len ten, kto smie všetko v celom dome. Obraz z kamier
server neposiela, len ich stav.

Zamknúť sa dá hneď. Odomknutie server nikdy neurobí na jedno ťuknutie: v odpovedi je `potvrdenie` prázdne a `sprava` povie, že
žiadosť odišla do telefónu a potvrdzuje sa tam.

Kto je doma a rodinný kalendár vidí len človek, ktorý smie vidieť údaje o ľuďoch. Spoločný tablet ich predvolene neukáže, lebo ho
vidí aj návšteva. Správca to dovolí v profile domácnosti hodnotou `"suhlasy": {"tablet_ludia": true}` v `domacnost.json`. Osobné
kalendáre server neposiela nikomu.
