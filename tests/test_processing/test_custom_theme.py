from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.custom_theme_agent import CustomThemeAgent
from academicflow.processing.skills.custom_theme_contribution_skill import (
    NOT_ADDRESSED,
    CustomThemeContributions,
    CustomThemeContributionSkill,
    PaperContribution,
    PaperForCustomTheme,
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


def _papers(n: int = 2) -> list[PaperForCustomTheme]:
    return [
        PaperForCustomTheme(
            paper_id=i + 1,
            arxiv_id=f"2401.{i:05d}",
            title=f"Paper {i}",
            methodology=f"m{i}",
            findings=f"f{i}",
            limitations=f"l{i}",
        )
        for i in range(n)
    ]


def test_skill_returns_one_contribution_per_paper() -> None:
    parsed = CustomThemeContributions(
        contributions=[
            PaperContribution(paper_id=1, contribution="Discusses ethical alignment."),
            PaperContribution(paper_id=2, contribution=NOT_ADDRESSED),
        ],
        confidence_score=0.8,
    )
    fake = _fake_genai_client(parsed)
    skill = CustomThemeContributionSkill(client=fake)

    out = skill.draft(
        topic_name="LLM safety",
        theme_name="Ethics",
        theme_description="How the paper engages with ethical concerns.",
        papers=_papers(),
    )

    assert len(out.contributions) == 2
    assert out.contributions[1].contribution == NOT_ADDRESSED

    kwargs = fake.models.generate_content.call_args.kwargs
    system_prompt, user_content = kwargs["contents"]
    assert "Custom Theme Contribution Skill" in system_prompt
    assert "Ethics" in system_prompt
    assert "LLM safety" in system_prompt
    assert "paper_id=1" in user_content
    assert "paper_id=2" in user_content
    assert kwargs["config"].response_schema is CustomThemeContributions


def test_skill_drops_hallucinated_paper_ids() -> None:
    parsed = CustomThemeContributions(
        contributions=[
            PaperContribution(paper_id=1, contribution="real"),
            PaperContribution(paper_id=9999, contribution="hallucinated"),
        ],
        confidence_score=0.7,
    )
    skill = CustomThemeContributionSkill(client=_fake_genai_client(parsed))

    out = skill.draft(
        topic_name="t",
        theme_name="th",
        theme_description="d",
        papers=_papers(),
    )

    assert [c.paper_id for c in out.contributions] == [1]


def test_skill_rejects_empty_inputs() -> None:
    skill = CustomThemeContributionSkill(client=_fake_genai_client(MagicMock()))
    with pytest.raises(ValueError, match="at least one paper"):
        skill.draft(topic_name="t", theme_name="th", theme_description="d", papers=[])
    with pytest.raises(ValueError, match="theme_name"):
        skill.draft(
            topic_name="t", theme_name="  ", theme_description="d", papers=_papers()
        )
    with pytest.raises(ValueError, match="theme_description"):
        skill.draft(
            topic_name="t", theme_name="th", theme_description="", papers=_papers()
        )


def _seed_topic_with_approved_papers(
    session: Session, n: int = 2
) -> tuple[Topic, list[Paper]]:
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name="ethics-corpus", keywords=["ethics"])
    session.add(topic)
    session.flush()
    pt_repo = PaperTopicRepository(session)
    papers: list[Paper] = []
    for i in range(n):
        p = Paper(arxiv_id=f"2401.{i:05d}", title=f"Paper {i}", authors=[])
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


def test_agent_persists_theme_and_paper_themes(db_session: Session) -> None:
    topic, papers = _seed_topic_with_approved_papers(db_session)
    p0, p1 = papers

    skill = MagicMock()
    skill.draft.return_value = CustomThemeContributions(
        contributions=[
            PaperContribution(paper_id=p0.id, contribution="Engages explicitly."),
            PaperContribution(paper_id=p1.id, contribution=NOT_ADDRESSED),
        ],
        confidence_score=0.9,
    )

    agent = CustomThemeAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        synthesis_repo=SynthesisRepository(db_session),
    )

    result = agent.add_theme(
        topic_id=topic.id,
        name="Ethics",
        description="How the paper engages with ethical concerns.",
    )

    assert result.total_papers == 2
    assert result.non_stub_contributions == 1
    assert result.name == "Ethics"

    theme_repo = ThemeRepository(db_session)
    themes = theme_repo.get_by_topic(topic.id)
    assert len(themes) == 1
    new_theme = themes[0]
    assert new_theme.is_human_verified is False
    assert new_theme.description == "How the paper engages with ethical concerns."

    pts = theme_repo.get_paper_themes(topic.id)
    contribs = {pt.paper_id: pt.contribution for pt in pts}
    assert contribs == {
        p0.id: "Engages explicitly.",
        p1.id: NOT_ADDRESSED,
    }

    sent = skill.draft.call_args.kwargs
    assert sent["theme_name"] == "Ethics"
    assert {p.paper_id for p in sent["papers"]} == {p0.id, p1.id}
    assert sent["papers"][0].findings == "f0"


def test_agent_filters_hallucinated_paper_ids(db_session: Session) -> None:
    topic, papers = _seed_topic_with_approved_papers(db_session)
    p0 = papers[0]

    skill = MagicMock()
    skill.draft.return_value = CustomThemeContributions(
        contributions=[
            PaperContribution(paper_id=p0.id, contribution="real"),
            PaperContribution(paper_id=99999, contribution="hallucinated"),
        ],
        confidence_score=0.5,
    )

    agent = CustomThemeAgent(
        skill=skill,
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        synthesis_repo=SynthesisRepository(db_session),
    )

    result = agent.add_theme(
        topic_id=topic.id,
        name="Energy cost",
        description="GPU hours / energy footprint of the experiments.",
    )

    pts = ThemeRepository(db_session).get_paper_themes(topic.id)
    assert {pt.paper_id for pt in pts} == {p0.id}
    assert result.non_stub_contributions == 1


def test_agent_rejects_empty_name_or_description(db_session: Session) -> None:
    topic, _ = _seed_topic_with_approved_papers(db_session)
    agent = CustomThemeAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        synthesis_repo=SynthesisRepository(db_session),
    )
    with pytest.raises(ValueError, match="name"):
        agent.add_theme(topic_id=topic.id, name="  ", description="d")
    with pytest.raises(ValueError, match="description"):
        agent.add_theme(topic_id=topic.id, name="n", description="")


def test_agent_raises_when_no_approved_papers(db_session: Session) -> None:
    topic = Topic(name="empty", keywords=[])
    db_session.add(topic)
    db_session.flush()

    agent = CustomThemeAgent(
        skill=MagicMock(),
        topic_repo=TopicRepository(db_session),
        theme_repo=ThemeRepository(db_session),
        paper_repo=PaperRepository(db_session),
        synthesis_repo=SynthesisRepository(db_session),
    )
    with pytest.raises(ValueError, match="approved papers"):
        agent.add_theme(topic_id=topic.id, name="n", description="d")
