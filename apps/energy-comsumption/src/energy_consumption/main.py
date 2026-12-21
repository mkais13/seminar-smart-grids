"""Command-line interface for the energy model comparison."""

from __future__ import annotations

import argparse
from pathlib import Path

from energy_consumption.comparison import (
    DEFAULT_N_ITER,
    DEFAULT_RESULTS_DIR,
    run_comparison,
)
from energy_consumption.datasets import (
    DEFAULT_CV_FOLDS,
    DEFAULT_RANDOM_STATE,
    DEFAULT_TEST_SIZE,
    PATH_TO_METADATA,
    SplitStrategy,
)


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tune, train, and compare NGBoost and histogram gradient boosting."
    )
    parser.add_argument(
        "--coverage-probability",
        type=float,
        default=0.95,
        help="Target quantile probability, for example 0.95 for the 95th percentile.",
    )
    parser.add_argument("--data-path", type=Path, default=PATH_TO_METADATA)
    parser.add_argument("--results-dir", type=Path, default=DEFAULT_RESULTS_DIR)
    return parser


def main(argv: list[str] | None = None) -> None:
    arguments = build_argument_parser().parse_args(argv)
    run_comparison(
        coverage_probability=arguments.coverage_probability,
        data_path=arguments.data_path,
        results_dir=arguments.results_dir,
        split_strategy=SplitStrategy.TEMPORAL,
        test_size=DEFAULT_TEST_SIZE,
        cv_folds=DEFAULT_CV_FOLDS,
        random_state=DEFAULT_RANDOM_STATE,
        n_iter=DEFAULT_N_ITER,
        n_jobs=1,
    )


if __name__ == "__main__":
    main()
