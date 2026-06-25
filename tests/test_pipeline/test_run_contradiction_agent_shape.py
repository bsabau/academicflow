from __future__ import annotations

from unittest.mock import MagicMock

from dagster import build_asset_context

from academicflow.pipeline.assets.processing import (
    ExtractionAgentOutcome,
    run_contradiction_agent,
)


def test_run_contradiction_agent_returns_zero_when_no_syntheses() -> None:
    db = MagicMock()
    outcome = ExtractionAgentOutcome(synthesis_ids=[], relevant_paper_ids=[7, 8])

    result = run_contradiction_agent(
        context=build_asset_context(),
        db=db,
        run_extraction_agent=outcome,
    )

    assert result == 0
    db.session.assert_not_called()
