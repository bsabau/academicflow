from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.matrix_synthesis_agent import (
    MatrixSynthesisAgent,
)
from academicflow.processing.skills.matrix_synthesis_skill import (
    MatrixSynthesisInput,
    MatrixSynthesisResult,
    MatrixSynthesisSkill,
    PaperSynthesisOut,
    ThemeSynthesisOut,
)
from academicflow.storage.models import Paper, PaperTheme, Theme, Topic
from academicflow.storage.repositories import (
    PaperRepository,
    PaperSynthesisRepository,
    ThemeRepository,
    ThemeSynthesisRepository,
    TopicRepository,
)


def _fake_genai_client(parsed_obj: object) -> MagicMock:
    response = MagicMock()
    response.parsed = parsed_obj
    response.text = "<unused>"
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_skill_returns_both_axes() -> None:
    parsed = MatrixSynthesisResult(
        theme_syntheses=[
            ThemeSynthesisOut(theme_id=10, content="theme-A synth"),
            ThemeSynthesisOut(theme_id=11, content="theme-B synth"),
        ],
        paper_syntheses=[
            PaperSynthesisOut(paper_id=1, content="paper-1 synth"),
            PaperSynthesisOut(paper_id=2, content="paper-2 synth"),
        ],
    )
    fake = _fake_genai_client(parsed)
    skill = MatrixSynthesisSkill(client=fake)

    out = skill.synthesize(
        MatrixSynthesisInput(
            topic_name="RLHF",
            themes=[
                {
                    "theme_id": 10,
                    "name": "DPO",
                    "description": None,
                    "contributions": [
                        {"paper_id": 1, "paper_title": "p1", "contribution": "c1"}
                    ],
                },
                {
                    "theme_id": 11,
                    "name": "PPO",
                    "description": None,
                    "contributions": [
                        {"paper_id": 2, "paper_title": "p2", "contribution": "c2"}
                    ],
                },
            ],
            papers=[
                {"paper_id": 1, "title": "p1", "themes_for_this_paper": []},
                {"paper_id": 2, "title": "p2", "themes_for_this_paper": []},
            ],
        )
    )
    assert len(out.theme_syntheses) == 2
    assert len(out.paper_syntheses) == 2

    kwargs = fake.models.generate_content.call_args.kwargs
    user_blob = kwargs["contents"][1]
    assert "THEME id=10 name=DPO" in user_blob
    assert "PAPER id=2 title=p2" in user_blob


def test_skill_rejects_empty_inputs() -> None:
    fake = _fake_genai_client(
        MatrixSynthesisResult(theme_syntheses=[], paper_syntheses=[])
    )
    skill = MatrixSynthesisSkill(client=fake)

    with pytest.raises(ValueError, match="at least one theme"):
        skill.synthesize(
            MatrixSynthesisInput(
                topic_name="t",
                themes=[],
                papers=[{"paper_id": 1, "title": "p", "themes_for_this_paper": []}],
            )
        )
    with pytest.raises(ValueError, match="at least one paper"):
        skill.synthesize(
            MatrixSynthesisInput(
                topic_name="t",
                themes=[
                    {
                        "theme_id": 10,
                        "name": "n",
                        "description": None,
                        "contributions": [],
                    }
                ],
                papers=[],
            )
        )


def _seed(session: Session) -> tuple[Topic, list[Paper], list[Theme]]:
    topic = Topic(name="RLHF", keywords=["rlhf"])
    session.add(topic)
    session.flush()
    from academicflow.storage.repositories import PaperTopicRepository

    pt_repo = PaperTopicRepository(session)
    papers = []
    for i in range(2):
        p = Paper(
            arxiv_id=f"2305.{i:05d}",
            title=f"Paper {i}",
            authors=[],
        )
        session.add(p)
        session.flush()
        pt_repo.attach(p.id, topic.id)
        papers.append(p)
    themes = []
    for name in ("theme-a", "theme-b"):
        t = Theme(topic_id=topic.id, name=name, description="d")
        session.add(t)
        session.flush()
        themes.append(t)
        for p in papers:
            session.add(
                PaperTheme(paper_id=p.id, theme_id=t.id, contribution=f"{name}/{p.id}")
            )
    session.flush()
    return topic, papers, themes


def test_agent_persists_both_axes(db_session: Session) -> None:
    topic, papers, themes = _seed(db_session)
    skill = MagicMock()
    skill.synthesize.return_value = MatrixSynthesisResult(
        theme_syntheses=[
            ThemeSynthesisOut(theme_id=themes[0].id, content="theme-a synth"),
            ThemeSynthesisOut(theme_id=themes[1].id, content="theme-b synth"),
        ],
        paper_syntheses=[
            PaperSynthesisOut(paper_id=papers[0].id, content="paper-0 synth"),
            PaperSynthesisOut(paper_id=papers[1].id, content="paper-1 synth"),
        ],
    )

    agent = MatrixSynthesisAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        theme_synthesis_repo=ThemeSynthesisRepository(db_session),
        paper_synthesis_repo=PaperSynthesisRepository(db_session),
        model_name="gemini-3.1-flash-lite",
    )

    doc = agent.generate_for_topic(topic.id)
    assert doc.model_used == "gemini-3.1-flash-lite"
    assert {t.theme_id for t in doc.theme_syntheses} == {themes[0].id, themes[1].id}
    assert {p.paper_id for p in doc.paper_syntheses} == {papers[0].id, papers[1].id}

    assert {
        r.content for r in ThemeSynthesisRepository(db_session).get_by_topic(topic.id)
    } == {
        "theme-a synth",
        "theme-b synth",
    }
    assert {
        r.content for r in PaperSynthesisRepository(db_session).get_by_topic(topic.id)
    } == {
        "paper-0 synth",
        "paper-1 synth",
    }


def test_agent_drops_hallucinated_ids(db_session: Session) -> None:
    topic, papers, themes = _seed(db_session)
    skill = MagicMock()
    skill.synthesize.return_value = MatrixSynthesisResult(
        theme_syntheses=[
            ThemeSynthesisOut(theme_id=themes[0].id, content="kept"),
            ThemeSynthesisOut(theme_id=99999, content="hallucinated"),
        ],
        paper_syntheses=[
            PaperSynthesisOut(paper_id=papers[0].id, content="kept-p"),
            PaperSynthesisOut(paper_id=99999, content="hallucinated-p"),
        ],
    )

    agent = MatrixSynthesisAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        theme_synthesis_repo=ThemeSynthesisRepository(db_session),
        paper_synthesis_repo=PaperSynthesisRepository(db_session),
        model_name="m",
    )

    doc = agent.generate_for_topic(topic.id)
    assert [t.theme_id for t in doc.theme_syntheses] == [themes[0].id]
    assert [p.paper_id for p in doc.paper_syntheses] == [papers[0].id]


def test_agent_raises_when_no_themes(db_session: Session) -> None:
    topic = Topic(name="t", keywords=[])
    db_session.add(topic)
    db_session.flush()

    agent = MatrixSynthesisAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        theme_synthesis_repo=ThemeSynthesisRepository(db_session),
        paper_synthesis_repo=PaperSynthesisRepository(db_session),
        model_name="m",
    )

    with pytest.raises(ValueError, match="no themes"):
        agent.generate_for_topic(topic.id)


def test_agent_warns_when_coverage_incomplete(
    db_session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    topic, papers, themes = _seed(db_session)
    skill = MagicMock()
    skill.synthesize.return_value = MatrixSynthesisResult(
        theme_syntheses=[ThemeSynthesisOut(theme_id=themes[0].id, content="only-a")],
        paper_syntheses=[
            PaperSynthesisOut(paper_id=papers[0].id, content="p0"),
            PaperSynthesisOut(paper_id=papers[1].id, content="p1"),
        ],
    )

    agent = MatrixSynthesisAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        theme_synthesis_repo=ThemeSynthesisRepository(db_session),
        paper_synthesis_repo=PaperSynthesisRepository(db_session),
        model_name="m",
    )

    with caplog.at_level(logging.WARNING):
        agent.generate_for_topic(topic.id)

    messages = [r.getMessage() for r in caplog.records]
    assert any("incomplete" in m and str(themes[1].id) in m for m in messages)
