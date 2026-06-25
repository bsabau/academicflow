from __future__ import annotations

import re

_TAXONOMY: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    (
        "astro-ph",
        "Astrophysics",
        (
            ("CO", "Cosmology and Nongalactic Astrophysics"),
            ("EP", "Earth and Planetary Astrophysics"),
            ("GA", "Astrophysics of Galaxies"),
            ("HE", "High Energy Astrophysical Phenomena"),
            ("IM", "Instrumentation and Methods for Astrophysics"),
            ("SR", "Solar and Stellar Astrophysics"),
        ),
    ),
    (
        "cond-mat",
        "Condensed Matter",
        (
            ("dis-nn", "Disordered Systems and Neural Networks"),
            ("mes-hall", "Mesoscale and Nanoscale Physics"),
            ("mtrl-sci", "Materials Science"),
            ("other", "Other Condensed Matter"),
            ("quant-gas", "Quantum Gases"),
            ("soft", "Soft Condensed Matter"),
            ("stat-mech", "Statistical Mechanics"),
            ("str-el", "Strongly Correlated Electrons"),
            ("supr-con", "Superconductivity"),
        ),
    ),
    (
        "cs",
        "Computer Science",
        (
            ("AI", "Artificial Intelligence"),
            ("AR", "Hardware Architecture"),
            ("CC", "Computational Complexity"),
            ("CE", "Computational Engineering, Finance, and Science"),
            ("CG", "Computational Geometry"),
            ("CL", "Computation and Language"),
            ("CR", "Cryptography and Security"),
            ("CV", "Computer Vision and Pattern Recognition"),
            ("CY", "Computers and Society"),
            ("DB", "Databases"),
            ("DC", "Distributed, Parallel, and Cluster Computing"),
            ("DL", "Digital Libraries"),
            ("DM", "Discrete Mathematics"),
            ("DS", "Data Structures and Algorithms"),
            ("ET", "Emerging Technologies"),
            ("FL", "Formal Languages and Automata Theory"),
            ("GL", "General Literature"),
            ("GR", "Graphics"),
            ("GT", "Computer Science and Game Theory"),
            ("HC", "Human-Computer Interaction"),
            ("IR", "Information Retrieval"),
            ("IT", "Information Theory"),
            ("LG", "Machine Learning"),
            ("LO", "Logic in Computer Science"),
            ("MA", "Multiagent Systems"),
            ("MM", "Multimedia"),
            ("MS", "Mathematical Software"),
            ("NA", "Numerical Analysis"),
            ("NE", "Neural and Evolutionary Computing"),
            ("NI", "Networking and Internet Architecture"),
            ("OH", "Other Computer Science"),
            ("OS", "Operating Systems"),
            ("PF", "Performance"),
            ("PL", "Programming Languages"),
            ("RO", "Robotics"),
            ("SC", "Symbolic Computation"),
            ("SD", "Sound"),
            ("SE", "Software Engineering"),
            ("SI", "Social and Information Networks"),
            ("SY", "Systems and Control"),
        ),
    ),
    (
        "econ",
        "Economics",
        (
            ("EM", "Econometrics"),
            ("GN", "General Economics"),
            ("TH", "Theoretical Economics"),
        ),
    ),
    (
        "eess",
        "Electrical Engineering and Systems Science",
        (
            ("AS", "Audio and Speech Processing"),
            ("IV", "Image and Video Processing"),
            ("SP", "Signal Processing"),
            ("SY", "Systems and Control"),
        ),
    ),
    (
        "gr-qc",
        "General Relativity and Quantum Cosmology",
        (("", "General Relativity and Quantum Cosmology"),),
    ),
    (
        "hep-ex",
        "High Energy Physics – Experiment",
        (("", "High Energy Physics – Experiment"),),
    ),
    (
        "hep-lat",
        "High Energy Physics – Lattice",
        (("", "High Energy Physics – Lattice"),),
    ),
    (
        "hep-ph",
        "High Energy Physics – Phenomenology",
        (("", "High Energy Physics – Phenomenology"),),
    ),
    ("hep-th", "High Energy Physics – Theory", (("", "High Energy Physics – Theory"),)),
    (
        "math",
        "Mathematics",
        (
            ("AC", "Commutative Algebra"),
            ("AG", "Algebraic Geometry"),
            ("AP", "Analysis of PDEs"),
            ("AT", "Algebraic Topology"),
            ("CA", "Classical Analysis and ODEs"),
            ("CO", "Combinatorics"),
            ("CT", "Category Theory"),
            ("CV", "Complex Variables"),
            ("DG", "Differential Geometry"),
            ("DS", "Dynamical Systems"),
            ("FA", "Functional Analysis"),
            ("GM", "General Mathematics"),
            ("GN", "General Topology"),
            ("GR", "Group Theory"),
            ("GT", "Geometric Topology"),
            ("HO", "History and Overview"),
            ("IT", "Information Theory"),
            ("KT", "K-Theory and Homology"),
            ("LO", "Logic"),
            ("MG", "Metric Geometry"),
            ("MP", "Mathematical Physics"),
            ("NA", "Numerical Analysis"),
            ("NT", "Number Theory"),
            ("OA", "Operator Algebras"),
            ("OC", "Optimization and Control"),
            ("PR", "Probability"),
            ("QA", "Quantum Algebra"),
            ("RA", "Rings and Algebras"),
            ("RT", "Representation Theory"),
            ("SG", "Symplectic Geometry"),
            ("SP", "Spectral Theory"),
            ("ST", "Statistics Theory"),
        ),
    ),
    ("math-ph", "Mathematical Physics", (("", "Mathematical Physics"),)),
    (
        "nlin",
        "Nonlinear Sciences",
        (
            ("AO", "Adaptation and Self-Organizing Systems"),
            ("CD", "Chaotic Dynamics"),
            ("CG", "Cellular Automata and Lattice Gases"),
            ("PS", "Pattern Formation and Solitons"),
            ("SI", "Exactly Solvable and Integrable Systems"),
        ),
    ),
    ("nucl-ex", "Nuclear Experiment", (("", "Nuclear Experiment"),)),
    ("nucl-th", "Nuclear Theory", (("", "Nuclear Theory"),)),
    (
        "physics",
        "Physics",
        (
            ("acc-ph", "Accelerator Physics"),
            ("ao-ph", "Atmospheric and Oceanic Physics"),
            ("app-ph", "Applied Physics"),
            ("atm-clus", "Atomic and Molecular Clusters"),
            ("atom-ph", "Atomic Physics"),
            ("bio-ph", "Biological Physics"),
            ("chem-ph", "Chemical Physics"),
            ("class-ph", "Classical Physics"),
            ("comp-ph", "Computational Physics"),
            ("data-an", "Data Analysis, Statistics and Probability"),
            ("ed-ph", "Physics Education"),
            ("flu-dyn", "Fluid Dynamics"),
            ("gen-ph", "General Physics"),
            ("geo-ph", "Geophysics"),
            ("hist-ph", "History and Philosophy of Physics"),
            ("ins-det", "Instrumentation and Detectors"),
            ("med-ph", "Medical Physics"),
            ("optics", "Optics"),
            ("plasm-ph", "Plasma Physics"),
            ("pop-ph", "Popular Physics"),
            ("soc-ph", "Physics and Society"),
            ("space-ph", "Space Physics"),
        ),
    ),
    (
        "q-bio",
        "Quantitative Biology",
        (
            ("BM", "Biomolecules"),
            ("CB", "Cell Behavior"),
            ("GN", "Genomics"),
            ("MN", "Molecular Networks"),
            ("NC", "Neurons and Cognition"),
            ("OT", "Other Quantitative Biology"),
            ("PE", "Populations and Evolution"),
            ("QM", "Quantitative Methods"),
            ("SC", "Subcellular Processes"),
            ("TO", "Tissues and Organs"),
        ),
    ),
    (
        "q-fin",
        "Quantitative Finance",
        (
            ("CP", "Computational Finance"),
            ("EC", "Economics"),
            ("GN", "General Finance"),
            ("MF", "Mathematical Finance"),
            ("PM", "Portfolio Management"),
            ("PR", "Pricing of Securities"),
            ("RM", "Risk Management"),
            ("ST", "Statistical Finance"),
            ("TR", "Trading and Market Microstructure"),
        ),
    ),
    ("quant-ph", "Quantum Physics", (("", "Quantum Physics"),)),
    (
        "stat",
        "Statistics",
        (
            ("AP", "Applications"),
            ("CO", "Computation"),
            ("ME", "Methodology"),
            ("ML", "Machine Learning"),
            ("OT", "Other Statistics"),
            ("TH", "Statistics Theory"),
        ),
    ),
)


def _canonical_id(archive: str, subclass: str) -> str:
    return f"{archive}.{subclass}" if subclass else archive


ARCHIVE_NAMES: dict[str, str] = {archive: display for archive, display, _ in _TAXONOMY}

CATEGORY_LABELS: dict[str, str] = {
    _canonical_id(archive, sub_id): (
        f"{_canonical_id(archive, sub_id)} — {sub_desc}"
        if sub_id
        else f"{archive} — {sub_desc}"
    )
    for archive, _, subs in _TAXONOMY
    for sub_id, sub_desc in subs
}

ALL_CATEGORIES: tuple[str, ...] = tuple(sorted(CATEGORY_LABELS.keys()))

CURATED_CATEGORIES: tuple[str, ...] = ALL_CATEGORIES


def _archive_ids(archive: str) -> list[str]:
    return [c for c in ALL_CATEGORIES if c == archive or c.startswith(f"{archive}.")]


PRESETS: dict[str, list[str]] = {
    "ML / Deep Learning": ["cs.AI", "cs.LG", "stat.ML"],
    "NLP": ["cs.AI", "cs.CL"],
    "Computer Vision": ["cs.AI", "cs.CV", "cs.LG"],
    "Information Retrieval": ["cs.CL", "cs.IR", "cs.LG"],
    "Astrophysics (all)": _archive_ids("astro-ph"),
    "Biology (q-bio, all)": _archive_ids("q-bio"),
    "Chemistry (physics.chem-ph)": ["physics.chem-ph"],
    "Computer Science (all)": _archive_ids("cs"),
    "Condensed Matter (all)": _archive_ids("cond-mat"),
    "Economics (all)": _archive_ids("econ"),
    "Electrical Eng. / Signals (all)": _archive_ids("eess"),
    "Finance (q-fin, all)": _archive_ids("q-fin"),
    "Mathematics (all)": _archive_ids("math") + ["math-ph"],
    "Nuclear Physics (all)": ["nucl-ex", "nucl-th"],
    "Physics (all)": (
        _archive_ids("physics")
        + ["gr-qc", "hep-ex", "hep-lat", "hep-ph", "hep-th", "math-ph", "quant-ph"]
        + _archive_ids("cond-mat")
        + _archive_ids("astro-ph")
    ),
    "Quantum Physics": ["quant-ph"],
    "Statistics (all)": _archive_ids("stat"),
}


_CATEGORY_RE = re.compile(r"^[a-z][a-z\-]*(?:\.[A-Za-z][A-Za-z\-]*)?$")


class InvalidCategoryError(ValueError):
    pass


def validate_category(category: str) -> str:
    if not _CATEGORY_RE.match(category):
        raise InvalidCategoryError(
            f"{category!r} is not a valid ArXiv category "
            f"(expected form like 'cs.AI', 'physics.chem-ph', or 'hep-ex')"
        )
    if category not in CATEGORY_LABELS:
        raise InvalidCategoryError(f"{category!r} is not a known ArXiv category id")
    return category


def normalize_categories(categories: list[str] | None) -> list[str]:
    if not categories:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in categories:
        c = raw.strip()
        if not c or c in seen:
            continue
        validate_category(c)
        seen.add(c)
        out.append(c)
    return out
