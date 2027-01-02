# Agent domácnosti (Claude Code, Codex, Mistral Vibe)

## Na čo to je
Agent domácnosti je program s umelou inteligenciou na oddelenom stroji `agenti`. Podľa vášho želania pripraví zmenu domu, napríklad
skoršie zhasínanie na chodbe. Nasadí ju až vaše schválenie. K domu sa nedostane, lebo nemá jeho heslá.

## Čo potrebujete
- Účet alebo predplatné u výrobcu nástroja: Claude Code (Anthropic) alebo Codex (OpenAI). Mistral Vibe krok zatiaľ nenainštaluje,
  kým vydanie nemá overené odtlačky jeho súborov.
- Internet.

## Postup pre človeka
1. V Proxmoxe na svojom počítači, Shell: `cd /opt/redimo-domov`, potom `bin/domov modul zapni agenti`,
   `bin/domov sprav 09-moduly` a `bin/domov sprav 10-agenti`.
2. Podľa účtu `bin/domov agent claude` alebo `bin/domov agent codex`. Súbor sa stiahne od výrobcu a overí sa jeho odtlačok.
3. V Proxmoxe vyberte stroj `redimo-domov-agenti`, záložku Console, napíšte `domov-agent` a prihláste sa vlastným účtom.
4. Želanie poviete domu, napríklad „povedz agentovi, nech sa svetlo na chodbe zhasína skôr“. Agenta spustíte tým istým príkazom
   `domov-agent`.
5. Návrhy ukáže `bin/domov navrhy`, zmenu slovami `bin/domov ukaz 3`, nasadí ju `bin/domov schval 3` a vráti `bin/domov vrat 3`.

## Postup pre agenta
- Inštalačný agent smie: `bin/domov modul zapni agenti` na želanie človeka, `bin/domov sprav 10-agenti`, `bin/domov agent claude`
  alebo `bin/domov agent codex`, `bin/domov navrhy`, `bin/domov ukaz 3`, `bin/domov zamietni 3` a `bin/domov vrat 3` na želanie človeka.
- Musí urobiť človek: prihlásenie v `domov-agent` a každé `bin/domov schval 3`, ktoré smie spustiť len vo svojom termináli.
- Skúšobňu cudzích riešení zapína len človek (`bin/domov skusobna zapni`), vypnúť ju smie aj agent.

## Nastavenie v Redimo Domov
V profile modul `agenti`. Nástroje, verzie a odtlačky sú v `instalacia/agenti.json`. Podrobnosti v [NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md),
časť Keď chcete niečo zlepšiť: váš agent.

## Ako overíte, že to funguje
`bin/domov over 10-agenti` povie slovami, či je agent nainštalovaný a prihlásený. Po prvom želaní a spustení `domov-agent` sa v
`bin/domov navrhy` objaví návrh.

## Časté chyby
- **Kód 3 z príkazu `agent`:** čaká sa na vaše prihlásenie v `domov-agent`.
- **Mistral Vibe sa nenainštaluje:** vydanie ešte nemá overené odtlačky, použite Claude Code alebo Codex.
- **Návrh so zámkom, bránou, alarmom, kamerou, uzáverom alebo kotlom:** dom ho neprijme, taká zmena od agenta nejde.

## Ako to odpojiť a vymazať
`bin/domov modul vypni agenti` zavrie agentovi cestu do domu hneď. Na stránke výrobcu zrušte prihlásenie zariadenia alebo predplatné.

## Súkromie a čo odchádza von
Čo agent číta, spracúva jeho poskytovateľ podľa svojich podmienok, aj text želania. Heslá ani telefónne čísla doň nepíšte. Mená ľudí
agent nevidí, len ak ich napíšete do želania. Nepochopené vety dostane len so súhlasom `ucenie_agent`.

## Oficiálna dokumentácia
- https://docs.anthropic.com/en/docs/claude-code
- https://github.com/openai/codex
- https://github.com/mistralai/mistral-vibe

## Overené
Krok `10-agenti` prešiel na virtuálnom počítači; verzie nástrojov overené 24. 12. 2026 podľa `instalacia/agenti.json`. Skutočný
agent v domácnosti ešte nepracoval: zatiaľ neoverené na zariadení.
