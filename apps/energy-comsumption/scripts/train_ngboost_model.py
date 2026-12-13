# %%
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.datasets import (
    PATH_TO_METADATA,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
    load_and_prepare_metadata,
)
from ngboost import NGBRegressor
from ngboost.distns import Gamma, Laplace, LogNormal, Normal
from ngboost.scores import CRPScore, LogScore
from sklearn.experimental import enable_halving_search_cv
from sklearn.inspection import permutation_importance
from sklearn.metrics import make_scorer, mean_pinball_loss
from sklearn.model_selection import (
    HalvingRandomSearchCV,
    RandomizedSearchCV,
    train_test_split,
)
from sklearn.tree import DecisionTreeRegressor

# %%
prepared_metadata_df = load_and_prepare_metadata(PATH_TO_METADATA.resolve())

# %%
features = prepared_metadata_df[TRAINING_COLUMNS]
targets = prepared_metadata_df[TARGET_COLUMN_NAME]
features_train, features_test, targets_train, targets_test = train_test_split(
    features, targets, random_state=42
)


# %%
# Hyperparameter-tuning
def neg_winkler_scorer_90(estimator, X, y_true, alpha=0.10):
    y_dist = estimator.pred_dist(X)
    lower = y_dist.ppf(alpha / 2)
    upper = y_dist.ppf(1 - alpha / 2)
    width = upper - lower

    below = (lower - y_true) * (y_true < lower)
    above = (y_true - upper) * (y_true > upper)
    winkler = width + (2.0 / alpha) * (below + above)
    return -float(np.mean(winkler))


def coverage_error_90(estimator, X, y_true, target_cov=0.90):
    y_dist = estimator.pred_dist(X)
    lower = y_dist.ppf(0.05)
    upper = y_dist.ppf(0.95)
    actual_cov = np.mean((y_true >= lower) & (y_true <= upper))
    return abs(actual_cov - target_cov)


def negative_95_pinball(estimator, features, targets):
    upper = estimator.pred_dist(features).dist.ppf(0.95)
    return -mean_pinball_loss(targets, upper, alpha=0.95)


param_grid = {
    "Dist": [Normal, LogNormal, Laplace],
    "Score": [LogScore, CRPScore],
    "minibatch_frac": [0.3, 0.5, 0.8, 1],
    "Base": [
        DecisionTreeRegressor(max_depth=2, min_samples_leaf=10),
        DecisionTreeRegressor(max_depth=3, min_samples_leaf=20),
        DecisionTreeRegressor(max_depth=4, min_samples_leaf=30),
    ],
    "early_stopping_rounds": [10, 20, 30],
    "learning_rate": [0.005, 0.01, 0.03],
    "n_estimators": [700, 900, 1100],
    "col_sample": [0.7, 0.85, 1.0],
}

ngb = NGBRegressor(verbose=False, random_state=42)

search = HalvingRandomSearchCV(
    estimator=ngb,
    param_distributions=param_grid,
    # n_iter=20,
    # scoring=negative_95_pinball,
    n_jobs=-1,
    random_state=42,
    error_score="raise",
)

search.fit(features_train, targets_train)

print("Best Params:", search.best_params_)
print("Best Score:", -search.best_score_)

# 5. Verify 90% coverage on holdout test set
best_dist = search.best_estimator_.pred_dist(features_test)
lower_90 = best_dist.ppf(0.05)
upper_90 = best_dist.ppf(0.95)
test_coverage = np.mean((targets_test >= lower_90) & (targets_test <= upper_90))
print(f"Test 90% Interval Coverage: {test_coverage:.2%}")

# %%
actual = targets_test.to_numpy()
comparison = []
predictions = {}
models = {}
for name, distribution in (
    ("Normal", Normal),
    ("LogNormal", LogNormal),
    ("Laplace", Laplace),
):
    model = NGBRegressor(**search.best_params_)
    model.fit(features_train, targets_train)
    models[name] = model
    dist = model.pred_dist(features_test).dist
    predicted = np.asarray(dist.mean())
    raw_lower = dist.ppf(0.05)
    raw_upper = dist.ppf(0.95)
    predictions[name] = (predicted, raw_lower, raw_upper)
    comparison.append(
        {
            "Distribution": name,
            "MAE (kWh)": np.mean(np.abs(actual - predicted)),
            "NLL": -np.mean(dist.logpdf(actual)),
            "Pinball 5% (kWh)": mean_pinball_loss(actual, raw_lower, alpha=0.05),
            "Pinball 95% (kWh)": mean_pinball_loss(actual, raw_upper, alpha=0.95),
            "90% coverage": np.mean((actual >= raw_lower) & (actual <= raw_upper)),
            "Mean width (kWh)": np.mean(raw_upper - raw_lower),
        }
    )

print(pd.DataFrame(comparison).set_index("Distribution").round(3).to_string())


# %%


# A larger score means shuffling the feature worsens the upper-quantile prediction.
importance = {}
for name, fitted_model in models.items():
    result = permutation_importance(
        fitted_model,
        features_test,
        targets_test,
        scoring=negative_95_pinball,
        n_repeats=10,
        random_state=42,
    )
    importance[name] = result.importances_mean

print("95% quantile permutation importance (increase in pinball loss, kWh):")
print(
    pd.DataFrame(importance, index=features_test.columns)
    .sort_values("Normal", ascending=False)
    .round(3)
    .to_string()
)

# %%
fig, axes = plt.subplots(3, 2, figsize=(13, 13))
for (name, (predicted, lower, upper)), (ax_scatter, ax_intervals) in zip(
    predictions.items(), axes
):
    ax_scatter.scatter(actual, predicted, alpha=0.5)
    limits = [min(actual.min(), predicted.min()), max(actual.max(), predicted.max())]
    ax_scatter.plot(limits, limits, "k--")
    ax_scatter.set(xlabel="Actual", ylabel="Predicted mean", title=f"{name}: accuracy")

    order = np.argsort(predicted)
    x = np.arange(len(order))
    ax_intervals.fill_between(
        x, lower[order], upper[order], alpha=0.25, label="90% interval"
    )
    ax_intervals.plot(x, predicted[order], label="Predicted mean")
    ax_intervals.scatter(x, actual[order], s=12, color="black", label="Actual")
    ax_intervals.set(
        xlabel="Test trips (sorted by predicted consumption)",
        ylabel="Consumption",
        title=f"{name}: predictive uncertainty",
    )
    ax_intervals.legend()

plt.tight_layout()
plt.show()

# %%
