# Účty AI (Google, Mistral, OpenAI, Anthropic)

## Na čo to je
S kľúčom API od poskytovateľa AI sa s asistentkou môžete voľne rozprávať. Bez neho dom rozumie bežným povelom a otázkam aj bez
internetu. S ďalšími súhlasmi môže účet AI prepisovať reč, hovoriť prirodzeným hlasom a hľadať v pamäti podľa významu. Dom pozná
štyroch poskytovateľov: Google (Gemini), Mistral, OpenAI a Anthropic (Claude). Miestny jazykový model táto verzia nepodporuje.
Bez internetu idú miestne len prepis reči a hlas ([miestny_hlas.md](miestny_hlas.md)).

## Čo potrebujete
- Kľúč API od Googlu, Mistralu, OpenAI alebo Anthropicu. Samotné predplatné Gemini, Claude alebo ChatGPT naň nestačí.
- Platobné nastavenie u poskytovateľa a strop výdavkov v jeho účte.
- Dokončený krok `03-trezor`.
- **Kde si vytvoríte prístup:** vždy vo vlastnom účte, nie v cudzom.

  | Poskytovateľ | Kde vytvoríte kľúč | Meno v trezore |
  |---|---|---|
  | Google | Google AI Studio (aistudio.google.com), Get API key | `GEMINI_API_KEY` |
  | Mistral | Mistral AI Studio (console.mistral.ai), API Keys | `MISTRAL_API_KEY` |
  | OpenAI | OpenAI Platform (platform.openai.com), projekt, API keys | `OPENAI_API_KEY` |
  | Anthropic | Claude Console (console.anthropic.com), API Keys | `ANTHROPIC_API_KEY` |
- **Najmenšie oprávnenia:** pre dom si založte samostatný projekt alebo pracovný priestor s vlastným limitom výdavkov a kľúč
  vytvorte v ňom. Pri Googli kľúč v Google Cloud Console obmedzte len na Generative Language API. Pri OpenAI môžete kľúč obmedziť
  (Restricted) a nechať mu len použitie modelov (Model capabilities). Kľúč s právom spravovať účet, členov alebo fakturáciu
  nepoužívajte.
- **Kľúč zadávate sami:** kľúč vkladáte len vy, do trezoru domácnosti v konzole stroja `mozog`. Nikam inam ho nepíšte, ani
  agentovi.
- **Cena:** platíte poskytovateľovi podľa spotreby, podľa jeho cenníka. Mesačnú sumu si určíte aj v dome, po jej minutí dom
  poskytovateľovi už nič nepošle. Bezplatná úroveň Googlu bez platobného účtu síce nič nestojí, Google však podľa svojich podmienok
  môže obsah na nej použiť na zlepšovanie služieb. Pri iných bezplatných plánoch si to overte v podmienkach poskytovateľa.

## Postup pre človeka
1. Kľúč si vytvorte na stránke poskytovateľa (časť Čo potrebujete) a nastavte tam limit výdavkov.
2. V Proxmoxe vyberte stroj `redimo-domov-mozog`, záložku Console, a napíšte podľa poskytovateľa jeden z príkazov
   `domov-trezor vloz GEMINI_API_KEY`, `domov-trezor vloz MISTRAL_API_KEY`, `domov-trezor vloz OPENAI_API_KEY` alebo
   `domov-trezor vloz ANTHROPIC_API_KEY`. Kľúč vložte dvakrát, na obrazovke sa nič neukáže.
3. V Proxmoxe na svojom počítači, Shell: `cd /opt/redimo-domov`, potom `bin/domov sprav 05-ucty` a `bin/domov sprav 08-hlas`.
4. Mesačnú sumu na AI si určte na stránke Domov alebo hlasom: „Nastav strop na umelú inteligenciu na desať dolárov.“

## Postup pre agenta
- Smie: `bin/domov sprav 05-ucty`, `bin/domov sprav 08-hlas`, `bin/domov over 05-ucty`.
- Kľúč nepýta, nečíta ani nevypisuje. Vkladá ho len človek v konzole stroja `mozog`.
- Musí rozhodnúť človek: či účet chce, a každý súhlas, ktorý pošle poskytovateľovi viac ([NAVOD-AGENT.md](../NAVOD-AGENT.md),
  Na čo sa verzia pýta).

## Nastavenie v Redimo Domov
Kľúč je v trezore na stroji `mozog`, brána modelov ho použije sama. Prvý účet v poradí Mistral, Anthropic, OpenAI, Google je hlavný,
ďalšie sú záloha. Súhlasy: `prepis_uctom` (zvuk povelov prepisuje účet, nie Anthropic), `prirodzeny_hlas` (len Google alebo
Mistral), `pamat_vyznam`, `rozhovor_dnes`, `mlcanie`, `rozhovor_plan`. Zapína ich `bin/domov suhlas <vec> ano`.

## Ako overíte, že to funguje
`bin/domov over 05-ucty` povie, či účet pri skúške odpovedal. Skúška stojí zlomok centa. Potom sa asistentky opýtajte niečo, čomu
dom sám nerozumie, napríklad „Poraď mi recept na večeru.“

## Časté chyby
- **Účet pri skúške neodpovedal:** nový kľúč, kredit alebo limit vybavíte u poskytovateľa, potom `bin/domov sprav 05-ucty`.
- **„Umelá inteligencia práve neodpovedá“:** najčastejšie sa minul kredit alebo limit.
- **Kľúč pridaný neskôr nefunguje:** spustite `bin/domov sprav 05-ucty` a `bin/domov sprav 08-hlas`.
- **Poskytovateľ kľúč odmietol:** obmedzený kľúč nemá právo na modely, alebo pri Googli nie je povolené Generative Language API.

## Ako to odpojiť a vymazať
V konzole stroja `mozog` napíšte napríklad `domov-trezor odober OPENAI_API_KEY`. Položka sa označí ako neaktívna. Potom spustite
`bin/domov sprav 05-ucty` a `bin/domov sprav 08-hlas`. Súhlasy vypnete `bin/domov suhlas <vec> nie`. O vymazanie už odoslaných viet
požiadajte poskytovateľa.
- **Odvolanie prístupu:** kľúč zmažte aj na stránke poskytovateľa, na tom istom mieste, kde ste ho vytvorili. Až potom prestane
  platiť aj pre každého, kto by ho mal. Pri podozrení, že ho niekto videl, ho zmažte hneď a vytvorte nový.

## Súkromie a čo odchádza von
Poskytovateľ dostane vety, ktorým dom sám nerozumie, celý ten rozhovor, názov domácnosti, oslovenia ľudí a názvy zariadení s
miestnosťami. Zvuk povelov len so súhlasom `prepis_uctom`, text odpovedí na prečítanie len so súhlasom `prirodzeny_hlas`. Text
pamäte len so súhlasom `pamat_vyznam`, súhrn dňa len so súhlasom `rozhovor_dnes`, omylom zachytenú vetu len so súhlasom `mlcanie`
a vety na rozdelenie do krokov len so súhlasom `rozhovor_plan`. Pri viacerých
účtoch dostane pri výpadku ten istý rozhovor aj ďalší poskytovateľ. Poskytovateľ údaje spracúva podľa svojich podmienok a účtuje
podľa spotreby. Všetko vymenúva [UDAJE.md](../UDAJE.md), časť Čo dostane účet AI.

## Oficiálna dokumentácia
- https://ai.google.dev/gemini-api/docs
- https://docs.mistral.ai/
- https://platform.openai.com/docs
- https://docs.anthropic.com/

## Overené
Krok `05-ucty` bez účtu prešiel na virtuálnom počítači. Hlas so skutočným účtom AI prešiel pri skutočnej inštalácii, podrobný
záznam nemáme ([README.md](../../README.md)). Vytvorenie kľúča, obmedzenie kľúča a názvy ponúk na stránkach poskytovateľov: zatiaľ
neoverené na zariadení.
