from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.literature_review_agent import (
    LiteratureReviewAgent,
    _year_from_arxiv_id,
)
from academicflow.processing.skills.literature_review_skill import (
    LiteratureReviewInput,
    LiteratureReviewResult,
    LiteratureReviewSections,
    LiteratureReviewSkill,
    PaperReference,
    ThemeForReview,
    ThemeSection,
    _assemble_markdown,
)
from academicflow.storage.models import LiteratureReview, Paper, Topic
from academicflow.storage.repositories import (
    LiteratureReviewRepository,
    PaperRepository,
    ThemeRepository,
    TopicRepository,
)


def _fake_genai_client(parsed_obj: object) -> MagicMock:
    response = MagicMock()
    response.parsed = parsed_obj
    response.text = "<unused>"
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_skill_inlines_themes_and_references() -> None:
    parsed = LiteratureReviewSections(
        title="Literature Review: RLHF",
        abstract="State of RLHF [Smith et al., 2024].",
        introduction="Frames the topic.",
        themes=[ThemeSection(name="DPO", body="DPO body [Smith et al., 2024].")],
        discussion="Tensions.",
        conclusion="Summary.",
        references=[
            "Smith, J. (2024). *Direct Preference Optimization*. arXiv:2305.18290."
        ],
    )
    fake = _fake_genai_client(parsed)
    skill = LiteratureReviewSkill(client=fake)

    out = skill.generate(
        LiteratureReviewInput(
            topic_name="RLHF",
            topic_keywords=["rlhf"],
            themes=[
                ThemeForReview(
                    name="DPO",
                    description="direct preference",
                    paper_contributions=[(1, "introduces DPO")],
                )
            ],
            papers=[
                PaperReference(
                    paper_id=1,
                    title="Direct Preference Optimization",
                    authors=["Smith", "Doe"],
                    year=2024,
                    arxiv_id="2305.18290",
                )
            ],
        )
    )
    assert out.title.startswith("Literature Review")
    assert "# Literature Review: RLHF\n\n## Abstract" in out.content_md
    assert "\n\n## 2. DPO\n\n" in out.content_md
    assert "\n\n## 3. Discussion\n\n" in out.content_md
    assert "\n\n## References\n\n- Smith" in out.content_md
    kwargs = fake.models.generate_content.call_args.kwargs
    system_prompt, user_content = kwargs["contents"]
    assert "Literature Review Skill" in system_prompt
    assert "Topic: RLHF" in user_content
    assert "paper_id=1" in user_content
    assert "introduces DPO" in user_content
    assert "Direct Preference Optimization" in user_content
    assert "2305.18290" in user_content
    assert kwargs["config"].response_schema is LiteratureReviewSections


def test_assemble_markdown_separates_block_elements() -> None:
    md = _assemble_markdown(
        LiteratureReviewSections(
            title="t",
            abstract="a",
            introduction="i",
            themes=[
                ThemeSection(name="One", body="b1"),
                ThemeSection(name="Two", body="b2"),
            ],
            discussion="d",
            conclusion="c",
            references=["ref-a", "- ref-b"],
        )
    )
    assert md.startswith("# t\n\n## Abstract\n\na\n\n## 1. Introduction\n\ni\n\n")
    assert "\n\n## 2. One\n\nb1\n\n## 3. Two\n\nb2\n\n" in md
    assert (
        "\n\n## 4. Discussion\n\nd\n\n## 5. Conclusion\n\nc\n\n## References\n\n" in md
    )
    assert md.endswith("- ref-a\n- ref-b\n")


def test_year_from_modern_arxiv_id() -> None:
    assert _year_from_arxiv_id("2305.18290") == 2023


def test_year_from_legacy_arxiv_id() -> None:
    assert _year_from_arxiv_id("cs.LG/9905001") == 1999


def test_year_from_garbage_returns_none() -> None:
    assert _year_from_arxiv_id("garbage") is None


def _seed_topic_with_themes(session: Session) -> tuple[Topic, list[Paper]]:
    from academicflow.storage.models import PaperTheme, Theme

    topic = Topic(name="RLHF", keywords=["rlhf"])
    session.add(topic)
    session.flush()

    from academicflow.storage.repositories import PaperTopicRepository

    pt_repo = PaperTopicRepository(session)
    papers: list[Paper] = []
    for i in range(2):
        p = Paper(
            arxiv_id=f"2305.{i:05d}",
            title=f"Paper {i}",
            authors=["Smith", "Doe"],
        )
        session.add(p)
        session.flush()
        pt_repo.attach(p.id, topic.id)
        papers.append(p)

    for tname in ("theme-a", "theme-b"):
        theme = Theme(
            topic_id=topic.id,
            name=tname,
            description="d",
            is_human_verified=True,
        )
        session.add(theme)
        session.flush()
        for p in papers:
            session.add(
                PaperTheme(
                    paper_id=p.id, theme_id=theme.id, contribution=f"{tname}/{p.id}"
                )
            )
    session.flush()
    return topic, papers


def test_agent_persists_review_and_returns_dto(db_session: Session) -> None:
    topic, papers = _seed_topic_with_themes(db_session)
    skill = MagicMock()
    skill.generate.return_value = LiteratureReviewResult(
        title="Literature Review: RLHF",
        content_md="# Literature Review: RLHF\n\nbody",
    )

    agent = LiteratureReviewAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="gemini-3.1-flash-lite",
    )

    doc = agent.generate_for_topic(topic.id)
    assert doc.title.startswith("Literature Review")
    assert doc.paper_count == len(papers)
    assert doc.theme_count == 2
    assert doc.model_used == "gemini-3.1-flash-lite"
    assert set(doc.paper_ids) == {p.id for p in papers}
    assert len(doc.theme_ids) == 2

    persisted = db_session.get(LiteratureReview, doc.id)
    assert persisted is not None
    assert persisted.content_md.startswith("# Literature Review")
    assert {rp.paper_id for rp in persisted.review_papers} == {p.id for p in papers}
    assert len(persisted.review_themes) == 2

    payload: LiteratureReviewInput = skill.generate.call_args.args[0]
    assert isinstance(payload, LiteratureReviewInput)
    assert {t.name for t in payload.themes} == {"theme-a", "theme-b"}
    assert {p.paper_id for p in payload.papers} == {p.id for p in papers}


def test_agent_narrows_to_selected_papers(db_session: Session) -> None:
    topic, papers = _seed_topic_with_themes(db_session)
    keep = papers[0]
    skill = MagicMock()
    skill.generate.return_value = LiteratureReviewResult(title="t", content_md="# t")

    agent = LiteratureReviewAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="m",
    )

    doc = agent.generate_for_topic(topic.id, paper_ids=[keep.id])
    assert doc.paper_count == 1
    assert doc.paper_ids == [keep.id]
    payload: LiteratureReviewInput = skill.generate.call_args.args[0]
    assert [p.paper_id for p in payload.papers] == [keep.id]
    for theme in payload.themes:
        for paper_id, _ in theme.paper_contributions:
            assert paper_id == keep.id


def test_agent_raises_when_no_themes(db_session: Session) -> None:
    topic = Topic(name="t", keywords=[])
    db_session.add(topic)
    db_session.flush()
    from academicflow.storage.repositories import PaperTopicRepository

    p = Paper(arxiv_id="2305.99999", title="x", authors=[])
    db_session.add(p)
    db_session.flush()
    PaperTopicRepository(db_session).attach(p.id, topic.id)

    agent = LiteratureReviewAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="m",
    )

    with pytest.raises(ValueError, match="no approved themes"):
        agent.generate_for_topic(topic.id)


def test_agent_raises_when_themes_unverified(db_session: Session) -> None:
    from academicflow.storage.models import PaperTheme, Theme

    topic = Topic(name="unverified", keywords=[])
    db_session.add(topic)
    db_session.flush()
    from academicflow.storage.repositories import PaperTopicRepository

    p = Paper(arxiv_id="2305.77777", title="x", authors=[])
    db_session.add(p)
    db_session.flush()
    PaperTopicRepository(db_session).attach(p.id, topic.id)
    theme = Theme(
        topic_id=topic.id,
        name="t",
        description="d",
        is_human_verified=False,
    )
    db_session.add(theme)
    db_session.flush()
    db_session.add(PaperTheme(paper_id=p.id, theme_id=theme.id, contribution="c"))
    db_session.flush()

    agent = LiteratureReviewAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="m",
    )

    with pytest.raises(ValueError, match="no approved themes"):
        agent.generate_for_topic(topic.id)


def test_agent_raises_when_selection_misses_all_themes(db_session: Session) -> None:
    topic, papers = _seed_topic_with_themes(db_session)
    from academicflow.storage.repositories import PaperTopicRepository

    orphan = Paper(arxiv_id="2305.99998", title="orphan", authors=[])
    db_session.add(orphan)
    db_session.flush()
    PaperTopicRepository(db_session).attach(orphan.id, topic.id)

    agent = LiteratureReviewAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="m",
    )

    with pytest.raises(ValueError, match="do not intersect any theme"):
        agent.generate_for_topic(topic.id, paper_ids=[orphan.id])


def test_agent_attaches_theme_ids_by_id_not_name(db_session: Session) -> None:
    from academicflow.storage.models import PaperTheme, Theme
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name="DupThemes", keywords=[])
    db_session.add(topic)
    db_session.flush()
    pt_repo = PaperTopicRepository(db_session)
    paper_a = Paper(arxiv_id="dup.a", title="A", authors=[])
    paper_b = Paper(arxiv_id="dup.b", title="B", authors=[])
    db_session.add_all([paper_a, paper_b])
    db_session.flush()
    pt_repo.attach(paper_a.id, topic.id)
    pt_repo.attach(paper_b.id, topic.id)
    theme_x = Theme(
        topic_id=topic.id, name="dup", description="d", is_human_verified=True
    )
    theme_y = Theme(
        topic_id=topic.id, name="dup", description="d", is_human_verified=True
    )
    db_session.add_all([theme_x, theme_y])
    db_session.flush()
    db_session.add_all(
        [
            PaperTheme(paper_id=paper_a.id, theme_id=theme_x.id, contribution="ax"),
            PaperTheme(paper_id=paper_b.id, theme_id=theme_y.id, contribution="by"),
        ]
    )
    db_session.flush()

    skill = MagicMock()
    skill.generate.return_value = LiteratureReviewResult(title="t", content_md="# t")
    agent = LiteratureReviewAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        review_repo=LiteratureReviewRepository(db_session),
        model_name="m",
    )

    doc = agent.generate_for_topic(topic.id, paper_ids=[paper_a.id])

    assert doc.theme_ids == [theme_x.id]
