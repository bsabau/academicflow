from datetime import date

from dagster import AssetExecutionContext, asset

from academicflow.ingestion.arxiv_client import ArxivClient
from academicflow.models import ArxivPaper
from academicflow.pipeline.config import PipelineConfig
from academicflow.pipeline.resources import DbResource
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.repositories import (
    PaperRepository,
    PipelineRunRepository,
    TopicRepository,
)


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


@asset
def fetch_new_papers(
    context: AssetExecutionContext,
    pipeline_config: PipelineConfig,
    db: DbResource,
) -> list[ArxivPaper]:
    """Search ArXiv for the topic."""
    with db.session() as s:
        repo = TopicRepository(s)
        topic = repo.get_by_name(pipeline_config.topic_name)
        if topic is None:
            topic = repo.create(
                pipeline_config.topic_name,
                pipeline_config.topic_keywords,
                operator=pipeline_config.topic_operator,
                search_field=pipeline_config.topic_search_field,
            )
            context.log.info(f"Created topic {topic.name!r} (id={topic.id})")
        categories = list(topic.categories)
        PipelineRunRepository(s).upsert_by_dagster_run_id(
            dagster_run_id=context.run_id,
            topic_id=topic.id,
            status=PipelineStatus.RUNNING,
            source=PipelineSource(pipeline_config.source),
        )

    start_date = _parse_date(pipeline_config.start_date)
    end_date = _parse_date(pipeline_config.end_date)
    papers = ArxivClient().search(
        keywords=pipeline_config.topic_keywords,
        max_results=pipeline_config.max_papers_per_run,
        categories=categories,
        start_date=start_date,
        end_date=end_date,
        operator=pipeline_config.topic_operator,
        field=pipeline_config.topic_search_field,
        log=context.log.warning,
    )
    if start_date or end_date:
        context.log.info(
            f"ArXiv returned {len(papers)} candidate papers "
            f"(window {start_date or '…'} → {end_date or '…'})"
        )
    else:
        context.log.info(f"ArXiv returned {len(papers)} candidate papers")
    return papers


@asset
def filter_processed(
    context: AssetExecutionContext,
    pipeline_config: PipelineConfig,
    db: DbResource,
    fetch_new_papers: list[ArxivPaper],
) -> list[ArxivPaper]:
    """Drop already-attached ArXiv IDs."""
    if not fetch_new_papers:
        return []
    with db.session() as s:
        topic = TopicRepository(s).get_by_name(pipeline_config.topic_name)
        if topic is None:
            raise RuntimeError(
                f"Topic {pipeline_config.topic_name!r} vanished between "
                "fetch_new_papers and filter_processed"
            )
        new_ids = set(
            PaperRepository(s).filter_unattached_arxiv_ids(
                topic.id, [p.arxiv_id for p in fetch_new_papers]
            )
        )
    fresh = [p for p in fetch_new_papers if p.arxiv_id in new_ids]
    context.log.info(
        f"{len(fresh)} new / {len(fetch_new_papers) - len(fresh)} already attached"
    )
    return fresh


@asset
def ensure_paper_rows(
    context: AssetExecutionContext,
    db: DbResource,
    filter_processed: list[ArxivPaper],
) -> list[int]:
    """Ensure a papers row per candidate."""
    saved_ids: list[int] = []
    if not filter_processed:
        return saved_ids

    with db.session() as s:
        papers_repo = PaperRepository(s)
        for paper in filter_processed:
            saved, created = papers_repo.get_or_create_by_arxiv_id(
                arxiv_id=paper.arxiv_id,
                title=paper.title,
                authors=paper.authors,
                abstract=paper.abstract,
                pdf_url=paper.pdf_url,
                published_at=paper.published,
            )
            saved_ids.append(saved.id)
            title = paper.title if len(paper.title) <= 80 else paper.title[:77] + "…"
            context.log.info(
                f"{'Saved' if created else 'Reusing'} {paper.arxiv_id} "
                f"(id={saved.id}) — {title}"
            )
    return saved_ids
