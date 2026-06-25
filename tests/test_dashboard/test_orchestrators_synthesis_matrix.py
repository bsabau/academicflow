from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from academicflow.dashboard.orchestrators import synthesis_matrix as orch
from academicflow.processing.skills.contributions import PaperContribution
from academicflow.processing.skills.custom_theme_contribution_skill import (
    CustomThemeContributions,
)
from academicflow.processing.skills.matrix_synthesis_skill import (
    MatrixSynthesisResult,
    PaperSynthesisOut,
    ThemeSynthesisOut,
)
from academicflow.processing.skills.theme_extraction_skill import (
    ThemeExtractionResult,
    ThemeOut,
)
from academicflow.storage.models import (
    Paper,
    PaperTheme,
    SynthesisEntry,
    Theme,
    Topic,
)
from academicflow.storage.repositories import PaperTopicRepository


def _seed_topic(session: Session, n_papers: int = 3) -> tuple[Topic, list[Paper]]:
    topic = Topic(name="Orchestrated", keywords=["k"])
    session.add(topic)
    session.flush()
    pt_repo = PaperTopicRepository(session)
    papers: list[Paper] = []
    for i in range(n_papers):
        p = Paper(arxiv_id=f"orch.{i}", title=f"Paper {i}", authors=[])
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


def _stub_skill_class(monkeypatch: pytest.MonkeyPatch, name: str, result) -> MagicMock:
    instance = MagicMock()
    for method in ("extract", "synthesize", "draft"):
        getattr(instance, method).return_value = result
    cls = MagicMock(return_value=instance)
    monkeypatch.setattr(orch, name, cls)
    return cls


def test_extract_themes_persists_and_returns_result(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    topic, papers = _seed_topic(db_session)
    cls = _stub_skill_class(
        monkeypatch,
        "ThemeExtractionSkill",
        ThemeExtractionResult(
            themes=[
                ThemeOut(
                    name=f"theme-{i}",
                    description="d",
                    papers=[PaperContribution(paper_id=papers[0].id, contribution="c")],
                )
                for i in range(3)
            ]
        ),
    )

    result = orch.extract_themes(
        db_session, topic_id=topic.id, model_name="model-x", temperature=0.2
    )

    assert len(result.themes) == 3
    cls.assert_called_once_with(model="model-x", temperature=0.2)
    rows = db_session.scalars(select(Theme).where(Theme.topic_id == topic.id))
    assert {t.name for t in rows} == {"theme-0", "theme-1", "theme-2"}


def test_generate_syntheses_persists_both_axes(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    topic, papers = _seed_topic(db_session, n_papers=1)
    theme = Theme(topic_id=topic.id, name="t", description=None)
    db_session.add(theme)
    db_session.flush()
    db_session.add(
        PaperTheme(paper_id=papers[0].id, theme_id=theme.id, contribution="c")
    )
    db_session.flush()

    _stub_skill_class(
        monkeypatch,
        "MatrixSynthesisSkill",
        MatrixSynthesisResult(
            theme_syntheses=[ThemeSynthesisOut(theme_id=theme.id, content="ts")],
            paper_syntheses=[PaperSynthesisOut(paper_id=papers[0].id, content="ps")],
        ),
    )

    doc = orch.generate_syntheses(
        db_session, topic_id=topic.id, model_name="model-x", temperature=0.0
    )

    assert doc.model_used == "model-x"
    assert [t.content for t in doc.theme_syntheses] == ["ts"]
    assert [p.content for p in doc.paper_syntheses] == ["ps"]


def test_add_custom_theme_creates_column(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    topic, papers = _seed_topic(db_session, n_papers=2)
    _stub_skill_class(
        monkeypatch,
        "CustomThemeContributionSkill",
        CustomThemeContributions(
            contributions=[
                PaperContribution(paper_id=papers[0].id, contribution="addresses it"),
                PaperContribution(
                    paper_id=papers[1].id,
                    contribution="Not addressed in this paper.",
                ),
            ],
            confidence_score=0.8,
        ),
    )

    added = orch.add_custom_theme(
        db_session,
        topic_id=topic.id,
        name="Ethics",
        description="ethical considerations",
        model_name="model-x",
        temperature=0.0,
    )

    assert added.total_papers == 2
    assert added.non_stub_contributions == 1
    theme = db_session.scalars(
        select(Theme).where(Theme.topic_id == topic.id, Theme.name == "Ethics")
    ).one()
    assert not theme.is_human_verified


def test_orchestrators_never_import_streamlit() -> None:
    import inspect

    source = inspect.getsource(orch)
    assert "streamlit" not in source
