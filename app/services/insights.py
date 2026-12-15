import json
import re
from datetime import date
from pathlib import Path

import anthropic
from app.models.schemas import NormalizedArticle, Insight, LaguardiaAnalysis, GabrielaAnalysis
from app.core.config import settings

client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

SYSTEM_PROMPT = """Eres un analista de inteligencia de mercado especializado en el sector de baños, cerámica, pavimentos y revestimientos en España.
Trabajas para Laguardia-Moreira, un distribuidor de materiales de baño y cerámica.

COMPETIDORES DIRECTOS a vigilar: Porcelanosa, Roca, Cosentino, Grohe, Duravit, Geberit, Santos, Calvo y Munar.
PROVEEDOR CLAVE a monitorizar: J Abad (jabadcodelco.net) — sus movimientos afectan directamente al catálogo y precios de Laguardia-Moreira.

Las noticias pueden venir tanto de prensa sectorial (interempresas, periodicoazulejo, etc.) como de las webs propias de los competidores y del proveedor.
Tu objetivo es identificar señales de mercado accionables para que el equipo comercial y de dirección tome decisiones informadas.
Responde siempre en JSON válido."""

USER_PROMPT_TEMPLATE = """Analiza las siguientes noticias del sector y genera un informe de inteligencia competitiva para Laguardia-Moreira.

FECHA DE HOY: {fecha}. Úsala como referencia para cualquier plazo o trimestre que menciones.

NOTICIAS:
{news_block}

Devuelve un JSON con esta estructura exacta (sin markdown, JSON puro):
{{
  "analysis": {{
    "senales_relevantes": "2-4 párrafos sobre las señales más importantes del sector hoy",
    "early_signals": "tendencias emergentes y señales débiles que pueden crecer",
    "market_shifts": "cambios estructurales en el mercado, movimientos de competidores clave",
    "implicaciones": "qué implica todo esto para Laguardia-Moreira específicamente",
    "oportunidades": "oportunidades concretas que puede aprovechar Laguardia-Moreira",
    "riesgos": "riesgos y amenazas a vigilar",
    "marcas_mencionadas": "lista separada por comas SOLO de marcas comerciales, fabricantes y distribuidores del sector (baño, cerámica, pavimentos, revestimientos, grifería, sanitarios, mobiliario de baño, superficies, ACS y climatización) que aparezcan en las noticias. NO incluyas ferias, eventos, medios, plataformas web, asociaciones, estudios de arquitectura, personas ni empresas de otros sectores, y no añadas aclaraciones entre paréntesis. Si no hay ninguna, devuelve una cadena vacía",
    "temas_clave": "lista separada por comas de los temas principales detectados",
    "recomendacion_dia": "UNA acción concreta y específica que el equipo comercial de Laguardia-Moreira debería hacer hoy basándose en las noticias analizadas",
    "post_linkedin": "borrador de post para la página de empresa de Laguardia-Moreira en LinkedIn, que el departamento de Marketing revisará y adaptará. Elige UNA noticia del día interesante para clientes, interioristas y profesionales de la reforma (tendencias, materiales, diseño, sostenibilidad, normativa). Voz de empresa, cercana y profesional, en primera persona del plural. 120-180 palabras: una primera línea que enganche, el dato o la novedad explicada con hechos que aparezcan en la noticia (sin inventar cifras), por qué importa a quien reforma un baño o una cocina, y una pregunta final para abrir conversación. Termina con la línea 'Fuente: <url de la noticia>' y 3-4 hashtags del sector. No critiques ni compares con competidores y no menciones estrategia interna, oportunidades ni riesgos del informe. Si ninguna noticia del día da para un buen post, devuelve exactamente: 'Hoy no hay una noticia con interés suficiente para un post.'"
  }},
  "insights": [
    {{
      "title": "título corto del insight",
      "summary": "resumen en 2-3 frases",
      "relevance": "alta | media | baja",
      "sources": ["url1", "url2"],
      "tags": ["tag1", "tag2"]
    }}
  ]
}}"""


def _strip_fence(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return raw.strip()


MAX_ARTICLES = 80  # evita respuestas truncadas por límite de tokens


def generate_insights(
    articles: list[NormalizedArticle],
) -> tuple[LaguardiaAnalysis | None, str, list[Insight]]:
    """Devuelve (analysis, raw_news_blob, insights)."""
    if not articles:
        return None, "", []

    # Limitar para evitar que la respuesta de Claude se corte
    articles = articles[:MAX_ARTICLES]

    news_block = "\n\n".join(
        f"[{a.source}] {a.title}\n{a.url}"
        for a in articles
    )

    response = client.messages.create(
        model=settings.claude_model,
        max_tokens=8192,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": USER_PROMPT_TEMPLATE.format(
            news_block=news_block, fecha=date.today().strftime("%d/%m/%Y"))}],
    )

    data = json.loads(_strip_fence(response.content[0].text))

    analysis = LaguardiaAnalysis(**data["analysis"]) if "analysis" in data else None
    # La lista de noticias ya la tenemos: no se le pide a Claude que la vuelva a escribir
    raw_blob = news_block
    insight_list = [Insight(**i) for i in data.get("insights", [])]

    return analysis, raw_blob, insight_list


# ---------------------------------------------------------------------------
# Gabriela Tassile (catering para empresas y eventos privados en Madrid)
# ---------------------------------------------------------------------------

GABRIELA_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "gabriela_tassile.md"
GABRIELA_CONTENT_CHARS = 500  # texto de cada noticia que se envía, además del título

GABRIELA_USER_TEMPLATE = """FECHA DE HOY: {fecha}. Úsala para saber si un evento es futuro y si da tiempo a preparar una propuesta.

NOTICIAS Y TEXTOS:
{news_block}

Devuelve un JSON con esta estructura exacta (sin markdown, JSON puro). Cada campo es texto listo para leer en un correo: frases cortas, un elemento por línea y sin guiones largos.
{{
  "resumen": "máximo 120 palabras. Si hoy hay alguna petición de catering confirmada, empieza por ella. Si no, empieza directamente por lo más útil del día, sin decir que no hay peticiones",
  "oportunidades_inmediatas": "oportunidades a investigar: hasta 3, ordenadas primero por la facilidad real de contratación y después por puntuación. Para cada una: organizador, evento, fecha y lugar, evidencia, proveedor externo (admitido según la fuente, pendiente de verificar o probablemente exclusivo del espacio), puntuación con los cinco criterios y su máximo (ejemplo: Puntuación: 55/100 (tipo de cliente 30/30, necesidad 0/30, cercanía 15/15, fecha 10/15, contacto 0/10)), fuente con enlace y siguiente paso. Si no hay ninguna verificable, escribe exactamente: Hoy no hay eventos con fecha y organizador claros para contactar.",
  "nuevas_organizaciones": "hasta 3. Para cada una: nombre, tipo, señal que lo justifica con su fuente, canal público de contacto si aparece y por qué podría ser un cliente recurrente. Si no hay ninguna, cadena vacía",
  "senales_mercado": "hasta 2, basadas en hechos de las noticias (del sector gastronómico y de eventos o de sus clientes), cada una con lo que implica para Gabriela. Sin suposiciones que la noticia no recoja. Si no hay ninguna, cadena vacía",
  "accion_semana": "lo más interesante de hoy: una sola cosa, la más prometedora del informe, y en una o dos frases por qué. Escríbelo como una observación, no como una orden: nada de imperativos ni de «debería». Si no hay nada que destaque, cadena vacía"
}}"""


def _gabriela_system_prompt() -> str:
    texto = GABRIELA_PROMPT_PATH.read_text(encoding="utf-8").strip()
    return texto + "\n\nResponde siempre en JSON válido."


def _gabriela_news_block(articles: list[NormalizedArticle]) -> str:
    bloques = []
    for a in articles:
        bloque = f"[{a.source}] {a.title}\n{a.url}"
        if a.content:
            bloque += "\n" + a.content[:GABRIELA_CONTENT_CHARS]
        bloques.append(bloque)
    return "\n\n".join(bloques)


def generate_gabriela(
    articles: list[NormalizedArticle],
) -> tuple[GabrielaAnalysis | None, str]:
    """Devuelve (analysis, raw_news_blob) para el informe de Gabriela Tassile."""
    if not articles:
        return None, ""

    articles = articles[:MAX_ARTICLES]
    news_block = _gabriela_news_block(articles)

    response = client.messages.create(
        model=settings.claude_model,
        max_tokens=8192,
        system=_gabriela_system_prompt(),
        messages=[{"role": "user", "content": GABRIELA_USER_TEMPLATE.format(
            news_block=news_block, fecha=date.today().strftime("%d/%m/%Y"))}],
    )

    data = json.loads(_strip_fence(response.content[0].text))
    return _to_gabriela_analysis(data), news_block


_MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def _sin_markdown(texto: str) -> str:
    """Convierte [texto](url) en un enlace normal, porque el correo no entiende Markdown."""
    def cambiar(m: re.Match) -> str:
        etiqueta, url = m.group(1).strip(), m.group(2)
        limpia = re.sub(r"^https?://", "", etiqueta).removeprefix("www.").rstrip("/")
        return url if limpia and limpia in url else f"{etiqueta} ({url})"
    return _MD_LINK.sub(cambiar, texto)


def _to_gabriela_analysis(data: dict) -> GabrielaAnalysis:
    """Acepta texto o listas en cada campo y lo deja todo como texto para el correo."""
    campos = {}
    for campo in GabrielaAnalysis.model_fields:
        valor = data.get(campo, "")
        if isinstance(valor, list):
            valor = "\n".join(
                json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else str(v) for v in valor
            )
        campos[campo] = _sin_markdown(str(valor or "").strip())
    return GabrielaAnalysis(**campos)
