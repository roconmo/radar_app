from fastapi import APIRouter, HTTPException
from app.models.schemas import ArticleOut, ProcessRequest, ProcessResponse
from app.services import normalizer, deduplicator, history, insights

router = APIRouter()

LAGUARDIA = "laguardia"
GABRIELA = "gabriela_tassile"
EMPRESAS = {
    "": LAGUARDIA,
    "laguardia": LAGUARDIA,
    "laguardia_moreira": LAGUARDIA,
    "gabriela_tassile": GABRIELA,
}


def _empresa(valor: str) -> str:
    clave = valor.strip().lower().replace(" ", "_").replace("-", "_")
    if clave not in EMPRESAS:
        raise HTTPException(status_code=400, detail=f"Empresa desconocida: {valor}")
    return EMPRESAS[clave]


@router.post("/process", response_model=ProcessResponse)
def process_articles(request: ProcessRequest):
    empresa = _empresa(request.empresa)
    raw_articles = request.articles
    if not raw_articles:
        raise HTTPException(status_code=400, detail="No se recibieron artículos")

    normalized = normalizer.normalize(raw_articles)
    deduped = deduplicator.deduplicate(normalized)
    checked = history.find_new_articles(deduped)

    new_only = [a for a in checked if a.is_new]

    analysis, analysis_gabriela, insight_list = None, None, []
    if empresa == GABRIELA:
        analysis_gabriela, raw_blob = insights.generate_gabriela(new_only)
    else:
        analysis, raw_blob, insight_list = insights.generate_insights(new_only)

    # Solo cuentan como vistas las noticias analizadas y solo si Claude ha respondido bien.
    # Las que pasan del límite quedan para la siguiente ejecución.
    analizadas = new_only[:insights.MAX_ARTICLES]
    history.mark_seen(analizadas)

    history.save_run(
        articles_received=len(raw_articles),
        articles_after_dedup=len(deduped),
        new_articles=analizadas,
        insights=insight_list,
    )

    return ProcessResponse(
        empresa=empresa,
        articles_received=len(raw_articles),
        articles_after_dedup=len(deduped),
        new_articles=len(new_only),
        analysis=analysis,
        analysis_gabriela=analysis_gabriela,
        raw_news_blob=raw_blob,
        insights=insight_list,
        new_articles_list=[
            ArticleOut(
                title=a.title,
                url=a.url,
                source=a.source,
                published_at=a.published_at.isoformat() if a.published_at else None,
                analizada=i < insights.MAX_ARTICLES,
            )
            for i, a in enumerate(new_only)
        ],
    )
