from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import (
    Chunk,
    Contradiction,
    LiteratureReview,
    Paper,
    PaperSynthesis,
    PaperTheme,
    PaperTopic,
    PipelineRun,
    SynthesisEntry,
    Theme,
    ThemeSynthesis,
    Topic,
)
from academicflow.storage.repositories import PaperRepository, ThemeRepository


class TopicStats(BaseModel):
    topic_id: int
    name: str
    keywords: list[str]
    categories: list[str]
    paper_count: int
    synthesis_count: int
    contradiction_count: int
    last_backfill_start: date | None = None
    last_backfill_end: date | None = None
    last_backfill_cap: int | None = None
    is_paused: bool = False
    operator: str = "or"
    search_field: str = "all"


class MatrixRow(BaseModel):
    entry_id: int
    paper_id: int
    arxiv_id: str
    title: str
    authors: list[str] = []
    published_at: datetime | None = None
    methodology: str | None = None
    findings: str | None = None
    limitations: str | None = None
    confidence_score: float | None = None
    is_human_verified: bool = False
    contradiction_count: int = 0


class PaperDetail(BaseModel):
    id: int
    arxiv_id: str
    title: str
    authors: list[str] = []


class SynthesisMatrixPaperRow(BaseModel):
    id: int
    arxiv_id: str
    title: str
    methodology: str | None = None
    findings: str | None = None
    limitations: str | None = None


class PaperPick(BaseModel):
    id: int
    arxiv_id: str
    title: str
    is_in_verified_theme: bool = False
    is_lm_approved: bool = False


class EvidenceChunkRow(BaseModel):
    chunk_id: int
    paper_id: int
    arxiv_id: str
    paper_title: str
    chunk_index: int
    section_name: str | None
    content: str
    similarity: float


class ContradictionRow(BaseModel):
    contradiction_id: int
    other_paper_id: int
    other_arxiv_id: str
    other_title: str
    description: str | None = None
    similarity_score: float | None = None
    is_confirmed: bool | None = None
    detection_method: str | None = None


class PipelineRunRow(BaseModel):
    run_id: int
    status: PipelineStatus | str
    source: PipelineSource | str = PipelineSource.SCHEDULED
    dagster_run_id: str | None = None
    papers_scanned: int
    papers_added: int
    papers_failed: int = 0
    papers_reused: int = 0
    started_at: datetime
    finished_at: datetime | None = None


def list_all_topic_stats(session: Session) -> list[TopicStats]:
    topics = list(session.scalars(select(Topic).order_by(Topic.id)))
    if not topics:
        return []

    paper_counts: dict[int, int] = {
        r.topic_id: int(r.total)
        for r in session.execute(
            select(PaperTopic.topic_id, func.count().label("total")).group_by(
                PaperTopic.topic_id
            )
        )
    }
    synthesis_counts: dict[int, int] = {
        r.topic_id: int(r.total)
        for r in session.execute(
            select(PaperTopic.topic_id, func.count().label("total"))
            .select_from(SynthesisEntry)
            .join(PaperTopic, PaperTopic.paper_id == SynthesisEntry.paper_id)
            .group_by(PaperTopic.topic_id)
        )
    }
    contradiction_counts: dict[int, int] = {
        r.topic_id: int(r.total)
        for r in session.execute(
            select(Contradiction.topic_id, func.count().label("total")).group_by(
                Contradiction.topic_id
            )
        )
    }

    return [
        TopicStats(
            topic_id=t.id,
            name=t.name,
            keywords=list(t.keywords),
            categories=list(t.categories),
            paper_count=paper_counts.get(t.id, 0),
            synthesis_count=synthesis_counts.get(t.id, 0),
            contradiction_count=contradiction_counts.get(t.id, 0),
            last_backfill_start=t.last_backfill_start,
            last_backfill_end=t.last_backfill_end,
            last_backfill_cap=t.last_backfill_cap,
            is_paused=t.is_paused,
            operator=t.operator,
            search_field=t.search_field,
        )
        for t in topics
    ]


def get_paper_detail(session: Session, paper_id: int) -> PaperDetail | None:
    paper = session.get(Paper, paper_id)
    if paper is None:
        return None
    return PaperDetail(
        id=paper.id,
        arxiv_id=paper.arxiv_id,
        title=paper.title,
        authors=list(paper.authors) if paper.authors else [],
    )


def list_matrix_rows(session: Session, topic_id: int) -> list[MatrixRow]:
    stmt = (
        select(SynthesisEntry, Paper, PaperTopic.is_human_verified)
        .join(Paper, Paper.id == SynthesisEntry.paper_id)
        .join(PaperTopic, PaperTopic.paper_id == Paper.id)
        .where(PaperTopic.topic_id == topic_id)
        .order_by(SynthesisEntry.id)
    )
    rows = session.execute(stmt).all()
    contra_counts = _contradiction_counts_by_paper(session, topic_id)
    return [
        MatrixRow(
            entry_id=entry.id,
            paper_id=paper.id,
            arxiv_id=paper.arxiv_id,
            title=paper.title,
            authors=list(paper.authors) if paper.authors else [],
            published_at=paper.published_at,
            methodology=entry.methodology,
            findings=entry.findings,
            limitations=entry.limitations,
            confidence_score=entry.confidence_score,
            is_human_verified=bool(is_verified),
            contradiction_count=contra_counts.get(paper.id, 0),
        )
        for entry, paper, is_verified in rows
    ]


def list_synthesis_matrix_papers(
    session: Session, topic_id: int
) -> list[SynthesisMatrixPaperRow]:
    papers = PaperRepository(session).get_by_topic_verified(topic_id)
    if not papers:
        return []
    paper_ids = [p.id for p in papers]
    entries = (
        session.execute(
            select(SynthesisEntry).where(SynthesisEntry.paper_id.in_(paper_ids))
        )
        .scalars()
        .all()
    )
    by_paper = {e.paper_id: e for e in entries}
    rows: list[SynthesisMatrixPaperRow] = []
    for p in papers:
        entry = by_paper.get(p.id)
        rows.append(
            SynthesisMatrixPaperRow(
                id=p.id,
                arxiv_id=p.arxiv_id,
                title=p.title,
                methodology=entry.methodology if entry else None,
                findings=entry.findings if entry else None,
                limitations=entry.limitations if entry else None,
            )
        )
    return rows


def list_review_picker_papers(
    session: Session,
    topic_id: int,
    verified_theme_paper_ids: set[int],
    lm_approved_paper_ids: set[int],
) -> list[PaperPick]:
    return [
        PaperPick(
            id=p.id,
            arxiv_id=p.arxiv_id,
            title=p.title,
            is_in_verified_theme=p.id in verified_theme_paper_ids,
            is_lm_approved=p.id in lm_approved_paper_ids,
        )
        for p in PaperRepository(session).get_by_topic(topic_id)
    ]


class ReviewContributorPaper(BaseModel):
    arxiv_id: str
    title: str


class ReviewContributors(BaseModel):
    papers: list[ReviewContributorPaper] = []
    theme_names: list[str] = []


def review_contributors(
    session: Session, topic_id: int, paper_ids: list[int], theme_ids: list[int]
) -> ReviewContributors:
    papers = PaperRepository(session).get_by_ids(paper_ids) if paper_ids else []
    theme_names: list[str] = []
    if theme_ids:
        wanted = set(theme_ids)
        name_by_id = {
            t.id: t.name
            for t in ThemeRepository(session).get_by_topic(topic_id)
            if t.id in wanted
        }
        theme_names = [name_by_id[tid] for tid in theme_ids if tid in name_by_id]
    return ReviewContributors(
        papers=[
            ReviewContributorPaper(arxiv_id=p.arxiv_id, title=p.title) for p in papers
        ],
        theme_names=theme_names,
    )


def _contradiction_counts_by_paper(session: Session, topic_id: int) -> dict[int, int]:
    out: dict[int, int] = {}
    rows: Sequence[Contradiction] = session.scalars(
        select(Contradiction).where(Contradiction.topic_id == topic_id)
    ).all()
    for c in rows:
        out[c.paper_a_id] = out.get(c.paper_a_id, 0) + 1
        out[c.paper_b_id] = out.get(c.paper_b_id, 0) + 1
    return out


def top_evidence_chunks(
    session: Session, topic_id: int, query_embedding: list[float], limit: int = 3
) -> list[EvidenceChunkRow]:
    similarity = (1 - Chunk.embedding.cosine_distance(query_embedding)).label(
        "similarity"
    )
    stmt = (
        select(Chunk, Paper, similarity)
        .join(Paper, Paper.id == Chunk.paper_id)
        .join(PaperTopic, PaperTopic.paper_id == Paper.id)
        .where(PaperTopic.topic_id == topic_id)
        .where(Chunk.embedding.is_not(None))
        .order_by(similarity.desc())
        .limit(limit)
    )
    out: list[EvidenceChunkRow] = []
    for chunk, paper, sim in session.execute(stmt).all():
        out.append(
            EvidenceChunkRow(
                chunk_id=chunk.id,
                paper_id=paper.id,
                arxiv_id=paper.arxiv_id,
                paper_title=paper.title,
                chunk_index=chunk.chunk_index,
                section_name=chunk.section_name,
                content=chunk.content,
                similarity=float(sim),
            )
        )
    return out


def contradictions_for_paper(
    session: Session, topic_id: int, paper_id: int
) -> list[ContradictionRow]:
    stmt = (
        select(Contradiction)
        .where(
            Contradiction.topic_id == topic_id,
            (Contradiction.paper_a_id == paper_id)
            | (Contradiction.paper_b_id == paper_id),
        )
        .order_by(Contradiction.id)
    )
    rows = list(session.scalars(stmt))
    other_ids = {
        c.paper_b_id if c.paper_a_id == paper_id else c.paper_a_id for c in rows
    }
    if not other_ids:
        return []
    others: dict[int, Paper] = {
        p.id: p for p in session.scalars(select(Paper).where(Paper.id.in_(other_ids)))
    }
    out: list[ContradictionRow] = []
    for c in rows:
        other_id = c.paper_b_id if c.paper_a_id == paper_id else c.paper_a_id
        other = others.get(other_id)
        if other is None:
            continue
        out.append(
            ContradictionRow(
                contradiction_id=c.id,
                other_paper_id=other.id,
                other_arxiv_id=other.arxiv_id,
                other_title=other.title,
                description=c.description,
                similarity_score=c.similarity_score,
                is_confirmed=c.is_confirmed,
                detection_method=c.detection_method,
            )
        )
    return out


def paper_ids_in_verified_themes(
    paper_themes: Sequence[PaperTheme], verified_theme_ids: set[int]
) -> set[int]:
    return {pt.paper_id for pt in paper_themes if pt.theme_id in verified_theme_ids}


def list_pipeline_runs(
    session: Session, topic_id: int, limit: int = 20
) -> list[PipelineRunRow]:
    stmt = (
        select(PipelineRun)
        .where(PipelineRun.topic_id == topic_id)
        .order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc())
        .limit(limit)
    )
    return [
        PipelineRunRow(
            run_id=r.id,
            status=r.status,
            source=r.source,
            dagster_run_id=r.dagster_run_id,
            papers_scanned=r.papers_scanned,
            papers_added=r.papers_added,
            papers_failed=r.papers_failed,
            papers_reused=r.papers_reused,
            started_at=r.started_at,
            finished_at=r.finished_at,
        )
        for r in session.scalars(stmt)
    ]


class TopicSummary(BaseModel):
    topic_id: int
    name: str
    paper_count: int
    papers_last_30d: int
    last_paper_at: datetime | None
    last_run_status: str | None
    last_run_at: datetime | None
    synthesis_total: int
    synthesis_approved: int
    themes_total: int
    themes_verified: int
    contradiction_count: int
    sparkline_28d: list[int]


class DailyLandingRow(BaseModel):
    day: datetime
    topic_name: str
    paper_count: int


class RunOutcomeCounts(BaseModel):
    success: int = 0
    failed: int = 0
    canceled: int = 0
    in_flight: int = 0

    @property
    def total(self) -> int:
        return self.success + self.failed + self.canceled + self.in_flight


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _sparkline_buckets(
    rows: Sequence[tuple[datetime, int]], anchor: datetime, days: int
) -> list[int]:
    buckets = {row[0].date(): int(row[1]) for row in rows}
    start = anchor.date() - timedelta(days=days - 1)
    return [buckets.get(start + timedelta(days=i), 0) for i in range(days)]


def list_topic_summaries(session: Session) -> list[TopicSummary]:
    now = _now_utc()
    horizon_30d = now - timedelta(days=30)
    sparkline_window = 28
    horizon_28d = now - timedelta(days=sparkline_window)

    topics = list(session.scalars(select(Topic).order_by(Topic.name)))
    if not topics:
        return []

    paper_rows = session.execute(
        select(
            PaperTopic.topic_id,
            func.count().label("total"),
            func.count().filter(Paper.created_at >= horizon_30d).label("last_30d"),
            func.max(Paper.created_at).label("last_at"),
        )
        .join(Paper, Paper.id == PaperTopic.paper_id)
        .group_by(PaperTopic.topic_id)
    ).all()
    paper_total: dict[int, int] = {r.topic_id: int(r.total) for r in paper_rows}
    paper_last_30d: dict[int, int] = {r.topic_id: int(r.last_30d) for r in paper_rows}
    last_paper_at: dict[int, datetime | None] = {
        r.topic_id: r.last_at for r in paper_rows
    }

    syn_rows = session.execute(
        select(
            PaperTopic.topic_id,
            func.count().label("total"),
            func.count()
            .filter(PaperTopic.is_human_verified.is_(True))
            .label("approved"),
        )
        .join(SynthesisEntry, SynthesisEntry.paper_id == PaperTopic.paper_id)
        .group_by(PaperTopic.topic_id)
    ).all()
    synthesis_total: dict[int, int] = {r.topic_id: int(r.total) for r in syn_rows}
    synthesis_approved: dict[int, int] = {r.topic_id: int(r.approved) for r in syn_rows}

    theme_rows = session.execute(
        select(
            Theme.topic_id,
            func.count().label("total"),
            func.count().filter(Theme.is_human_verified.is_(True)).label("verified"),
        ).group_by(Theme.topic_id)
    ).all()
    themes_total: dict[int, int] = {r.topic_id: int(r.total) for r in theme_rows}
    themes_verified: dict[int, int] = {r.topic_id: int(r.verified) for r in theme_rows}

    contra_rows = session.execute(
        select(Contradiction.topic_id, func.count().label("total")).group_by(
            Contradiction.topic_id
        )
    ).all()
    contradiction_count: dict[int, int] = {
        r.topic_id: int(r.total) for r in contra_rows
    }

    last_run_rows = session.execute(
        select(
            PipelineRun.topic_id,
            PipelineRun.status,
            PipelineRun.started_at,
        )
        .distinct(PipelineRun.topic_id)
        .order_by(
            PipelineRun.topic_id,
            PipelineRun.started_at.desc(),
            PipelineRun.id.desc(),
        )
    ).all()
    last_run: dict[int, tuple[str, datetime]] = {
        r.topic_id: (r.status, r.started_at) for r in last_run_rows
    }

    spark_rows = session.execute(
        select(
            PaperTopic.topic_id,
            func.date_trunc("day", Paper.created_at).label("day"),
            func.count().label("n"),
        )
        .join(Paper, Paper.id == PaperTopic.paper_id)
        .where(Paper.created_at >= horizon_28d)
        .group_by(PaperTopic.topic_id, "day")
    ).all()
    spark_by_topic: dict[int, list[tuple[datetime, int]]] = {}
    for r in spark_rows:
        spark_by_topic.setdefault(r.topic_id, []).append((r.day, r.n))

    out: list[TopicSummary] = []
    for topic in topics:
        tid = topic.id
        run_pair = last_run.get(tid)
        out.append(
            TopicSummary(
                topic_id=tid,
                name=topic.name,
                paper_count=paper_total.get(tid, 0),
                papers_last_30d=paper_last_30d.get(tid, 0),
                last_paper_at=last_paper_at.get(tid),
                last_run_status=run_pair[0] if run_pair else None,
                last_run_at=run_pair[1] if run_pair else None,
                synthesis_total=synthesis_total.get(tid, 0),
                synthesis_approved=synthesis_approved.get(tid, 0),
                themes_total=themes_total.get(tid, 0),
                themes_verified=themes_verified.get(tid, 0),
                contradiction_count=contradiction_count.get(tid, 0),
                sparkline_28d=_sparkline_buckets(
                    spark_by_topic.get(tid, []), now, sparkline_window
                ),
            )
        )
    return out


def daily_landings_by_topic(session: Session, days: int = 30) -> list[DailyLandingRow]:
    horizon = _now_utc() - timedelta(days=days)
    stmt = (
        select(
            func.date_trunc("day", Paper.created_at).label("day"),
            Topic.name.label("topic_name"),
            func.count().label("paper_count"),
        )
        .join(PaperTopic, PaperTopic.paper_id == Paper.id)
        .join(Topic, Topic.id == PaperTopic.topic_id)
        .where(Paper.created_at >= horizon)
        .group_by("day", Topic.name)
        .order_by("day", Topic.name)
    )
    rows = session.execute(stmt).all()
    return [
        DailyLandingRow(
            day=r.day, topic_name=r.topic_name, paper_count=int(r.paper_count)
        )
        for r in rows
    ]


def pipeline_run_outcomes(session: Session, days: int = 30) -> RunOutcomeCounts:
    horizon = _now_utc() - timedelta(days=days)
    rows = session.execute(
        select(PipelineRun.status, func.count())
        .where(PipelineRun.started_at >= horizon)
        .group_by(PipelineRun.status)
    ).all()
    counts = RunOutcomeCounts()
    for status, n in rows:
        bucket = (status or "").lower()
        if bucket == PipelineStatus.SUCCESS:
            counts.success = int(n)
        elif bucket == PipelineStatus.FAILED:
            counts.failed = int(n)
        elif bucket in (PipelineStatus.CANCELED, "cancelled"):
            counts.canceled += int(n)
        else:
            counts.in_flight += int(n)
    return counts


class ThemeStaleness(BaseModel):
    matrix_synth_stale: bool = False
    lit_review_stale: bool = False


def theme_staleness(session: Session, topic_id: int) -> ThemeStaleness:
    latest_theme_edit: datetime | None = session.scalar(
        select(func.max(Theme.updated_at)).where(Theme.topic_id == topic_id)
    )
    if latest_theme_edit is None:
        return ThemeStaleness()

    theme_synth_min: datetime | None = session.scalar(
        select(func.min(ThemeSynthesis.generated_at))
        .join(Theme, Theme.id == ThemeSynthesis.theme_id)
        .where(Theme.topic_id == topic_id)
    )
    paper_synth_min: datetime | None = session.scalar(
        select(func.min(PaperSynthesis.generated_at)).where(
            PaperSynthesis.topic_id == topic_id
        )
    )
    matrix_synth_min = _earliest(theme_synth_min, paper_synth_min)
    matrix_synth_stale = (
        matrix_synth_min is not None and latest_theme_edit > matrix_synth_min
    )

    latest_review: datetime | None = session.scalar(
        select(func.max(LiteratureReview.generated_at)).where(
            LiteratureReview.topic_id == topic_id
        )
    )
    lit_review_stale = latest_review is not None and latest_theme_edit > latest_review

    return ThemeStaleness(
        matrix_synth_stale=matrix_synth_stale,
        lit_review_stale=lit_review_stale,
    )


def _earliest(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)


class GeminiCallRow(BaseModel):
    id: int
    skill_class: str
    model: str
    topic_id: int | None
    topic_name: str | None
    paper_id: int | None
    arxiv_id: str | None
    latency_ms: int
    prompt_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    success: bool
    error_message: str | None
    created_at: datetime
    prompt_text: str | None = None
    response_text: str | None = None


class GeminiSkillSummary(BaseModel):
    skill_class: str
    calls: int
    failures: int
    total_tokens: int
    avg_latency_ms: float


class DailyGeminiCallRow(BaseModel):
    day: datetime
    skill_class: str
    calls: int


def list_recent_gemini_calls(
    session: Session,
    limit: int = 100,
    *,
    skill_class: str | None = None,
    success: bool | None = None,
    topic_id: int | None = None,
    hours: int | None = None,
    traced_only: bool = False,
) -> list[GeminiCallRow]:
    from academicflow.storage.models import GeminiCall

    stmt = (
        select(GeminiCall, Topic.name, Paper.arxiv_id)
        .outerjoin(Topic, Topic.id == GeminiCall.topic_id)
        .outerjoin(Paper, Paper.id == GeminiCall.paper_id)
        .order_by(GeminiCall.created_at.desc(), GeminiCall.id.desc())
        .limit(limit)
    )
    if skill_class:
        stmt = stmt.where(GeminiCall.skill_class == skill_class)
    if success is not None:
        stmt = stmt.where(GeminiCall.success.is_(success))
    if topic_id is not None:
        stmt = stmt.where(GeminiCall.topic_id == topic_id)
    if hours is not None:
        stmt = stmt.where(GeminiCall.created_at >= _now_utc() - timedelta(hours=hours))
    if traced_only:
        stmt = stmt.where(
            GeminiCall.prompt_text.isnot(None) | GeminiCall.response_text.isnot(None)
        )

    out: list[GeminiCallRow] = []
    for call, topic_name, arxiv_id in session.execute(stmt).all():
        out.append(
            GeminiCallRow(
                id=call.id,
                skill_class=call.skill_class,
                model=call.model,
                topic_id=call.topic_id,
                topic_name=topic_name,
                paper_id=call.paper_id,
                arxiv_id=arxiv_id,
                latency_ms=call.latency_ms,
                prompt_tokens=call.prompt_tokens,
                output_tokens=call.output_tokens,
                total_tokens=call.total_tokens,
                success=call.success,
                error_message=call.error_message,
                created_at=call.created_at,
                prompt_text=call.prompt_text,
                response_text=call.response_text,
            )
        )
    return out


def list_gemini_skill_classes(session: Session, hours: int = 24 * 7) -> list[str]:
    from academicflow.storage.models import GeminiCall

    horizon = _now_utc() - timedelta(hours=hours)
    stmt = (
        select(GeminiCall.skill_class)
        .where(GeminiCall.created_at >= horizon)
        .group_by(GeminiCall.skill_class)
        .order_by(GeminiCall.skill_class)
    )
    return [r[0] for r in session.execute(stmt).all()]


def gemini_summary_by_skill(
    session: Session, days: int = 7
) -> list[GeminiSkillSummary]:
    from sqlalchemy import case

    from academicflow.storage.models import GeminiCall

    horizon = _now_utc() - timedelta(days=days)
    stmt = (
        select(
            GeminiCall.skill_class,
            func.count(GeminiCall.id).label("calls"),
            func.coalesce(
                func.sum(case((GeminiCall.success.is_(False), 1), else_=0)), 0
            ).label("failures"),
            func.coalesce(func.sum(GeminiCall.total_tokens), 0).label("total_tokens"),
            func.coalesce(func.avg(GeminiCall.latency_ms), 0).label("avg_latency_ms"),
        )
        .where(GeminiCall.created_at >= horizon)
        .group_by(GeminiCall.skill_class)
        .order_by(func.count(GeminiCall.id).desc())
    )
    return [
        GeminiSkillSummary(
            skill_class=r.skill_class,
            calls=int(r.calls or 0),
            failures=int(r.failures or 0),
            total_tokens=int(r.total_tokens or 0),
            avg_latency_ms=float(r.avg_latency_ms or 0),
        )
        for r in session.execute(stmt).all()
    ]


def daily_gemini_calls(session: Session, days: int = 14) -> list[DailyGeminiCallRow]:
    from academicflow.storage.models import GeminiCall

    horizon = _now_utc() - timedelta(days=days)
    stmt = (
        select(
            func.date_trunc("day", GeminiCall.created_at).label("day"),
            GeminiCall.skill_class.label("skill_class"),
            func.count(GeminiCall.id).label("calls"),
        )
        .where(GeminiCall.created_at >= horizon)
        .group_by("day", GeminiCall.skill_class)
        .order_by("day", GeminiCall.skill_class)
    )
    return [
        DailyGeminiCallRow(day=r.day, skill_class=r.skill_class, calls=int(r.calls))
        for r in session.execute(stmt).all()
    ]
