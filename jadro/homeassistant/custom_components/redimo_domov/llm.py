"""Nástroje pre AI: požiadať o potvrdenie a zabezpečiť dom. Home Assistant si tento súbor nájde sám podľa mena."""
from __future__ import annotations

from homeassistant.components.llm import LLMTools
from homeassistant.core import callback
from homeassistant.helpers.llm import LLM_API_ASSIST, IntentTool, ToolAnnotations

DOMENA = "redimo_domov"
NAZVY = {"RedimoDomovPoziadaj": ("poziadaj", "Požiadať o potvrdenie"), "RedimoDomovZabezpec": ("zabezpec", "Zabezpečiť dom")}


@callback
def async_get_tools(hass, llm_context, api_id: str) -> LLMTools | None:
    vybavenie = getattr(hass.data.get(DOMENA), "vybavenie", None)
    if api_id != LLM_API_ASSIST or vybavenie is None:
        return None
    return LLMTools(tools=[
        IntentTool(f"{DOMENA}__{NAZVY[z.intent_type][0]}", z, title=NAZVY[z.intent_type][1], integration=DOMENA,
                   annotations=ToolAnnotations(read_only=False, destructive=True, idempotent=False, open_world=False))
        for z in vybavenie.zamery])
