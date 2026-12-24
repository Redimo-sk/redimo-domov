# Čo budete potrebovať

Stav: návrh. Spotrebu sme merali týždeň v skutočnej prevádzke.

**S kúpou počítača počkajte, kým bude verzia pripravená na používanie.** Najmenšia zostava je odhad z merania a ešte neprešla
skúškou na čistom počítači.

## Počítač
Stačí jeden bežný stolný alebo malý počítač. Server do racku netreba.

| | Najmenšia | Odporúčaná | S kamerami |
|---|---|---|---|
| Procesor | 4 jadrá, 64-bitový Intel alebo AMD s virtualizáciou (VT-x alebo AMD-V) | 6 a viac jadier | 8 a viac jadier, grafika Intel na rozpoznávanie obrazu |
| Pamäť | 16 GB | 32 GB | 32 GB |
| Disk | SSD 256 GB | SSD 1 TB | SSD 1 TB a miesto na záznamy: asi 1 GB na kameru a deň |
| Sieť | kábel do routera | kábel do routera | kábel do routera |

Počítač beží nepretržite a jeho disk sa pri inštalácii celý prepíše. Časť pamäte si berie grafika, preto počítač so 16 GB
hlási systému o niečo menej; krok 00 s tým počíta a prijme aspoň 14,3 GiB.

## Tri virtuálne stroje na ňom
Vytvorí ich inštalácia. Čísla v prvých dvoch stĺpcoch hovoria, koľko najviac smie stroj použiť. Pevne pridelenú
pamäť má len `ha`. Posledný stĺpec je to, čo sme naozaj namerali.

| Stroj | Najmenšia zostava | Odporúčaná zostava | Zmerané: bežne / vo vrchole |
|---|---|---|---|
| `ha` bez kamier | 4 GB, 2 jadrá, 32 GB | 6 GB, 4 jadrá, 64 GB | 2,9 GB, menej ako 1 jadro |
| `mozog` | 5 GB, 4 jadrá, 40 GB | 8 GB, 4 jadrá, 100 GB | 3,7 / 5,4 GB, 0,6 / 1,5 jadra |
| `agenti` | 4 GB, 4 jadrá, 40 GB | 8 GB, 4 jadrá, 100 GB | 1,0 / 2,8 GB, 1,3 / 3,1 jadra |
| Proxmox VE | 2 GB | 2 GB | najmenej podľa výrobcu |

Čistý `ha` hneď po inštalácii, s miestnym prepisom aj hlasom, spotreboval 1,4 GB pamäte a 9,4 GB disku.

„Bežne“ je priemer. „Vo vrchole“ je hodnota, ktorú stroj prekročil len v piatich meraniach zo sto. K stroju `ha` pripočítajte:
- **prepis reči a hlas bez internetu:** 1,2 GB pamäte;
- **kamery:** 4 GB pamäte a pri piatich kamerách bez využitia grafiky tri až štyri jadrá.

## Príslušenstvo
| Čo | Načo | Povinné |
|---|---|---|
| Hlasová jednotka Home Assistant Voice Preview Edition | mikrofón v miestnosti | na hlasové ovládanie |
| Reproduktor, ktorý pozná Home Assistant (napríklad Google Cast) | odpovede a hudba | na hlas a hudbu |
| USB prijímač Zigbee podporovaný Home Assistantom | svetlá, senzory a zásuvky Zigbee | ak máte zariadenia Zigbee |
| Telefón s aplikáciou Home Assistant | upozornenia, prítomnosť a potvrdenie, keď niekto hlasom požiada o odomknutie | odporúčané |
| Tlačidlo na stene vnútri, ktoré pozná Home Assistant | potvrdenie odomknutia bez telefónu a bez internetu | len ak chcete hlasom požiadať o odomknutie a nemáte telefón |

Zariadenia, ktoré už máte, budú fungovať, ak ich Home Assistant podporuje. Značku a model si pred nákupom nájdite
v zozname na home-assistant.io/integrations.

## Účty
| Účet | Načo | Bez neho |
|---|---|---|
| Poskytovateľ AI pre rozhovor | voľný rozhovor s Kardeou | ostanú jednoduché povely |
| Prepis reči a hlas u poskytovateľa AI | spoľahlivé rozpoznanie slovenčiny a prirodzený hlas | miestny prepis, ktorý si pomýli asi každé desiate slovo; písané povely fungujú vždy |
| Claude, ChatGPT alebo Mistral pre agentov | agenti, ktorí domácnosť stavajú a udržiavajú | úpravy robíte ručne |
| Redimo ID | podpora, zatiaľ nebeží: agent má odpovedať nepretržite, zložité otázky prevezme človek v pracovné dni | domácnosť beží ďalej, bez podpory |

Účty sú vaše a platíte ich priamo poskytovateľovi, ceny si pozrite u neho. Agenta, napríklad Claude Code alebo Codex,
si nainštalujete a prihlásite sami.
