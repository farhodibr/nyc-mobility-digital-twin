"""Shared forecast metrics for ride counts and average waiting times."""

import numpy as np
import pandas as pd


def calculate_forecast_metrics(actual, prediction):
    # Converting inputs to consistent numerical arrays.
    actual = np.asarray(
        actual,
        dtype=np.float64,
    )
    prediction = np.asarray(
        prediction,
        dtype=np.float64,
    )

    # Checking the inputs before calculating any metrics.
    assert actual.shape == prediction.shape
    assert np.isfinite(actual).all()
    assert np.isfinite(prediction).all()

    errors = prediction - actual
    absolute_errors = np.abs(errors)

    actual_total = actual.sum()
    total_sum_squares = np.sum(
        (actual - actual.mean()) ** 2
    )

    # Returning undefined ratio metrics as NaN for constant or zero-demand groups.
    wape_percent = (
        absolute_errors.sum()
        / actual_total
        * 100
        if actual_total > 0
        else np.nan
    )

    r_squared = (
        1
        - np.sum(errors**2)
        / total_sum_squares
        if total_sum_squares > 0
        else np.nan
    )

    return {
        "mae": absolute_errors.mean(),
        "rmse": np.sqrt(
            np.mean(errors**2)
        ),
        "wape_percent": wape_percent,
        "mean_bias": errors.mean(),
        "r_squared": r_squared,
    }


def compare_forecast_models(
    actual,
    model_predictions,
    model_column="model",
):
    """
    Compare multiple forecast arrays against the same observations.

    Parameters
    ----------
    actual : array-like
        Observed target values shared by every model.

    model_predictions : dict[str, array-like]
        Mapping from readable model names to aligned predictions.

    model_column : str, default="model"
        Name used for the model-label column.

    Returns
    -------
    pandas.DataFrame
        One row per model with the standard forecast metrics.
    """

    # Converting the observed values to a consistent array.
    actual = np.asarray(
        actual,
        dtype=np.float64,
    )

    if actual.ndim != 1:
        raise ValueError(
            "`actual` must be one-dimensional."
        )

    if len(actual) == 0:
        raise ValueError(
            "`actual` contains no rows."
        )

    if not model_predictions:
        raise ValueError(
            "At least one prediction array is required."
        )

    if not isinstance(model_column, str) or not model_column:
        raise ValueError(
            "`model_column` must be a nonempty string."
        )

    comparison_rows = []

    # Calculating the same metrics for every aligned model.
    for model_name, predictions in (
        model_predictions.items()
    ):
        if not isinstance(model_name, str) or not model_name:
            raise ValueError(
                "Every model must have a readable name."
            )

        predictions = np.asarray(
            predictions,
            dtype=np.float64,
        )

        if predictions.shape != actual.shape:
            raise ValueError(
                f"Prediction shape for {model_name!r} "
                "does not match the observed values."
            )

        model_metrics = calculate_forecast_metrics(
            actual=actual,
            prediction=predictions,
        )

        comparison_rows.append({
            model_column: model_name,
            **model_metrics,
        })

    comparison_results = pd.DataFrame(
        comparison_rows
    )

    # Checking that every supplied model appears exactly once.
    assert len(comparison_results) == len(
        model_predictions
    )

    assert comparison_results[
        model_column
    ].is_unique

    return comparison_results


def calculate_metrics_by_group(
    evaluation_frame,
    group_columns,
    prediction_columns,
    actual_column="total_pickups",
):
    """
    Calculate forecast metrics for multiple models within each group.

    Parameters
    ----------
    evaluation_frame : pandas.DataFrame
        Evaluation data containing actual and predicted values.

    group_columns : str or list[str]
        Column or columns defining the evaluation groups.

    prediction_columns : dict[str, str]
        Mapping from readable model names to prediction columns.

    actual_column : str, default="total_pickups"
        Column containing observed target values.

    Returns
    -------
    pandas.DataFrame
        One row per group and model.
    """

    # Standardizing a single grouping column to a list.
    if isinstance(group_columns, str):
        group_columns = [group_columns]

    group_columns = list(group_columns)

    if not group_columns:
        raise ValueError(
            "At least one grouping column is required."
        )

    if not prediction_columns:
        raise ValueError(
            "At least one prediction column is required."
        )

    required_columns = [
        actual_column,
        *group_columns,
        *prediction_columns.values(),
    ]

    missing_columns = sorted(
        set(required_columns)
        - set(evaluation_frame.columns)
    )

    if missing_columns:
        raise KeyError(
            "Evaluation columns are missing: "
            f"{missing_columns}"
        )

    if evaluation_frame.empty:
        raise ValueError(
            "The evaluation frame contains no rows."
        )

    # Rejecting missing actual or prediction values.
    metric_columns = [
        actual_column,
        *prediction_columns.values(),
    ]

    if evaluation_frame[
        metric_columns
    ].isna().any().any():
        raise ValueError(
            "Actual or prediction columns contain "
            "missing values."
        )

    grouped_metric_rows = []

    # Avoiding a one-column groupby warning.
    if len(group_columns) == 1:
        grouped_evaluation = evaluation_frame.groupby(
            group_columns[0],
            observed=True,
            dropna=False,
            sort=False,
        )
    else:
        grouped_evaluation = evaluation_frame.groupby(
            group_columns,
            observed=True,
            dropna=False,
            sort=False,
        )

    for group_key, group_frame in grouped_evaluation:
        if len(group_columns) == 1:
            group_values = (group_key,)
        else:
            group_values = tuple(group_key)

        group_identifiers = dict(
            zip(
                group_columns,
                group_values,
            )
        )

        for model_name, prediction_column in (
            prediction_columns.items()
        ):
            group_metrics = calculate_forecast_metrics(
                actual=group_frame[actual_column],
                prediction=group_frame[
                    prediction_column
                ],
            )

            grouped_metric_rows.append({
                **group_identifiers,
                "Model": model_name,
                "Rows": len(group_frame),
                **group_metrics,
            })

    grouped_metrics = pd.DataFrame(
        grouped_metric_rows
    )

    expected_rows = (
        evaluation_frame[
            group_columns
        ]
        .drop_duplicates()
        .shape[0]
        * len(prediction_columns)
    )

    assert len(grouped_metrics) == expected_rows
    assert grouped_metrics["Rows"].gt(0).all()

    return grouped_metrics
