from datetime import UTC, datetime

from dagster import AssetExecutionContext, MetadataValue, asset
from google import genai
from pydantic import BaseModel

from academicflow.ingestion.pdf_cache import fetch as fetch_cached_pdf
from academicflow.ingestion.pdf_chunker import PdfExtractionError, extract_text
from academicflow.ingestion.pdf_downloader import PdfDownloadError
from academicflow.models import ArxivPaper
from academicflow.pipeline.config import PipelineConfig
from academicflow.pipeline.resources import DbResource
from academicflow.processing.agents.contradiction_agent import (
    ContradictionAgent,
    resolve_contradiction_threshold,
)
from academicflow.processing.agents.extraction_agent import ExtractionAgent
from academicflow.processing.chunker import chunk_text
from academicflow.processing.embeddings import (
    embed_text,
    embed_texts,
    resolve_embedding_model,
)
from academicflow.processing.gemini_observability import gemini_context
from academicflow.processing.skills.chunking_skill import ChunkingSkill
from academicflow.processing.skills.contradiction_skill import ContradictionSkill
from academicflow.processing.skills.extraction_skill import ExtractionSkill
from academicflow.processing.skills.gemini import (
    default_gemini_client,
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.processing.skills.gemini_files import (
    GeminiFileRef,
    is_expired,
    upload_pdf,
)
from academicflow.processing.skills.triage_skill import TriageSkill
from academicflow.processing.skills.triage_text_skill import TriageTextSkill
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import Paper, SynthesisEntry
from academicflow.storage.repositories import (
    ChunkRepository,
    ContradictionRepository,
    PaperRepository,
    PaperTopicRepository,
    PipelineRunRepository,
    SynthesisRepository,
    TopicRepository,
)


class ExtractionAgentOutcome(BaseModel):
    synthesis_ids: list[int] = []
    relevant_paper_ids: list[int] = []
    topic_id: int | None = None
    failed_count: int = 0
    input_count: int = 0
    reused_count: int = 0


def _ensure_gemini_file(
    client: genai.Client,
    paper: "Paper",
    repo: PaperRepository,
    pdf_bytes: bytes,
    context: AssetExecutionContext,
) -> GeminiFileRef:
    if (
        paper.gemini_file_uri
        and paper.gemini_file_uploaded_at
        and not is_expired(paper.gemini_file_uploaded_at)
    ):
        return GeminiFileRef(
            uri=paper.gemini_file_uri,
            name=paper.gemini_file_uri.rsplit("/", 1)[-1],
            mime_type="application/pdf",
            uploaded_at=paper.gemini_file_uploaded_at,
        )
    ref = upload_pdf(client, pdf_bytes, display_name=paper.arxiv_id)
    repo.set_gemini_file(paper.id, ref.uri, ref.uploaded_at)
    context.log.info(
        f"paper {paper.arxiv_id}: uploaded to Gemini Files API as {ref.name}"
    )
    return ref


@asset
def run_extraction_agent(
    context: AssetExecutionContext,
    pipeline_config: PipelineConfig,
    db: DbResource,
    ensure_paper_rows: list[int],
) -> ExtractionAgentOutcome:
    """Triage, extract, and save findings."""
    if not ensure_paper_rows:
        return ExtractionAgentOutcome()

    synthesis_ids: list[int] = []
    relevant_paper_ids: list[int] = []
    gemini_client = default_gemini_client()

    with db.session() as s:
        model = resolve_gemini_model(s)
        temperature = resolve_gemini_temperature(s)
        triage = TriageSkill(model=model, temperature=temperature)
        triage_text = TriageTextSkill(model=model, temperature=temperature)
        extraction = ExtractionSkill(model=model, temperature=temperature)
        context.log.info(f"Using Gemini model: {model} (temperature={temperature})")
        topic = TopicRepository(s).get_by_name(pipeline_config.topic_name)
        if topic is None:
            raise RuntimeError(f"Topic {pipeline_config.topic_name!r} not found")
        topic_id = topic.id
        papers_repo = PaperRepository(s)
        paper_topic_repo = PaperTopicRepository(s)
        agent = ExtractionAgent(
            triage, extraction, SynthesisRepository(s), triage_text=triage_text
        )
        triage_text_hits = 0
        triage_pdf_hits = 0
        reused_count = 0
        extracted_count = 0
        failed_count = 0

        for paper_id in ensure_paper_rows:
            paper: Paper | None = papers_repo.get_by_id(paper_id)
            if paper is None:
                continue

            def _lazy_pdf(p: Paper = paper) -> GeminiFileRef:
                cached = fetch_cached_pdf(p.arxiv_id, p.pdf_url or "")
                if not p.pdf_local_path:
                    papers_repo.set_pdf_local_path(p.id, str(cached.path))
                return _ensure_gemini_file(
                    gemini_client, p, papers_repo, cached.bytes_, context
                )

            try:
                with gemini_context(topic_id=topic_id, paper_id=paper.id):
                    result = agent.run(
                        topic_name=topic.name,
                        topic_keywords=list(topic.keywords),
                        paper_id=paper.id,
                        paper_title=paper.title,
                        paper_abstract=paper.abstract or "",
                        pdf=_lazy_pdf,
                    )
            except Exception:
                failed_count += 1
                context.log.exception(
                    f"paper {paper.arxiv_id}: extraction failed — skipping"
                )
                continue
            papers_repo.set_processed(paper.id)
            if result.triage_stage == "text":
                triage_text_hits += 1
            else:
                triage_pdf_hits += 1
            if result.triage.is_relevant:
                paper_topic_repo.attach(paper.id, topic_id)
                relevant_paper_ids.append(paper.id)
                if result.reused:
                    reused_count += 1
                else:
                    extracted_count += 1
            if result.saved_synthesis_id is not None:
                synthesis_ids.append(result.saved_synthesis_id)
                context.log.info(
                    f"paper {paper.arxiv_id}: "
                    f"triage_stage={result.triage_stage}, "
                    f"relevant={result.triage.is_relevant}, "
                    f"reused={result.reused}, "
                    f"conf="
                    f"{result.extraction.confidence if result.extraction else 'n/a'}, "
                    f"attempts={result.attempts}, "
                    f"synth_id={result.saved_synthesis_id}"
                )
            else:
                context.log.info(
                    f"paper {paper.arxiv_id}: not relevant "
                    f"(triage_stage={result.triage_stage}) "
                    f"— {result.triage.reason[:80]}"
                )

    context.add_output_metadata(
        {
            "papers_in": MetadataValue.int(len(ensure_paper_rows)),
            "papers_relevant": MetadataValue.int(len(relevant_paper_ids)),
            "papers_triaged_out": MetadataValue.int(
                len(ensure_paper_rows) - len(relevant_paper_ids)
            ),
            "papers_extracted": MetadataValue.int(extracted_count),
            "papers_reused": MetadataValue.int(reused_count),
            "papers_failed": MetadataValue.int(failed_count),
            "syntheses_saved": MetadataValue.int(len(synthesis_ids)),
            "triage_text_hits": MetadataValue.int(triage_text_hits),
            "triage_pdf_hits": MetadataValue.int(triage_pdf_hits),
        }
    )
    return ExtractionAgentOutcome(
        synthesis_ids=synthesis_ids,
        relevant_paper_ids=relevant_paper_ids,
        topic_id=topic_id,
        failed_count=failed_count,
        input_count=len(ensure_paper_rows),
        reused_count=reused_count,
    )


@asset
def generate_embeddings(
    context: AssetExecutionContext,
    db: DbResource,
    ensure_paper_rows: list[int],
    run_extraction_agent: ExtractionAgentOutcome,
) -> int:
    """Chunk and embed relevant papers."""
    relevant_ids = run_extraction_agent.relevant_paper_ids
    topic_id = run_extraction_agent.topic_id
    triaged_out = len(ensure_paper_rows) - len(relevant_ids)
    if triaged_out > 0:
        context.log.info(
            f"Skipping chunking + embedding for {triaged_out} triage-rejected "
            f"paper(s); processing {len(relevant_ids)} relevant paper(s)."
        )
    if not relevant_ids:
        context.add_output_metadata(
            {
                "total_chunks": MetadataValue.int(0),
                "papers_gemini_native": MetadataValue.int(0),
                "papers_pymupdf_fallback": MetadataValue.int(0),
                "papers_triaged_out": MetadataValue.int(triaged_out),
                "papers_chunks_reused": MetadataValue.int(0),
            }
        )
        return 0

    total = 0
    gemini_native = 0
    fallback = 0
    reused = 0
    gemini_client = default_gemini_client()

    with db.session() as s:
        model = resolve_gemini_model(s)
        temperature = resolve_gemini_temperature(s)
        skill = ChunkingSkill(model=model, temperature=temperature)
        context.log.info(
            f"Chunker model: {model} (temperature={temperature}); "
            f"embedding model: {resolve_embedding_model()}"
        )
        chunks_repo = ChunkRepository(s)
        papers_repo = PaperRepository(s)
        for paper_id in relevant_ids:
            paper = papers_repo.get_by_id(paper_id)
            if paper is None:
                continue
            if chunks_repo.get_by_paper(paper.id):
                reused += 1
                context.log.info(
                    f"paper {paper.arxiv_id}: chunks already exist — reusing"
                )
                continue
            try:
                cached = fetch_cached_pdf(paper.arxiv_id, paper.pdf_url or "")
            except PdfDownloadError as exc:
                context.log.warning(
                    f"Paper {paper.arxiv_id}: PDF unavailable ({exc}) — skipping"
                )
                continue
            if not paper.pdf_local_path:
                papers_repo.set_pdf_local_path(paper.id, str(cached.path))
            pdf_bytes = cached.bytes_

            with gemini_context(topic_id=topic_id, paper_id=paper.id):
                contents: list[str]
                section_names: list[str | None]
                try:
                    file_ref = _ensure_gemini_file(
                        gemini_client, paper, papers_repo, pdf_bytes, context
                    )
                    result = skill.chunk(file_ref)
                    tuples = result.flatten()
                    if not tuples:
                        context.log.info(
                            f"paper {paper.arxiv_id}: "
                            "Gemini chunker returned no paragraphs"
                        )
                        continue
                    section_names = [name for name, _ in tuples]
                    contents = [text for _, text in tuples]
                    gemini_native += 1
                    context.log.info(
                        f"paper {paper.arxiv_id}: Gemini chunker → "
                        f"{len(result.sections)} sections, {len(contents)} paragraphs, "
                        f"conf={result.confidence:.2f}"
                    )
                except Exception as exc:
                    context.log.warning(
                        f"paper {paper.arxiv_id}: Gemini chunking failed "
                        f"({type(exc).__name__}: {exc}) — falling back to pymupdf"
                    )
                    try:
                        text = extract_text(pdf_bytes)
                    except PdfExtractionError as pdf_exc:
                        context.log.warning(
                            f"paper {paper.arxiv_id}: "
                            f"pymupdf fallback also failed: {pdf_exc}"
                        )
                        continue
                    pieces = chunk_text(text)
                    if not pieces:
                        continue
                    contents = [c.content for c in pieces]
                    section_names = [None] * len(contents)
                    fallback += 1

                vecs = embed_texts(contents, log=context.log.warning)
                chunks_repo.save_many(paper.id, contents, vecs, section_names)
                total += len(contents)

    context.add_output_metadata(
        {
            "total_chunks": MetadataValue.int(total),
            "papers_gemini_native": MetadataValue.int(gemini_native),
            "papers_pymupdf_fallback": MetadataValue.int(fallback),
            "papers_triaged_out": MetadataValue.int(triaged_out),
            "papers_chunks_reused": MetadataValue.int(reused),
        }
    )
    return total


@asset
def run_contradiction_agent(
    context: AssetExecutionContext,
    db: DbResource,
    run_extraction_agent: ExtractionAgentOutcome,
) -> int:
    """Arbitrate contradictions."""
    synthesis_ids = run_extraction_agent.synthesis_ids
    topic_id = run_extraction_agent.topic_id
    if not synthesis_ids or topic_id is None:
        return 0

    saved = 0
    failed = 0
    with db.session() as s:
        model = resolve_gemini_model(s)
        temperature = resolve_gemini_temperature(s)
        threshold = resolve_contradiction_threshold(s)
        skill = ContradictionSkill(model=model, temperature=temperature)
        context.log.info(
            f"Using Gemini model: {model} (temperature={temperature}, "
            f"similarity_threshold={threshold:.2f})"
        )
        syn_repo = SynthesisRepository(s)
        con_repo = ContradictionRepository(s)
        paper_repo = PaperRepository(s)
        agent = ContradictionAgent(
            skill,
            syn_repo,
            con_repo,
            paper_repo,
            embed_fn=embed_text,
            similarity_threshold=threshold,
        )
        for entry_id in synthesis_ids:
            entry: SynthesisEntry | None = s.get(SynthesisEntry, entry_id)
            if entry is None:
                continue
            try:
                with gemini_context(topic_id=topic_id, paper_id=entry.paper_id):
                    result = agent.run(entry, topic_id=topic_id)
            except Exception:
                failed += 1
                context.log.exception(
                    f"entry {entry_id}: contradiction arbitration failed — skipping"
                )
                continue
            new_saves = sum(1 for p in result.pairs if p.saved_contradiction_id)
            saved += new_saves
            context.log.info(
                f"entry {entry.id}: candidates={result.candidates_found} "
                f"saved={new_saves}"
            )

    context.add_output_metadata(
        {
            "entries_in": MetadataValue.int(len(synthesis_ids)),
            "entries_failed": MetadataValue.int(failed),
            "contradictions_saved": MetadataValue.int(saved),
        }
    )
    return saved


@asset
def log_pipeline_run(
    context: AssetExecutionContext,
    pipeline_config: PipelineConfig,
    db: DbResource,
    fetch_new_papers: list[ArxivPaper],
    ensure_paper_rows: list[int],
    run_extraction_agent: ExtractionAgentOutcome,
    generate_embeddings: int,
    run_contradiction_agent: int,
) -> int:
    """Log the pipeline run summary."""
    with db.session() as s:
        topic = TopicRepository(s).get_by_name(pipeline_config.topic_name)
        if topic is None:
            raise RuntimeError(f"Topic {pipeline_config.topic_name!r} not found")
        failed = run_extraction_agent.failed_count
        total = run_extraction_agent.input_count
        if total > 0 and failed == total:
            status = PipelineStatus.FAILED
        elif failed > 0:
            status = PipelineStatus.PARTIAL
        else:
            status = PipelineStatus.SUCCESS
        run = PipelineRunRepository(s).upsert_by_dagster_run_id(
            dagster_run_id=context.run_id,
            topic_id=topic.id,
            status=status,
            source=PipelineSource(pipeline_config.source),
            papers_scanned=len(fetch_new_papers),
            papers_added=len(run_extraction_agent.relevant_paper_ids),
            papers_failed=run_extraction_agent.failed_count,
            papers_reused=run_extraction_agent.reused_count,
            finished_at=datetime.now(UTC),
        )
        context.log.info(
            f"pipeline_run id={run.id} scanned={len(fetch_new_papers)} "
            f"presented={len(ensure_paper_rows)} "
            f"attached={len(run_extraction_agent.relevant_paper_ids)} "
            f"synth={len(run_extraction_agent.synthesis_ids)} "
            f"chunks={generate_embeddings} contradictions={run_contradiction_agent}"
        )
        return run.id
