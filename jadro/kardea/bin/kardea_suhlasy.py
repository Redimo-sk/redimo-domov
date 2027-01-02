"""Spoločná ponuka voliteľných súhlasov pre príkaz a stránku Domov."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Moznost:
    nazov: str
    prinos: str
    udaje: str
    najprv: str = ""
    vymazanie: str = ""


TEMY = {
    "aplikacia": ("Aplikácia a telefón", {
        "tablet_pin": Moznost("Osobný PIN", "Na spoločnom tablete otvoríte svoj účet.",
            "Dovolíte dospelým odomykať spoločný tablet vlastným PIN-om?",
            vymazanie="PIN zrušte vo svojom telefóne alebo telefón odhláste."),
        "tablet_zobudenie": Moznost("Zobudenie tabletu pohybom", "Správca zapne z telefónu, aby sa tablet rozsvietil, keď k nemu niekto príde.",
            "Smie správca z telefónu zapnúť, aby predná kamera spoločného tabletu zisťovala pohyb a rozsvietila obrazovku, "
            "bez ukladania a odosielania obrazu a zvuku z tabletu?",
            vymazanie="Tablet kameru vypne pri najbližšom spojení s domom. Obraz sa nikde neukladal."),
        "pozadie_spravy": Moznost("Správy z domu", "Oznamy dostanete aj so zatvorenou aplikáciou.",
            "Dovolíte členom prijímať správy priamo z domu vo vlastnom telefóne?",
            vymazanie="Doručené upozornenia odstráňte v telefóne."),
        "nudza_blizki": Moznost("Pomoc blízkych", "Pri volaní o pomoc sa o vás dozvedia blízki.",
            "Smie dom pri volaní o pomoc upozorniť vybrané telefóny bez odoslania vašich slov?",
            vymazanie="Doručené upozornenia odstráňte v telefóne."),
        "vysledky_zelani": Moznost("Výsledok želania", "Dozviete sa, ako dopadol váš návrh.",
            "Smie dom poslať výsledok návrhu do telefónu autora želania?",
            vymazanie="Správu odstráňte v telefóne."),
        "bateria_telefonu": Moznost("Slabá batéria", "Dom vám pripomenie nabíjanie.",
            "Smie dom večer skontrolovať batérie vybraných telefónov?"),
        "osobny_kalendar": Moznost("Osobný kalendár", "V prehľade dňa uvidíte aj svoje udalosti.",
            "Smie dom ponúknuť členom vlastný kalendár po osobnom potvrdení v telefóne?",
            vymazanie="V telefóne odvolajte prístup v prehľade dňa. Udalosti zmažte v pôvodnom kalendári."),
    }),
    "hlas": ("Hlas a rozhovor", {
        "rozhovor_hlas": Moznost("Mikrofón v telefóne", "Povel môžete nadiktovať namiesto písania.",
            "Smie aplikácia po stlačení mikrofónu poslať hlas na miestny prepis v dome?"),
        "pocuvanie_po_odpovedi": Moznost("Ďalšia otázka", "Po odpovedi môžete hneď pokračovať.",
            "Smie overená jednotka po odpovedi pár sekúnd počúvať bez oslovenia, aj keď poskytovateľ AI môže dostať prepis reči iných ľudí a predošlú odpoveď domu?",
            vymazanie="O vymazanie odoslaných prepisov požiadajte poskytovateľa AI."),
        "mlcanie": Moznost("Rozpoznanie cudzej reči", "Dom môže zostať ticho, keď sa rozprávate medzi sebou.",
            "Smie dom poslať aj omylom zachytenú vetu poskytovateľovi AI na rozpoznanie cudzej reči?",
            vymazanie="O vymazanie viet požiadajte poskytovateľa AI."),
        "ina_izba": Moznost("Pokračovanie v inej izbe", "Na otázku nadviažete aj po prechode do inej izby.",
            "Smie dom na chvíľu preniesť tému verejnej otázky do inej izby?"),
        "temy_rozhovorov": Moznost("Posledná téma", "Telefón vám pripomenie, čo ste riešili.",
            "Smie si dom miestne zapamätať poslednú tému rozhovoru v telefóne?",
            vymazanie="Poslednú tému nahradí ďalšia rozpoznaná téma. O jej odstránenie požiadajte správcu úložiska Home Assistanta."),
        "odklad_hovor": Moznost("Ticho pri telefonáte", "Bežné oznamy vás počas hovoru nevyrušia.",
            "Smie dom pri zapnutých osobách sledovať stav telefonátu a odložiť bežné hlásenia?"),
        "odkazy": Moznost("Súkromné odkazy", "Príjemca si odkaz prečíta vo vlastnom telefóne.",
            "Smie dom ukladať odkazy na 30 dní a po osobnom súhlase upozorniť na odkaz pri príchode?",
            vymazanie="Príjemca môže odkaz prevziať slovami „prehraj odkaz“. Po 30 dňoch ho dom vymaže."),
    }),
    "pritomnost": ("Kto je doma a poloha", {
        "pritomnost": Moznost("Telefón v domácej sieti", "Dom spozná váš návrat aj bez polohy telefónu.",
            "Smie dom zisťovať, kto je doma, aj podľa telefónu v domácej sieti, ak si to člen sám zapne a údaje zostanú doma?",
            vymazanie="Vypnutie modulu vymaže posledný stav."),
        "pritomnost_aplikacia": Moznost("Príchod a odchod", "Telefón môže oznámiť, že ste doma alebo preč.",
            "Dovolíte dospelým zapnúť hlásenie príchodu a odchodu z telefónu bez polohy?",
            vymazanie="Vypnutie odstráni aj históriu sledovača."),
        "poloha": Moznost("Zdieľanie polohy", "Vybraní ľudia vás uvidia na mape.",
            "Dovolíte členom zdieľať polohu s vybranými ľuďmi a správcovi rozhodovať za deti?",
            vymazanie="V telefóne ukončite zdieľanie polohy aj trasy."),
        "navsteva": Moznost("Návšteva", "Keď odídete, dom sa uistí, či nezostal hosť.",
            "Smie dom pri odchode porovnať telefóny členov s dverami a pohybom a pri možnej návšteve sa spýtať správcu v telefóne?"),
        "prosba": Moznost("Pomoc niekoho doma", "Dom nájde človeka, ktorý môže pomôcť.",
            "Smie dom podľa prítomnosti vybrať človeka doma a poprosiť ho o pomoc v izbe alebo správou do jeho telefónu?"),
    }),
    "kamery": ("Kamery", {
        "obraz_kamery": Moznost("Snímky kamier", "V telefóne si pozriete aktuálnu snímku bez jej uloženia.",
            "Smie aplikácia ukazovať snímky ľuďom s právom na danú kameru?"),
        "osoba_pri_dverach": Moznost("Niekto pri dverách", "Aplikácia vám na chvíľu ukáže obraz od dverí.",
            "Smie aplikácia upozorniť na človeka pri dverách podľa snímača kamery?", najprv="obraz_kamery"),
    }),
    "televizor": ("Televízor a filmy", {
        "tv_pozeranie": Moznost("Pokoj pri filme", "Film si pozriete bez bežných vyrušení.",
            "Smie dom podľa stavu televízora rozpoznať pozeranie a počas filmu odložiť oznamy a hudbu?"),
        "filmy": Moznost("Domáca knižnica", "Film si môžete vybrať a spustiť hlasom.",
            "Smie dom ponúkať a prehrávať tituly z vašej knižnice v Home Assistante?"),
        "filmy_historia": Moznost("Rozpozerané filmy", "Pokračujete tam, kde ste skončili.",
            "Smie dom čítať priebeh pozerania z vášho profilu na pokračovanie a výber filmov?", najprv="filmy",
            vymazanie="Históriu zmažte v pôvodnom prehrávači."),
        "filmy_ai": Moznost("Tipy na večer", "AI zoradí tipy z vašej knižnice.",
            "Smie dom poslať názvy filmov vybranej službe AI na zoradenie večerných tipov?", najprv="filmy",
            vymazanie="O vymazanie odoslaných názvov požiadajte poskytovateľa AI."),
    }),
    "dom": ("Dom (svetlá, kúrenie, ovzdušie)", {
        "svetla_dovolenka": Moznost("Svetlá na dovolenke", "Prázdny dom môže večer pôsobiť obývane.",
            "Smie dom podľa prítomnosti počas dovolenky večer rozsvecovať vybrané svetlá v prázdnom dome?"),
        "mraz_cykly": Moznost("Ochrana pred mrazom", "Pri poruche hlavíc môže dom chrániť potrubie podľa údajov o teplote.",
            "Smie v silnom mraze pri výpadku všetkých hlavíc kotol na vypínači kúriť najviac 15 minút za hodinu?"),
        "ovzdusie": Moznost("Prach vonku", "Dozviete sa, kedy je vhodné vetrať.",
            "Smie dom využiť internetovú službu na meranie prachu podľa polohy domu?",
            vymazanie="O vymazanie polohy požiadajte poskytovateľa merania."),
    }),
    "ucenie": ("Učenie a pomoc AI", {
        "ucenie": Moznost("Neporozumené vety", "Dom môžete naučiť povely, ktorým nerozumel.",
            "Smie dom ukladať text nepochopených viet, čas a izbu bez zvuku, najviac 200 viet na 30 dní, aby ste ho ich mohli naučiť?",
            vymazanie="Vypnutím sa čakajúce vety zmažú. Naučené povely odstráňte z vlastných doplnkov."),
        "ucenie_agent": Moznost("Návrhy povelov", "AI vám pomôže upraviť nepochopené povely.",
            "Smie agent domácnosti a jeho poskytovateľ AI dostať nepochopené vety bez mien, izby a času a navrhnúť lepšie povely?", najprv="ucenie",
            vymazanie="O vymazanie odoslaných viet požiadajte poskytovateľa AI."),
        "rozhovor_plan": Moznost("Plánovanie povelov", "AI môže rozdeliť zložitejšiu požiadavku na kroky.",
            "Smie zvolená AI plánovať vety členov vrátane detí a vidieť ich dostupné zariadenia?",
            vymazanie="O vymazanie viet požiadajte poskytovateľa AI."),
        "hladanie_vo_svete": Moznost("Vyhľadávanie na internete", "Zistíte kurz meny alebo verejné údaje.",
            "Smie dom vyhľadávať verejné údaje na internete cez Frankfurter a Wikidáta bez odoslania vašej vety?",
            vymazanie="O vymazanie záznamov žiadostí požiadajte danú službu."),
    }),
    "denniky": ("Denníky", {
        "priebeh": Moznost("Priebeh domu", "Dospelí si môžu pozrieť, čo dom počul a vykonal.",
            "Súhlasí celá domácnosť, aby dom 30 dní uchovával vety z hlasových jednotiek, písané rozhovory a výsledky povelov a ukazoval ich dospelým?",
            vymazanie="Vypnutím sa celý priebeh vymaže."),
        "dennik_30_dni": Moznost("Zmeny zariadení", "Zistíte, čo sa v izbe zmenilo a prečo.",
            "Smie dom na 30 dní uložiť zmeny zariadení podľa izby a ich dôvod bez obsahu rozhovorov?",
            vymazanie="Po vypnutí aplikácia archív vymaže."),
        "vyhodnotenie_hlasu": Moznost("Ako dom rozumie", "Zistíte, ako často hlasové povely zlyhávajú.",
            "Smie dom miestne počítať oslovenia a problémy s hlasom bez ukladania viet?",
            vymazanie="O odstránenie počítadiel požiadajte správcu úložiska Home Assistanta."),
    }),
}
PONUKA = {vec: m for _, moznosti in TEMY.values() for vec, m in moznosti.items()}


def zapnute(suhlasy, vec):
    najprv = PONUKA[vec].najprv
    return suhlasy.get(vec) is True and (not najprv or suhlasy.get(najprv) is True)
