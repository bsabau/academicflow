from typing import Literal

from pydantic import BaseModel

Label = Literal["contradiction", "compatible"]


class FindingPair(BaseModel):
    pair_id: str
    label: Label
    topic_name: str
    topic_keywords: list[str]
    arxiv_id_a: str
    arxiv_id_b: str
    title_a: str
    title_b: str
    finding_a: str
    finding_b: str


CONTRADICTION_PAIRS: list[FindingPair] = [
    FindingPair(
        pair_id="contra-01-mnli",
        label="contradiction",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9990.0001",
        arxiv_id_b="9990.0002",
        title_a="BERT-large on MNLI — strong baseline",
        title_b="Revisiting BERT-large on MNLI — failed replication",
        finding_a=(
            "Fine-tuned BERT-large achieves 88.5% accuracy on the MNLI "
            "matched dev set from the GLUE benchmark, using standard "
            "hyperparameters."
        ),
        finding_b=(
            "Fine-tuned BERT-large achieves only 76.3% accuracy on the "
            "MNLI matched dev set from the GLUE benchmark, well below the "
            "previously reported number under the same hyperparameters."
        ),
    ),
    FindingPair(
        pair_id="contra-02-scaling",
        label="contradiction",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9990.0003",
        arxiv_id_b="9990.0004",
        title_a="Power-law scaling holds past 10^21 FLOPs",
        title_b="Saturation in language-model scaling at 10^19 FLOPs",
        finding_a=(
            "Validation loss scales as a clean power law in training "
            "compute up to 10^21 FLOPs, with no observed saturation."
        ),
        finding_b=(
            "Validation loss saturates around 10^19 FLOPs of training "
            "compute, contradicting the extrapolated power-law fit."
        ),
    ),
    FindingPair(
        pair_id="contra-03-instr-generalization",
        label="contradiction",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9990.0005",
        arxiv_id_b="9990.0006",
        title_a="Instruction tuning generalizes across task families",
        title_b="Instruction tuning does not generalize past the training distribution",
        finding_a=(
            "Instruction-tuned LLaMA-7B generalizes zero-shot to unseen "
            "task families on BIG-bench, improving accuracy by an average "
            "of 11 points relative to the base model."
        ),
        finding_b=(
            "Instruction-tuned LLaMA-7B fails to generalize zero-shot to "
            "task families that were not represented in the instruction "
            "set, showing no improvement over the base model on those "
            "BIG-bench subtasks."
        ),
    ),
    FindingPair(
        pair_id="contra-04-cot-scale",
        label="contradiction",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9990.0007",
        arxiv_id_b="9990.0008",
        title_a="Chain-of-thought is an emergent ability of large models",
        title_b="Chain-of-thought provides no benefit at any tested scale",
        finding_a=(
            "Chain-of-thought prompting improves GSM8K accuracy by more "
            "than 20 percentage points for models above ~60B parameters."
        ),
        finding_b=(
            "Chain-of-thought prompting provides no measurable GSM8K "
            "improvement at any tested model scale up to 175B parameters."
        ),
    ),
    FindingPair(
        pair_id="contra-05-rlhf-truthfulness",
        label="contradiction",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9990.0009",
        arxiv_id_b="9990.0010",
        title_a="RLHF substantially improves TruthfulQA",
        title_b="RLHF has no measurable effect on TruthfulQA",
        finding_a=(
            "RLHF training improves TruthfulQA score from ~30% to ~50% "
            "for a 6B-parameter base model, holding the prompt fixed."
        ),
        finding_b=(
            "RLHF training has no measurable effect on TruthfulQA score "
            "for a 6B-parameter base model under the same prompt, "
            "contrary to prior claims."
        ),
    ),
]


COMPLEMENTARY_PAIRS: list[FindingPair] = [
    FindingPair(
        pair_id="compat-01-different-benchmarks",
        label="compatible",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9991.0001",
        arxiv_id_b="9991.0002",
        title_a="BERT-large on MNLI",
        title_b="BERT-large on SST-2",
        finding_a=(
            "Fine-tuned BERT-large achieves 88.5% accuracy on the MNLI "
            "matched dev set from the GLUE benchmark."
        ),
        finding_b=(
            "Fine-tuned BERT-large achieves 91.2% accuracy on the SST-2 "
            "binary sentiment task from the GLUE benchmark."
        ),
    ),
    FindingPair(
        pair_id="compat-02-different-model-sizes",
        label="compatible",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9991.0003",
        arxiv_id_b="9991.0004",
        title_a="GPT-2-small on LAMBADA",
        title_b="GPT-2-XL on LAMBADA",
        finding_a=(
            "GPT-2-small reaches 25.0% accuracy on LAMBADA zero-shot, "
            "tested on the same prompt format."
        ),
        finding_b=(
            "GPT-2-XL reaches 63.2% accuracy on LAMBADA zero-shot, "
            "tested on the same prompt format."
        ),
    ),
    FindingPair(
        pair_id="compat-03-different-metrics",
        label="compatible",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9991.0005",
        arxiv_id_b="9991.0006",
        title_a="Instruction tuning improves zero-shot QA",
        title_b="Instruction tuning slightly raises raw-text perplexity",
        finding_a=(
            "Instruction tuning improves zero-shot accuracy on a held-out "
            "set of QA tasks by an average of 6 points."
        ),
        finding_b=(
            "Instruction tuning slightly raises perplexity on raw-text "
            "language modeling (WikiText-103), a known and expected "
            "trade-off when optimizing for instruction following."
        ),
    ),
    FindingPair(
        pair_id="compat-04-cot-task-difficulty",
        label="compatible",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9991.0007",
        arxiv_id_b="9991.0008",
        title_a="Chain-of-thought helps on multi-step math word problems",
        title_b="Chain-of-thought does not help on single-step arithmetic",
        finding_a=(
            "Chain-of-thought prompting substantially improves accuracy "
            "on multi-step math word problems where intermediate reasoning "
            "is required."
        ),
        finding_b=(
            "Chain-of-thought prompting does not improve accuracy on "
            "single-step arithmetic tasks where intermediate reasoning is "
            "not required."
        ),
    ),
    FindingPair(
        pair_id="compat-05-rlhf-model-family",
        label="compatible",
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        arxiv_id_a="9991.0009",
        arxiv_id_b="9991.0010",
        title_a="RLHF improves truthfulness in decoder-only GPT-3.5",
        title_b="RLHF has marginal effect on truthfulness in encoder-decoder T5-base",
        finding_a=(
            "RLHF training substantially improves TruthfulQA score for "
            "decoder-only GPT-3.5, raising it from ~30% to ~50%."
        ),
        finding_b=(
            "RLHF training has only marginal effect on TruthfulQA score "
            "for encoder-decoder T5-base, a much smaller and "
            "architecturally different model family."
        ),
    ),
]


ALL_PAIRS: list[FindingPair] = CONTRADICTION_PAIRS + COMPLEMENTARY_PAIRS
