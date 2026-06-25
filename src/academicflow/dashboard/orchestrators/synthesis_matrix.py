from __future__ import annotations

from sqlalchemy.orm import Session

from academicflow.processing.agents.custom_theme_agent import (
    CustomThemeAdded,
    CustomThemeAgent,
)
from academicflow.processing.agents.matrix_synthesis_agent import (
    MatrixSynthesisAgent,
    MatrixSynthesisDocument,
)
from academicflow.processing.agents.theme_extraction_agent import (
    ThemeExtractionAgent,
    ThemeExtractionAgentResult,
)
from academicflow.processing.gemini_observability import gemini_context
from academicflow.processing.skills.custom_theme_contribution_skill import (
    CustomThemeContributionSkill,
)
from academicflow.processing.skills.matrix_synthesis_skill import MatrixSynthesisSkill
from academicflow.processing.skills.theme_extraction_skill import ThemeExtractionSkill
from academicflow.storage.repositories import (
    PaperRepository,
    PaperSynthesisRepository,
    SynthesisRepository,
    ThemeRepository,
    ThemeSynthesisRepository,
    TopicRepository,
)


def extract_themes(
    session: Session,
    *,
    topic_id: int,
    model_name: str,
    temperature: float,
) -> ThemeExtractionAgentResult:
    with gemini_context(topic_id=topic_id):
        return ThemeExtractionAgent(
            skill=ThemeExtractionSkill(model=model_name, temperature=temperature),
            synthesis_repo=SynthesisRepository(session),
            theme_repo=ThemeRepository(session),
            topic_repo=TopicRepository(session),
            paper_repo=PaperRepository(session),
        ).extract_for_topic(topic_id)


def generate_syntheses(
    session: Session,
    *,
    topic_id: int,
    model_name: str,
    temperature: float,
) -> MatrixSynthesisDocument:
    with gemini_context(topic_id=topic_id):
        return MatrixSynthesisAgent(
            skill=MatrixSynthesisSkill(model=model_name, temperature=temperature),
            topic_repo=TopicRepository(session),
            theme_repo=ThemeRepository(session),
            paper_repo=PaperRepository(session),
            theme_synthesis_repo=ThemeSynthesisRepository(session),
            paper_synthesis_repo=PaperSynthesisRepository(session),
            model_name=model_name,
        ).generate_for_topic(topic_id)


def add_custom_theme(
    session: Session,
    *,
    topic_id: int,
    name: str,
    description: str,
    model_name: str,
    temperature: float,
) -> CustomThemeAdded:
    with gemini_context(topic_id=topic_id):
        return CustomThemeAgent(
            skill=CustomThemeContributionSkill(
                model=model_name, temperature=temperature
            ),
            topic_repo=TopicRepository(session),
            theme_repo=ThemeRepository(session),
            paper_repo=PaperRepository(session),
            synthesis_repo=SynthesisRepository(session),
        ).add_theme(topic_id=topic_id, name=name, description=description)
