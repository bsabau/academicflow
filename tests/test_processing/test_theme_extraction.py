from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.theme_extraction_agent import ThemeExtractionAgent
from academicflow.processing.skills.theme_extraction_skill import (
    FindingForTheme,
    PaperContribution,
    ThemeExtractionResult,
    ThemeExtractionSkill,
    ThemeOut,
)
from academicflow.storage.models import Paper, SynthesisEntry, Topic
from academicflow.storage.repositories import (
    PaperRepository,
    SynthesisRepository,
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


def test_theme_skill_sends_findings_and_returns_themes() -> None:
    parsed = ThemeExtractionResult(
        themes=[
            ThemeOut(
                name="Direct preference optimization",
                description="DPO replaces RLHF reward-model training.",
                papers=[PaperContribution(paper_id=1, contribution="introduces DPO")],
            ),
            ThemeOut(
                name="Evaluation regimes",
                description="Benchmarks vs human pref.",
                papers=[PaperContribution(paper_id=2, contribution="human pref study")],
            ),
            ThemeOut(
                name="Scaling effects",
                description="What changes with model scale.",
                papers=[
                    PaperContribution(paper_id=1, contribution="7B is enough"),
                    PaperContribution(paper_id=2, contribution="70B widens gap"),
                ],
            ),
        ]
    )
    fake = _fake_genai_client(parsed)
    skill = ThemeExtractionSkill(client=fake)

    out = skill.extract(
        topic_name="RLHF",
        topic_keywords=["rlhf", "dpo"],
        findings=[
            FindingForTheme(
                paper_id=1,
                title="DPO paper",
                methodology="DPO 7B",
                findings="+4 win-rate",
                limitations="single base model",
            ),
            FindingForTheme(
                paper_id=2,
                title="Human pref",
                methodology="human pref study",
                findings="prefer DPO",
                limitations="small N",
            ),
        ],
    )

    assert len(out.themes) == 3

    kwargs = fake.models.generate_content.call_args.kwargs
    system_prompt, user_content = kwargs["contents"]
    assert "Theme Extraction Skill" in system_prompt
    assert "RLHF" in system_prompt
    assert "paper_id=1" in user_content
    assert "paper_id=2" in user_content
    assert "+4 win-rate" in user_content
    assert kwargs["config"].response_schema is ThemeExtractionResult


def test_theme_skill_rejects_empty_findings() -> None:
    skill = ThemeExtractionSkill(client=_fake_genai_client(MagicMock()))
    with pytest.raises(ValueError, match="at least one finding"):
        skill.extract(topic_name="t", topic_keywords=[], findings=[])


def test_theme_schema_enforces_3_to_5() -> None:
    with pytest.raises(ValueError):
        ThemeExtractionResult(
            themes=[
                ThemeOut(name="x", description="d", papers=[]),
                ThemeOut(name="y", description="d", papers=[]),
            ]
        )
    with pytest.raises(ValueError):
        ThemeExtractionResult(
            themes=[ThemeOut(name=str(i), description="d", papers=[]) for i in range(6)]
        )


def _seed_topic_with_findings(session: Session) -> tuple[Topic, list[Paper]]:
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name="RLHF", keywords=["rlhf"])
    session.add(topic)
    session.flush()
    pt_repo = PaperTopicRepository(session)
    papers: list[Paper] = []
    for i in range(3):
        p = Paper(arxiv_id=f"t.{i}", title=f"Paper {i}", authors=[])
        session.add(p)
        session.flush()
        pt_repo.attach(p.id, topic.id)
        pt_repo.set_verified(p.id, topic.id, True)
        papers.append(p)
        session.add(
            SynthesisEntry(
                paper_id=p.id,
                methodology=f"m{i}",
                findings=f"f{i}",
                limitations=f"l{i}",
                confidence_score=0.9,
            )
        )
    session.flush()
    return topic, papers


def test_agent_persists_themes_and_paper_themes(db_session: Session) -> None:
    topic, papers = _seed_topic_with_findings(db_session)
    p0, p1 = papers[:2]

    skill = MagicMock()
    skill.extract.return_value = ThemeExtractionResult(
        themes=[
            ThemeOut(
                name="theme-a",
                description="da",
                papers=[
                    PaperContribution(paper_id=p0.id, contribution="c-a0"),
                    PaperContribution(paper_id=p1.id, contribution="c-a1"),
                ],
            ),
            ThemeOut(
                name="theme-b",
                description="db",
                papers=[PaperContribution(paper_id=p1.id, contribution="c-b1")],
            ),
            ThemeOut(
                name="theme-c",
                description="dc",
                papers=[PaperContribution(paper_id=p0.id, contribution="c-c0")],
            ),
        ]
    )

    agent = ThemeExtractionAgent(
        skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )

    result = agent.extract_for_topic(topic.id)
    assert 3 <= len(result.themes) <= 5
    assert {t.name for t in result.themes} == {"theme-a", "theme-b", "theme-c"}

    theme_repo = ThemeRepository(db_session)
    persisted = theme_repo.get_by_topic(topic.id)
    assert len(persisted) == 3
    pts = theme_repo.get_paper_themes(topic.id)
    assert len(pts) == 4
    assert all(pt.contribution for pt in pts)


def test_agent_drops_unknown_paper_ids(db_session: Session) -> None:
    topic, papers = _seed_topic_with_findings(db_session)
    p0 = papers[0]

    skill = MagicMock()
    skill.extract.return_value = ThemeExtractionResult(
        themes=[
            ThemeOut(
                name="t1",
                description="d",
                papers=[
                    PaperContribution(paper_id=p0.id, contribution="real"),
                    PaperContribution(paper_id=9999, contribution="hallucinated"),
                ],
            ),
            ThemeOut(name="t2", description="d", papers=[]),
            ThemeOut(name="t3", description="d", papers=[]),
        ]
    )

    agent = ThemeExtractionAgent(
        skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )

    result = agent.extract_for_topic(topic.id)
    t1 = next(t for t in result.themes if t.name == "t1")
    assert t1.paper_ids == [p0.id]


def test_agent_rewrites_themes_idempotently(db_session: Session) -> None:
    topic, papers = _seed_topic_with_findings(db_session)
    p0 = papers[0]

    skill = MagicMock()
    skill.extract.side_effect = [
        ThemeExtractionResult(
            themes=[
                ThemeOut(name=f"old-{i}", description="d", papers=[]) for i in range(3)
            ]
        ),
        ThemeExtractionResult(
            themes=[
                ThemeOut(
                    name="new-1",
                    description="d",
                    papers=[PaperContribution(paper_id=p0.id, contribution="x")],
                ),
                ThemeOut(name="new-2", description="d", papers=[]),
                ThemeOut(name="new-3", description="d", papers=[]),
            ]
        ),
    ]

    agent = ThemeExtractionAgent(
        skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )

    agent.extract_for_topic(topic.id)
    agent.extract_for_topic(topic.id)

    persisted = ThemeRepository(db_session).get_by_topic(topic.id)
    assert {t.name for t in persisted} == {"new-1", "new-2", "new-3"}


def test_agent_skips_unverified_entries(db_session: Session) -> None:
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name="mixed", keywords=[])
    db_session.add(topic)
    db_session.flush()

    verified = [
        Paper(arxiv_id=f"ok.{i}", title=f"approved paper {i}", authors=[])
        for i in range(3)
    ]
    unverified = Paper(arxiv_id="skip.1", title="unapproved paper", authors=[])
    db_session.add_all([*verified, unverified])
    db_session.flush()
    pt_repo = PaperTopicRepository(db_session)
    for p in verified:
        pt_repo.attach(p.id, topic.id)
        pt_repo.set_verified(p.id, topic.id, True)
        db_session.add(
            SynthesisEntry(
                paper_id=p.id,
                methodology="m-ok",
                findings="f-ok",
                limitations="l-ok",
                confidence_score=0.9,
            )
        )
    pt_repo.attach(unverified.id, topic.id)
    db_session.add(
        SynthesisEntry(
            paper_id=unverified.id,
            methodology="m-skip",
            findings="f-skip",
            limitations="l-skip",
            confidence_score=0.9,
        )
    )
    db_session.flush()

    skill = MagicMock()
    skill.extract.return_value = ThemeExtractionResult(
        themes=[
            ThemeOut(
                name="t1",
                description="d",
                papers=[PaperContribution(paper_id=verified[0].id, contribution="x")],
            ),
            ThemeOut(name="t2", description="d", papers=[]),
            ThemeOut(name="t3", description="d", papers=[]),
        ]
    )

    agent = ThemeExtractionAgent(
        skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )
    agent.extract_for_topic(topic.id)

    findings_sent = skill.extract.call_args.kwargs["findings"]
    assert [f.paper_id for f in findings_sent] == [p.id for p in verified]
    assert all(f.findings == "f-ok" for f in findings_sent)


def test_agent_raises_when_no_findings(db_session: Session) -> None:
    topic = Topic(name="empty", keywords=[])
    db_session.add(topic)
    db_session.flush()

    agent = ThemeExtractionAgent(
        skill=MagicMock(),
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )

    with pytest.raises(ValueError, match="no approved synthesis entries"):
        agent.extract_for_topic(topic.id)


def test_agent_raises_below_min_corpus(db_session: Session) -> None:
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name="tiny", keywords=[])
    db_session.add(topic)
    db_session.flush()
    pt_repo = PaperTopicRepository(db_session)
    for i in range(2):
        p = Paper(arxiv_id=f"tiny.{i}", title=f"Paper {i}", authors=[])
        db_session.add(p)
        db_session.flush()
        pt_repo.attach(p.id, topic.id)
        pt_repo.set_verified(p.id, topic.id, True)
        db_session.add(SynthesisEntry(paper_id=p.id, findings=f"f{i}"))
    db_session.flush()

    skill = MagicMock()
    agent = ThemeExtractionAgent(
        skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        topic_repo=TopicRepository(db_session),
        paper_repo=PaperRepository(db_session),
    )

    with pytest.raises(ValueError, match="needs at least 3"):
        agent.extract_for_topic(topic.id)
    skill.extract.assert_not_called()
