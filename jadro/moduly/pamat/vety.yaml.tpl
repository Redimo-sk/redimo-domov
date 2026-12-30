[# Časy a dĺžky sa skladajú tu, aby hovorený tvar aj číslice viedli k tomu istému času. „O tri hodiny“ je dĺžka, „o tretej“ čas. #]
[% set male = ["nula", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat"] %]
[% set o = ["nultej", "jednej", "druhej", "tretej", "štvrtej", "piatej", "šiestej", "siedmej", "ôsmej", "deviatej", "desiatej",
            "jedenástej", "dvanástej", "trinástej", "štrnástej", "pätnástej", "šestnástej", "sedemnástej", "osemnástej",
            "devätnástej", "dvadsiatej", "dvadsiatej prvej", "dvadsiatej druhej", "dvadsiatej tretej"] %]
[% set dna = ["prvého", "druhého", "tretieho", "štvrtého", "piateho", "šiesteho", "siedmeho", "ôsmeho", "deviateho", "desiateho",
              "jedenásteho", "dvanásteho", "trinásteho", "štrnásteho", "pätnásteho", "šestnásteho", "sedemnásteho",
              "osemnásteho", "devätnásteho", "dvadsiateho"] %]
[% set mesiace = ["januára", "februára", "marca", "apríla", "mája", "júna", "júla", "augusta", "septembra", "októbra",
                  "novembra", "decembra"] %]
[% set ns = namespace(cas=[], minuta=[], minuty=[], dni=[], mesiace=[]) %]
[% for h in range(24) %]
[% for tvar in [o[h], h ~ "", "%02d" | format(h)] | unique %]
[% set _ = ns.cas.append({"in": tvar, "out": "%02d:00" | format(h)}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.cas.extend([{"in": "polnoci", "out": "00:00"}, {"in": "poludní", "out": "12:00"}]) %]
[% for h in range(1, 13) %]
[% set predtym = "%02d" | format((h - 2) % 12 + 1) %]
[% set pocet = {1: "jednu", 2: "dve"}.get(h) or male[h] %]
[% for tvar, minuty in [("pol " ~ o[h], "30"), ("pol " ~ h, "30"), ("štvrť na " ~ pocet, "15"), ("štvrť na " ~ h, "15"),
                        ("trištvrte na " ~ pocet, "45"), ("trištvrte na " ~ h, "45")] %]
[% set _ = ns.cas.append({"in": tvar, "out": predtym ~ ":" ~ minuty}) %]
[% endfor %]
[% endfor %]
[# Prepis reči píše celú hodinu aj ako 10:00. #]
[% set _ = ns.minuta.append({"in": "00", "out": 0}) %]
[% for m in range(1, 60) %]
[% set slovom = [male[m]] if m < 20 else ([desiatky[m // 10]] if m % 10 == 0
                else [desiatky[m // 10] ~ male[m % 10], desiatky[m // 10] ~ " " ~ male[m % 10]]) %]
[% for tvar in slovom + (["nula " ~ male[m]] if m < 10 else []) + [m ~ "", "%02d" | format(m)] | unique | list %]
[% set _ = ns.minuta.append({"in": tvar, "out": m}) %]
[% endfor %]
[% set jednotka = "minútu" if m == 1 else ("minúty" if m < 5 else "minút") %]
[% for tvar in {1: ["jednu", "1"], 2: ["dve", "2"]}.get(m) or slovom + [m ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ " " ~ jednotka, "out": m}) %]
[% endfor %]
[% endfor %]
[% for h in range(2, 13) %]
[% for tvar in [male[h] if h > 2 else "dve", h ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ (" hodiny" if h < 5 else " hodín"), "out": h * 60}) %]
[% endfor %]
[% endfor %]
[% for d in range(2, 15) %]
[% for tvar in [male[d], d ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ (" dni" if d < 5 else " dní"), "out": d * 1440}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.minuty.extend([{"in": "minútu", "out": 1}, {"in": "[jednu|1] hodinu", "out": 60}, {"in": "pol hodiny", "out": 30},
                             {"in": "polhodinu", "out": 30}, {"in": "štvrť hodiny", "out": 15}, {"in": "štvrťhodinu", "out": 15},
                             {"in": "trištvrte hodiny", "out": 45}, {"in": "hodinu a pol", "out": 90},
                             {"in": "poldruha hodiny", "out": 90}, {"in": "[jeden|1] deň", "out": 1440},
                             {"in": "[jeden|1] týždeň", "out": 10080}, {"in": "(dva|2) týždne", "out": 20160}]) %]
[% for d in range(1, 32) %]
[% set slovom = dna[d - 1] if d <= 20 else ("tridsiateho" if d == 30 else ("tridsiateho " if d > 30 else "dvadsiateho ") ~ dna[d % 10 - 1]) %]
[% set _ = ns.dni.extend([{"in": slovom, "out": d}, {"in": d ~ "[.]", "out": d}]) %]
[% endfor %]
[% for m in mesiace %]
[% set _ = ns.mesiace.append({"in": m, "out": loop.index}) %]
[% endfor %]
[# „Mama má narodeniny piateho mája“ aj „mama má piateho mája narodeniny“. Do zoznamu ide prvý tvar. #]
[% set oslavy = namespace(pred=[], potom=[]) %]
[% for co in ["narodeniny", "meniny", "sviatok", "výročie"] %]
[% for sloveso in ["má", "majú", "máme"] %]
[% set _ = oslavy.pred.append({"in": sloveso ~ " " ~ co, "out": sloveso ~ " " ~ co}) %]
[% endfor %]
[% set _ = oslavy.potom.append({"in": co, "out": "má " ~ co}) %]
[% endfor %]
[# Ako často: značka | deň | časť dňa. Značky pozná balicek.yaml.tpl. #]
[% set opak = namespace(v=[
     {"in": "(každý deň|každodenne|denne)", "out": "d1||"}, {"in": "každé ráno", "out": "d1||rano"},
     {"in": "každý večer", "out": "d1||vecer"},
     {"in": "(každý pracovný deň|cez pracovné dni|v pracovné dni)", "out": "p||"},
     {"in": "(každý víkend|cez víkend)", "out": "d7|sobota|"},
     {"in": "(každý týždeň|raz za týždeň|raz týždenne|týždenne)", "out": "d7||"},
     {"in": "(každý druhý týždeň|každé (dva|2) týždne|raz za (dva|2) týždne|každých štrnásť dní)", "out": "d14||"},
     {"in": "(každý tretí týždeň|každé (tri|3) týždne|raz za (tri|3) týždne)", "out": "d21||"},
     {"in": "(každý štvrtý týždeň|každé (štyri|4) týždne|raz za (štyri|4) týždne)", "out": "d28||"},
     {"in": "(každý mesiac|raz za mesiac|raz mesačne|mesačne)", "out": "m1||"},
     {"in": "(každý druhý mesiac|každé (dva|2) mesiace|raz za (dva|2) mesiace)", "out": "m2||"},
     {"in": "(každé (tri|3) mesiace|raz za (tri|3) mesiace|každý štvrťrok|raz za štvrťrok|štvrťročne)", "out": "m3||"},
     {"in": "(každého pol roka|každý polrok|raz za pol roka|raz za polrok|polročne|každých (šesť|6) mesiacov)", "out": "m6||"},
     {"in": "(každý rok|raz za rok|raz ročne|každoročne|ročne)", "out": "m12||"}]) %]
[% for den, id_, kazdy, druhy in [("pondelok", "pondelok", "každý", "druhý"), ("utorok", "utorok", "každý", "druhý"),
                                  ("stredu", "streda", "každú", "druhú"), ("štvrtok", "stvrtok", "každý", "druhý"),
                                  ("piatok", "piatok", "každý", "druhý"), ("sobotu", "sobota", "každú", "druhú"),
                                  ("nedeľu", "nedela", "každú", "druhú")] %]
[% set _ = opak.v.extend([{"in": kazdy ~ " " ~ den, "out": "d7|" ~ id_ ~ "|"},
                          {"in": kazdy ~ " " ~ druhy ~ " " ~ den, "out": "d14|" ~ id_ ~ "|"}]) %]
[% endfor %]
language: sk
intents:
  RedimoDomovPamatUloz:
    data:
      - sentences:
          - "(zapamätaj|zapamätajte|pamätaj|pamätajte) [si] [že] {redimo_domov_pamat_text:co}"
          - "(zapíš|zapíšte|poznač|poznačte) si že {redimo_domov_pamat_text:co}"
  RedimoDomovPamatHladaj:
    data:
      - sentences:
          - "kde (je|sú|mám|máme|leží|ležia|nájdem|nájdeme) {redimo_domov_pamat_text:co}"
          - "(kde|kam) (som|sme) <redimo_domov_pamat_dal> {redimo_domov_pamat_text:co}"
        slots: {uvod: "kde je"}
      - sentences:
          - "(čo|či) [všetko] vieš o {redimo_domov_pamat_text:co}"
          - "[čo] si pamätáš [niečo] o {redimo_domov_pamat_text:co}"
          - "pamätáš si [niečo] (o|na) {redimo_domov_pamat_text:co}"
          - "čo (som|sme) ti (povedal|povedala|povedali|hovoril|hovorila|hovorili) o {redimo_domov_pamat_text:co}"
        slots: {uvod: "čo vieš o"}
  # Vlastné vety majú prednosť, bez tejto by „kde je Jana“ šlo do pamäte. Odpovie, ako by odpovedal Home Assistant.
  RedimoDomovPamatOsoba:
    data:
      - sentences:
          - "kde (je|mám|máme|nájdem|nájdeme) {name}"
        requires_context: {domain: [person]}
  RedimoDomovPamatZoznam:
    data:
      - sentences:
          - "čo [všetko] si [všetko] pamätáš"
          - "čo [všetko] (máš|je) v pamäti"
  # „Čo vieš o mne“ a „čo si pamätáš o mne“ prídu do RedimoDomovPamatHladaj a ten ich pošle sem.
  RedimoDomovPamatOMne:
    data:
      - sentences:
          - "čo [všetko] si o mne [všetko] pamätáš"
          - "čo [všetko] o mne (vieš|máš v pamäti|si pamätáš)"
          - "čo [všetko] o mne [ten] dom vie"
  RedimoDomovPamatZabudni:
    data:
      - sentences:
          - "(zabudni|zabudnite) [na] [že] {redimo_domov_pamat_text:co}"
          - "(vymaž|vymažte|zmaž|zmažte) z pamäte [že] {redimo_domov_pamat_text:co}"
  # Odpoveď na otázku, ktorú položila pamäť. Bez nej len povie, že sa na nič nepýta.
  RedimoDomovPamatAno:
    data:
      - sentences:
          - "(áno|hej|potvrdzujem) [zmaž|zabudni|vymaž|zruš] [to|ich]"
  RedimoDomovPamatNie:
    data:
      - sentences:
          - "nie [nemaž|nechaj|nezabúdaj|neruš] [to|ich] [tak]"
          - "nie ďakujem"
          - "(zabudni|zabudnite) na to"
  RedimoDomovPamatPripomen:
    data:
      - sentences:
          - "<redimo_domov_pamat_povel> <redimo_domov_pamat_kedy> [že [mám|máme|treba]] {redimo_domov_pamat_text:co}"
          - "<redimo_domov_pamat_povel> [že [mám|máme|treba]] {redimo_domov_pamat_text:co} <redimo_domov_pamat_kedy>"
          - "<redimo_domov_pamat_kedy> (mi|nám|ma|nás) (pripomeň|pripomeňte|upozorni|upozornite) [že [mám|máme|treba]] {redimo_domov_pamat_text:co}"
          - "<redimo_domov_pamat_povel> že <redimo_domov_pamat_kedy> [mám|máme|treba] {redimo_domov_pamat_text:co}"
          - "<redimo_domov_pamat_povel> {redimo_domov_pamat_text:co}"
          # „O hodinu zhasni svetlo“ vie Home Assistant urobiť sám. Rúru či žehličku vypne človek, preto je to pripomienka.
          - "(o|za) {redimo_domov_pamat_minuty:minuty} {redimo_domov_pamat_praca:co}"
          - "{redimo_domov_pamat_praca:co} (o|za) {redimo_domov_pamat_minuty:minuty}"
      # Opakovane na presný čas. Bez hodiny o deviatej.
      - sentences:
          - "<redimo_domov_pamat_opakuj> (mi|nám|ma|nás) <redimo_domov_pamat_pripominaj> [že [mám|máme|treba]] {redimo_domov_pamat_text:co}"
          - "<redimo_domov_pamat_pripominaj> [mi|nám|ma|nás] <redimo_domov_pamat_opakuj> [že [mám|máme|treba]] {redimo_domov_pamat_text:co}"
          - "<redimo_domov_pamat_pripominaj> [mi|nám|ma|nás] [že [mám|máme|treba]] {redimo_domov_pamat_text:co} <redimo_domov_pamat_opakuj>"
  # Domáci termín bez hodiny: odpad, narodeniny, revízia. Odpad pripomenie večer vopred, ostatné ráno.
  RedimoDomovPamatTermin:
    data:
      - sentences:
          - "[<redimo_domov_pamat_zapis>] {redimo_domov_pamat_text:co} (je|sú|býva|bývajú|máme|mávame) <redimo_domov_pamat_opakuj_dni>"
      - sentences:
          - "[<redimo_domov_pamat_zapis>] {redimo_domov_pamat_text:co} (sa vyváža|sa vyvážajú|vyvážajú|odvážajú) <redimo_domov_pamat_opakuj_dni>"
          - "[<redimo_domov_pamat_zapis>] (vyvážajú|odvážajú) {redimo_domov_pamat_text:co} <redimo_domov_pamat_opakuj_dni>"
        slots: {predpona: "vyvážajú"}
      - sentences:
          - "[<redimo_domov_pamat_zapis>] {redimo_domov_pamat_text:co} {redimo_domov_pamat_oslava:pripona} <redimo_domov_pamat_datum>"
          - "[<redimo_domov_pamat_zapis>] {redimo_domov_pamat_text:co} (má|majú|máme) <redimo_domov_pamat_datum> {redimo_domov_pamat_oslava_potom:pripona}"
          - "[<redimo_domov_pamat_zapis>] {redimo_domov_pamat_druh:predpona} {redimo_domov_pamat_text:co} [je|sú|má|máme] <redimo_domov_pamat_datum>"
        slots: {opak: "m12||"}
  # „Narodeniny pripomeň týždeň vopred“ platí pre všetky, ktoré sú zapísané.
  RedimoDomovPamatVopred:
    data:
      - sentences:
          - "{redimo_domov_pamat_text:co} [mi|nám] <redimo_domov_pamat_pripominaj> [mi|nám] {redimo_domov_pamat_vopred:vopred}"
          - "<redimo_domov_pamat_pripominaj> [mi|nám] {redimo_domov_pamat_text:co} {redimo_domov_pamat_vopred:vopred}"
      - sentences:
          - "{redimo_domov_pamat_text:co} [mi|nám] <redimo_domov_pamat_pripominaj> [mi|nám] [až] ráno"
        slots: {vopred: rano}
  RedimoDomovPamatVynechaj:
    data:
      - sentences:
          - "(vynechaj|vynechajte|preskoč|preskočte) [najbližší|najbližšiu|najbližšie|tentoraz] [termín|pripomienku] [o|na|že] {redimo_domov_pamat_text:co}"
          - "{redimo_domov_pamat_text:co} (tentoraz|tento týždeň|tento mesiac) (nebude|vynechaj|vynechajte|nepripomínaj|nepripomínajte)"
          - "(tentoraz|tento týždeň|tento mesiac) [mi|nám] (vynechaj|vynechajte|nepripomínaj|nepripomínajte) {redimo_domov_pamat_text:co}"
  RedimoDomovPamatKedy:
    data:
      - sentences:
          - "kedy (je|sú|bude|budú|máme) [najbližší|najbližšia|najbližšie|ďalší|ďalšia|ďalšie] {redimo_domov_pamat_text:co}"
        slots: {uvod: "kedy je"}
      - sentences:
          - "kedy (sa vyváža|sa vyvážajú|vyvážajú|odvážajú) {redimo_domov_pamat_text:co}"
        slots: {uvod: "kedy vyvážajú"}
      - sentences:
          - "kedy (má|majú) {redimo_domov_pamat_text:co} {redimo_domov_pamat_druh:druh}"
        slots: {uvod: "kedy má"}
  # Sezónne práce si človek vyberá zo zoznamu, dom ich sám nezapne.
  RedimoDomovPamatSezona:
    data:
      - sentences:
          - "<redimo_domov_pamat_pripominaj> [mi|nám] [každý rok] {redimo_domov_pamat_sezona:praca}"
          - "každý rok (mi|nám) <redimo_domov_pamat_pripominaj> {redimo_domov_pamat_sezona:praca}"
  RedimoDomovPamatSezonne:
    data:
      - sentences:
          - "aké [sezónne] práce [mi|nám] (vieš|môžeš) (pripomínať|pripomenúť)"
          - "čo [všetko] [mi|nám] (vieš|môžeš) pripomínať"
          - "(vymenuj|povedz|ponúkni) [mi|nám] sezónne práce"
          - "(aké|ktoré) (sú|máme) sezónne práce"
  RedimoDomovPamatPripomienky:
    data:
      - sentences:
          - "(aké|ktoré) (mám|máme|sú) [ešte|dnes|zajtra] [nejaké] pripomienky"
          - "(aké|ktoré) pripomienky (mám|máme|sú) [ešte|dnes|zajtra]"
          - "(mám|máme) [ešte|dnes|zajtra] [nejaké|nejakú] (pripomienky|pripomienku)"
          - "čo (mi|nám) máš [ešte] pripomenúť"
          - "(povedz|prečítaj|vymenuj) [mi|nám] [moje|všetky] pripomienky"
  RedimoDomovPamatZrusPripomienku:
    data:
      - sentences:
          - "(zruš|zrušte|vymaž|zmaž) [moju|tú] pripomienku"
          - "(zruš|zrušte|vymaž|zmaž) [moju|tú] pripomienku [o|na|že] {redimo_domov_pamat_text:co}"
          - "už (mi|nám) nepripomínaj {redimo_domov_pamat_text:co}"
      - sentences:
          - "(zruš|zrušte|vymaž|zmaž) [mi|nám] všetky [moje|naše] pripomienky"
        slots: {vsetky: ano}
expansion_rules:
  redimo_domov_pamat_dal: "(dal|dala|dali|položil|položila|položili|nechal|nechala|nechali|odložil|odložila|odložili|schoval|schovala|schovali)"
  redimo_domov_pamat_povel: "(pripomeň|pripomeňte|upozorni|upozornite) [mi|nám|ma|nás]"
  redimo_domov_pamat_pripominaj: "(pripomeň|pripomeňte|pripomínaj|pripomínajte|upozorni|upozornite)"
  redimo_domov_pamat_zapis: "(zapíš|zapíšte|poznač|poznačte|pridaj|pridajte) [si|mi|nám] [termín] [že]"
  # Deň opakovania: „v stredu“, „od pätnásteho januára“, „najbližšie zajtra“ alebo len deň v mesiaci.
  redimo_domov_pamat_od: "([najbližšie|od|prvýkrát|prvý raz] (<redimo_domov_pamat_datum>|{redimo_domov_pamat_dna:den_mesiaca} [v mesiaci|dňa v mesiaci])|{redimo_domov_pamat_oddna:den})"
  redimo_domov_pamat_opakuj_dni: "{redimo_domov_pamat_opak:opak} [<redimo_domov_pamat_od>]"
  redimo_domov_pamat_opakuj: "(<redimo_domov_pamat_opakuj_dni> [{redimo_domov_pamat_cast:cast}] [<redimo_domov_pamat_o>] [{redimo_domov_pamat_cast:cast}]|<redimo_domov_pamat_o> [{redimo_domov_pamat_cast:cast}] <redimo_domov_pamat_opakuj_dni>)"
  redimo_domov_pamat_o: "(o {redimo_domov_pamat_cas:cas} [hodine]|o {redimo_domov_pamat_cas:cas}(:|.| ){redimo_domov_pamat_minuta:minuta})"
  redimo_domov_pamat_datum: "({redimo_domov_pamat_den:den}|{redimo_domov_pamat_dna:den_mesiaca} {redimo_domov_pamat_mesiac:mesiac})"
  redimo_domov_pamat_kedy: "(<redimo_domov_pamat_datum> [{redimo_domov_pamat_cast:cast}] [<redimo_domov_pamat_o>] [{redimo_domov_pamat_cast:cast}]|[{redimo_domov_pamat_cast:cast}] <redimo_domov_pamat_o> [{redimo_domov_pamat_cast:cast}] [<redimo_domov_pamat_datum>]|{redimo_domov_pamat_cast:cast}|(o|za) {redimo_domov_pamat_minuty:minuty})"
lists:
  redimo_domov_pamat_text:
    wildcard: true
  redimo_domov_pamat_opak:
    values: [[ opak.v | y ]]
  redimo_domov_pamat_oddna:
    values:
      - {in: "od (dnes|dneška|dneska)", out: dnes}
      - {in: "od zajtra", out: zajtra}
      - {in: "od pondelka", out: pondelok}
      - {in: "od utorka", out: utorok}
      - {in: "od stredy", out: streda}
      - {in: "od štvrtka", out: stvrtok}
      - {in: "od (piatku|piatka)", out: piatok}
      - {in: "od soboty", out: sobota}
      - {in: "od nedele", out: nedela}
  redimo_domov_pamat_oslava:
    values: [[ oslavy.pred | y ]]
  redimo_domov_pamat_oslava_potom:
    values: [[ oslavy.potom | y ]]
  redimo_domov_pamat_druh:
    values: ["narodeniny", "meniny", "sviatok", "výročie"]
  redimo_domov_pamat_vopred:
    values:
      - {in: "(večer vopred|večer predtým|deň vopred večer|večer predom)", out: vecer}
      - {in: "v ten deň [ráno]", out: rano}
[% for dni, slova in [(1, "deň"), (2, "(dva|2) dni"), (3, "(tri|3) dni"), (4, "(štyri|4) dni"), (5, "(päť|5) dní"), (7, "týždeň"),
                      (10, "(desať|10) dní"), (14, "(dva|2) týždne"), (30, "mesiac")] %]
      - {in: "[[ slova | safe ]] (vopred|dopredu|skôr|predtým)", out: [[ dni ]]}
[% endfor %]
  redimo_domov_pamat_sezona:
    values:
      - {in: "(zimné pneumatiky|zimné gumy|prezutie [auta] na zimné [pneumatiky]|prezuť auto na (zimu|zimné pneumatiky))", out: zimne_pneumatiky}
      - {in: "(letné pneumatiky|letné gumy|prezutie [auta] na letné [pneumatiky]|prezuť auto na (leto|letné pneumatiky))", out: letne_pneumatiky}
      - {in: "(kominára|čistenie komína|kontrolu komína|revíziu komína)", out: komin}
      - {in: "(prehliadku kotla|revíziu kotla|servis kotla|kontrolu kotla)", out: kotol}
      - {in: "(hlásiče dymu|skúšku hlásičov [dymu]|kontrolu hlásičov [dymu]|batérie v hlásičoch [dymu])", out: hlasice}
      - {in: "(zazimovanie vody|vypustenie vody [na záhrade]|vypustiť vodu na záhrade)", out: voda_zima}
      - {in: "(pustenie vody na záhradu|pustiť vodu na záhradu)", out: voda_jar}
      - {in: "(odkvapy|čistenie odkvapov|vyčistiť odkvapy)", out: odkvapy}
      - {in: "(filtre klimatizácie|čistenie klimatizácie|vyčistiť klimatizáciu)", out: klimatizacia}
  redimo_domov_pamat_cas:
    values: [[ ns.cas | y ]]
  redimo_domov_pamat_minuta:
    values: [[ ns.minuta | y ]]
  redimo_domov_pamat_minuty:
    values: [[ ns.minuty | y ]]
  redimo_domov_pamat_dna:
    values: [[ ns.dni | y ]]
  redimo_domov_pamat_mesiac:
    values: [[ ns.mesiace | y ]]
  redimo_domov_pamat_den:
    values:
      - {in: "dnes", out: dnes}
      - {in: "zajtra", out: zajtra}
      - {in: "pozajtra", out: pozajtra}
      - {in: "v pondelok", out: pondelok}
      - {in: "v utorok", out: utorok}
      - {in: "v stredu", out: streda}
      - {in: "vo štvrtok", out: stvrtok}
      - {in: "v piatok", out: piatok}
      - {in: "v sobotu", out: sobota}
      - {in: "v nedeľu", out: nedela}
  redimo_domov_pamat_cast:
    values:
      - {in: "ráno", out: rano}
      - {in: "(dopoludnia|doobeda|predpoludním)", out: dopoludnia}
      - {in: "na obed", out: obed}
      - {in: "(popoludní|poobede)", out: popoludni}
      - {in: "(večer|podvečer)", out: vecer}
      - {in: "v noci", out: noc}
  redimo_domov_pamat_praca:
    values:
[% for co in ["rúru", "trúbu", "sporák", "platňu", "platničku", "varnú dosku", "žehličku", "kulmu", "gril", "fritézu",
              "polievku", "vývar", "zemiaky", "cestoviny", "ryžu"] %]
      - {in: "(vypni|vypnite|vypnúť) [[ co | safe ]]", out: "vypnúť [[ co | safe ]]"}
[% endfor %]
[% for co in ["koláč", "chlieb", "mäso", "pizzu", "jedlo"] %]
      - {in: "(vyber|vyberte|vybrať) [[ co | safe ]] [z rúry|z trúby]", out: "vybrať [[ co | safe ]]"}
[% endfor %]
[% for co in ["bielizeň", "prádlo"] %]
      - {in: "(vyber|vyberte|vybrať) [[ co | safe ]] [z práčky|zo sušičky]", out: "vybrať [[ co | safe ]]"}
      - {in: "(vyves|vyveste|vyvesiť) [[ co | safe ]]", out: "vyvesiť [[ co | safe ]]"}
[% endfor %]
