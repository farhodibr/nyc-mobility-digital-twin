"""Testing verified XGBoost model loading."""

import json
from pathlib import Path
from typing import cast
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest
import xgboost as xgb

from ride_demand.modeling.artifact import (
    ArtifactIntegrityError,
)
from ride_demand.modeling.contract import (
    FeatureContract,
    FeatureContractError,
)
from ride_demand.modeling.inference import (
    PredictionValidationError,
    build_feature_matrix,
    convert_categorical_columns,
    load_verified_booster,
    predict_demand,
    prepare_feature_frame,
    validate_categorical_values,
)


def test_load_verified_booster_rejects_mismatch_before_loading(
    tmp_path: Path,
) -> None:
    """Checking that an unverified file never reaches XGBoost."""

    model_path = tmp_path / "xgboost_model.json"
    metadata_path = tmp_path / "metadata.json"

    model_path.write_bytes(b"not-an-xgboost-model")

    metadata_payload = {
        "model_sha256": "0" * 64,
    }

    metadata_path.write_text(
        json.dumps(metadata_payload),
        encoding="utf-8",
    )

    with pytest.raises(
        ArtifactIntegrityError,
        match="does not match metadata",
    ):
        load_verified_booster(model_path, metadata_path)


def test_prepare_feature_frame_accepts_exact_order() -> None:
    """Checking exact feature order and defensive copying."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    prepared_frame = prepare_feature_frame(frame, contract)

    assert prepared_frame.equals(frame)

    assert prepared_frame is not frame


def test_prepare_feature_frame_rejects_changed_order() -> None:
    """Checking that changed feature order is rejected."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_b": [3.0, 4.0],
            "feature_a": [1.0, 2.0],
        }
    )

    with pytest.raises(
        FeatureContractError,
        match="names and order",
    ):
        prepare_feature_frame(frame, contract)


def test_prepare_feature_frame_does_not_mutate_original() -> None:
    """Checking that changes to the prepared frame do not affect the input."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    prepared_frame = prepare_feature_frame(frame, contract)

    # Changing one value in the returned DataFrame.
    prepared_frame.loc[0, "feature_a"] = 999.0

    assert prepared_frame.loc[0, "feature_a"] == 999.0
    assert frame.loc[0, "feature_a"] == 1


def test_validate_categorical_values_rejects_unexpected_level() -> None:
    """Checking that a category absent from training is rejected."""

    frame = pd.DataFrame(
        {
            "day_of_week": [0],
            "forecast_horizon": [1],
            "hour_of_day": [12],
            "location_id": [100],
            "month": [13],
        }
    )

    with pytest.raises(
        FeatureContractError,
        match="month.*13",
    ):
        validate_categorical_values(frame)


def test_validate_categorical_values_accepts_valid_levels() -> None:
    """Checking that valid training categories are accepted."""

    frame = pd.DataFrame(
        {
            "day_of_week": [0, 6],
            "forecast_horizon": [1, 6],
            "hour_of_day": [0, 23],
            "location_id": [1, 263],
            "month": [1, 12],
        }
    )

    validate_categorical_values(frame)


def test_validate_categorical_values_rejects_missing_value() -> None:
    """Checking that missing categorical values are rejected."""

    frame = pd.DataFrame(
        {
            "day_of_week": [0],
            "forecast_horizon": [1],
            "hour_of_day": [12],
            "location_id": [None],
            "month": [8],
        }
    )

    with pytest.raises(
        FeatureContractError,
        match="location_id.*missing",
    ):
        validate_categorical_values(frame)


def test_convert_categorical_columns_uses_fixed_levels() -> None:
    """Checking categorical dtype and complete training levels."""

    frame = pd.DataFrame(
        {
            "day_of_week": [2],
            "forecast_horizon": [3],
            "hour_of_day": [14],
            "location_id": [100],
            "month": [8],
        }
    )

    converted_frame = convert_categorical_columns(frame)

    assert isinstance(
        converted_frame["month"].dtype,
        pd.CategoricalDtype,
    )

    assert tuple(converted_frame["month"].cat.categories) == tuple(range(1, 13))


def test_prepare_feature_frame_converts_categorical_features() -> None:
    """Checking categorical conversion through the public preparation function."""

    categorical_names = (
        "day_of_week",
        "forecast_horizon",
        "hour_of_day",
        "location_id",
        "month",
    )

    contract = FeatureContract(
        feature_names=categorical_names,
        feature_types=("c",) * 5,
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "day_of_week": [2],
            "forecast_horizon": [3],
            "hour_of_day": [14],
            "location_id": [100],
            "month": [8],
        }
    )

    prepared_frame = prepare_feature_frame(frame, contract)

    assert all(
        isinstance(prepared_frame[feature_name].dtype, pd.CategoricalDtype)
        for feature_name in categorical_names
    )


def test_build_feature_matrix_preserves_contract() -> None:
    """Checking matrix dimensions, feature names, and feature types."""

    categorical_names = (
        "day_of_week",
        "forecast_horizon",
        "hour_of_day",
        "location_id",
        "month",
    )

    contract = FeatureContract(
        feature_names=categorical_names,
        feature_types=("c",) * 5,
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "day_of_week": [2, 3],
            "forecast_horizon": [1, 2],
            "hour_of_day": [14, 15],
            "location_id": [100, 101],
            "month": [8, 8],
        }
    )

    feature_matrix = build_feature_matrix(frame, contract)

    assert feature_matrix.num_row() == 2
    assert feature_matrix.num_col() == 5
    assert feature_matrix.feature_names == list(contract.feature_names)

    assert feature_matrix.feature_types == list(contract.feature_types)


def test_predict_demand_clips_negative_predictions() -> None:
    """Checking nonnegative prediction clipping and output dtype."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    booster_mock = Mock()
    booster_mock.predict.return_value = np.array(
        [-2.5, 4.5],
        dtype=np.float32,
    )
    booster = cast(xgb.Booster, booster_mock)

    predictions = predict_demand(
        booster,
        frame,
        contract,
    )

    np.testing.assert_array_equal(
        predictions,
        np.array(
            [0.0, 4.5],
            dtype=np.float32,
        ),
    )

    assert predictions.dtype == np.float32


def test_predict_demand_rejects_prediction_count_mismatch() -> None:
    """Checking that every input row receives one prediction."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    booster_mock = Mock()
    booster_mock.predict.return_value = np.array(
        [4.5],
        dtype=np.float32,
    )
    booster = cast(xgb.Booster, booster_mock)

    with pytest.raises(
        PredictionValidationError,
        match="2.*1",
    ):
        predict_demand(
            booster,
            frame,
            contract,
        )


def test_predict_demand_rejects_nonfinite_predictions() -> None:
    """Checking that NaN and infinite predictions are rejected."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    booster_mock = Mock()
    booster_mock.predict.return_value = np.array(
        [np.nan, np.inf],
        dtype=np.float32,
    )
    booster = cast(xgb.Booster, booster_mock)

    with pytest.raises(
        PredictionValidationError,
        match="finite",
    ):
        predict_demand(
            booster,
            frame,
            contract,
        )


def test_predict_demand_rejects_multidimensional_predictions() -> None:
    """Checking that prediction output is one-dimensional."""

    contract = FeatureContract(
        feature_names=("feature_a", "feature_b"),
        feature_types=("float", "float"),
        order_must_match_exactly=True,
    )

    frame = pd.DataFrame(
        {
            "feature_a": [1.0, 2.0],
            "feature_b": [3.0, 4.0],
        }
    )

    booster_mock = Mock()
    booster_mock.predict.return_value = np.array(
        [[1.0], [2.0]],
        dtype=np.float32,
    )
    booster = cast(xgb.Booster, booster_mock)

    with pytest.raises(
        PredictionValidationError,
        match="one-dimensional",
    ):
        predict_demand(
            booster,
            frame,
            contract,
        )
