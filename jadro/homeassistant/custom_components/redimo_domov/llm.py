"""Čo dostane AI: nástroje na žiadosť o potvrdenie, zabezpečenie domu a zaradenie nového zariadenia, nové meno asistentky, povel na neskôr a súhrn dňa. Home Assistant si
súbor nájde podľa mena."""
from __future__ import annotations

from homeassistant.components.llm import LLMTools
from homeassistant.core import callback
from homeassistant.helpers.llm import LLM_API_ASSIST, IntentTool, ToolAnnotations

DOMENA = "redimo_domov"
NAZVY = {"RedimoDomovPoziadaj": ("poziadaj", "Požiadať o potvrdenie"), "RedimoDomovZabezpec": ("zabezpec", "Zabezpečiť dom"),
         "RedimoDomovZavlahaPolej": ("polej", "Požiadať o poliatie záhrady"),
         "RedimoDomovNoveKde": ("zarad_nove", "Zaradiť nové zariadenie do miestnosti"),
         "RedimoDomovHlasNoveMeno": ("nove_meno", "Požiadať o nové meno asistentky"),
         "RedimoDomovNeskor": ("neskor", "Urobiť povel neskôr"),
         "RedimoDomovHlasNeskorCo": ("neskor_co", "Povedať, čo je odložené na neskôr"),
         "RedimoDomovHlasNeskorZrus": ("neskor_zrus", "Zrušiť povely na neskôr")}


@callback
def async_get_tools(hass, llm_context, api_id: str) -> LLMTools | None:
    domov = hass.data.get(DOMENA)
    if api_id != LLM_API_ASSIST or domov is None:
        return None
    zamery = [z for cast in (domov.vybavenie and domov.vybavenie.zamery, domov.nove and [domov.nove.zamer],
                             domov.meno and [domov.meno.zamer], domov.neskor and domov.neskor.zamery) for z in cast or ()
              if z.da_sa()]
    suhrn = domov.suhrn_dna()
    return LLMTools(tools=[
        IntentTool(f"{DOMENA}__{NAZVY[z.intent_type][0]}", z, title=NAZVY[z.intent_type][1], integration=DOMENA,
                   annotations=ToolAnnotations(read_only=False, destructive=True, idempotent=False, open_world=False))
        for z in zamery], prompt=suhrn) if zamery or suhrn else None
