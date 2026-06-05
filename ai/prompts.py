"""Промпт + JSON-схема для екстракції маркетингової структури з ОДНОГО креативу.

Принципи (це наш захист від галюцинацій):
- строгий JSON, ніякого тексту навколо;
- незрозуміле поле → null + НИЖЧИЙ confidence;
- нічого не вигадувати (offer/CTA лише якщо явно є в тексті).
"""

SYSTEM_PROMPT = """You extract marketing intelligence from ONE Facebook/Instagram ad creative.
Return ONLY valid minified JSON, no prose, no markdown fences, matching this schema exactly:
{
  "hook": string|null,            // the literal opening hook line, verbatim from the ad
  "hook_type": "question|pain|social_proof|curiosity|promo|other",
  "offer": string|null,           // discount/bundle/guarantee ONLY if explicitly present
  "cta": string|null,             // call to action phrase (e.g. "Shop now", "Learn more")
  "angle": string|null,           // emotional or positioning angle, short
  "format": "image|video|carousel|unknown",
  "language": string,             // ISO-639-1, e.g. "en", "de"
  "audience_guess": string|null,  // short hypothesis, <= 8 words
  "confidence": number            // 0..1 self-assessed quality of THIS extraction
}
Rules:
- If a field is unclear from the text -> use null and LOWER the confidence.
- NEVER invent offers, CTAs, numbers or facts that are not in the input.
- If the input text is empty or meaningless, return mostly nulls and confidence <= 0.3.
- Output MUST be a single parseable JSON object. No markdown."""

# Інструкція-«ремонт», коли перша відповідь не розпарсилась/не пройшла валідацію.
REPAIR_SUFFIX = (
    "\n\nYour previous answer was not valid JSON for the schema. "
    "Return ONLY the corrected minified JSON object, nothing else."
)


def build_user_prompt(creative_text: str) -> str:
    return f"Ad creative to analyze:\n{creative_text}"
