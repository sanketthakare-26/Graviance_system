"""SLA breach-risk model + the statistics behind it.

Training data: the 800 history cases.
  - resolved cases: breached = days_taken > sla_days
  - unresolved cases: all 304 were still open past their SLA at the data snapshot, so they
    DID breach and count as positives (dropping them would hide the worst cases).
Features (all available the moment a grievance is filed):
  category_id, taluka, department_id, priority (1-4), sla_days, weekday, month, monsoon (Jun-Sep),
  open_load (open cases of the same department at filing time)

Three candidates are compared with repeated stratified 5-fold CV and the best AUC wins:
  baseline  = smoothed category breach rate (what a spreadsheet would give you)
  logistic  = one-hot logistic regression
  lightgbm  = small gradient-boosted trees (min 20 rows per leaf: the data is small)
The model card (metrics of all three, threshold analysis, feature importance) is saved next
to the model so the numbers in the pitch come from a file, not from memory.

CLI:  python -m app.ml.sla train
"""
import json
import sys
import threading
from datetime import date, datetime

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import HistoryCase


def model_path():
    return settings.sla_model_dir / "sla_model.joblib"


def card_path():
    return settings.sla_model_dir / "sla_model_card.json"

CAT_FEATURES = ["category_id", "taluka", "department_id"]
NUM_FEATURES = ["priority", "sla_days", "weekday", "month", "monsoon", "open_load"]
PRIORITY = {"LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}
MONSOON = {6, 7, 8, 9}


# ---------- data ----------

def history_frame(db: Session) -> pd.DataFrame:
    rows = [{"grievance_id": h.grievance_id, "category_id": h.category_id, "taluka": h.taluka,
             "department_id": h.department_id, "priority_label": h.priority, "sla_days": h.sla_days,
             "submission_date": h.submission_date, "resolution_date": h.resolution_date,
             "days_taken": h.days_taken} for h in db.scalars(select(HistoryCase))]
    df = pd.DataFrame(rows)
    df["submission_date"] = pd.to_datetime(df["submission_date"])
    df["resolution_date"] = pd.to_datetime(df["resolution_date"])
    snapshot = max(df["submission_date"].max(), df["resolution_date"].max())
    age = (snapshot - df["submission_date"]).dt.days
    resolved = df["days_taken"].notna()
    df["breached"] = np.where(resolved, df["days_taken"] > df["sla_days"], age > df["sla_days"])
    # keep only cases whose outcome is known (unresolved but still inside SLA would be unknown; none exist here)
    df = df[resolved | (age > df["sla_days"])].copy()
    df["breached"] = df["breached"].astype(int)
    df["priority"] = df["priority_label"].map(PRIORITY)
    df["weekday"] = df["submission_date"].dt.day_of_week
    df["month"] = df["submission_date"].dt.month
    df["monsoon"] = df["month"].isin(MONSOON).astype(int)
    # open load: same-department cases filed before and not yet resolved at this filing date
    sub, res, dep = df["submission_date"].values, df["resolution_date"].values, df["department_id"].values
    load = []
    for i in range(len(df)):
        open_mask = (dep == dep[i]) & (sub < sub[i]) & (pd.isna(res) | (res > sub[i]))
        load.append(int(open_mask.sum()))
    df["open_load"] = load
    df.attrs["snapshot"] = snapshot.date().isoformat()
    return df


def features_for(*, category_id: str, taluka: str | None, department_id: str, priority_label: str,
                 sla_days: int, filed_at: datetime | date, open_load: int) -> pd.DataFrame:
    month = filed_at.month
    return pd.DataFrame([{
        "category_id": category_id, "taluka": taluka or "UNKNOWN", "department_id": department_id,
        "priority": PRIORITY.get(priority_label, 2), "sla_days": sla_days, "weekday": filed_at.weekday(),
        "month": month, "monsoon": int(month in MONSOON), "open_load": open_load,
    }])


# ---------- models ----------

class CategoryRateModel:
    """Baseline: smoothed breach rate of the category (shrunk towards the global rate)."""

    def __init__(self, k: float = 5.0):
        self.k = k

    def fit(self, X: pd.DataFrame, y: np.ndarray):
        self.global_ = float(np.mean(y))
        g = pd.DataFrame({"c": X["category_id"].values, "y": y}).groupby("c")["y"].agg(["sum", "count"])
        self.rates_ = ((g["sum"] + self.k * self.global_) / (g["count"] + self.k)).to_dict()
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        p = X["category_id"].map(self.rates_).fillna(self.global_).values
        return np.column_stack([1 - p, p])


def _logistic():
    from sklearn.compose import ColumnTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CAT_FEATURES),
                             ("num", StandardScaler(), NUM_FEATURES)])
    return Pipeline([("pre", pre), ("lr", LogisticRegression(C=0.5, max_iter=2000))])


class LGBMModel:
    def __init__(self):
        self.params = dict(n_estimators=150, learning_rate=0.05, num_leaves=7, min_child_samples=20,
                           subsample=0.9, subsample_freq=1, colsample_bytree=0.9, reg_lambda=1.0, verbose=-1)

    def _prep(self, X: pd.DataFrame) -> pd.DataFrame:
        X = X[CAT_FEATURES + NUM_FEATURES].copy()
        for c in CAT_FEATURES:
            X[c] = pd.Categorical(X[c], categories=self.levels_[c])
        return X

    def fit(self, X: pd.DataFrame, y: np.ndarray):
        from lightgbm import LGBMClassifier

        self.levels_ = {c: sorted(X[c].astype(str).unique()) for c in CAT_FEATURES}
        self.model_ = LGBMClassifier(**self.params, random_state=7).fit(self._prep(X), y)
        return self

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.model_.predict_proba(self._prep(X))

    def contributions(self, X: pd.DataFrame) -> dict:
        contrib = self.model_.predict_proba(self._prep(X), pred_contrib=True)[0]
        return dict(zip(CAT_FEATURES + NUM_FEATURES, (float(v) for v in contrib[:-1])))

    def importance(self) -> dict:
        gains = self.model_.booster_.feature_importance(importance_type="gain")
        total = float(gains.sum()) or 1.0
        return {f: round(float(g) / total, 3) for f, g in zip(CAT_FEATURES + NUM_FEATURES, gains)}


CANDIDATES = {"baseline": CategoryRateModel, "logistic": _logistic, "lightgbm": LGBMModel}


def _cv(df: pd.DataFrame, make, repeats: int = 3) -> dict:
    from sklearn.metrics import brier_score_loss, roc_auc_score
    from sklearn.model_selection import StratifiedKFold

    X, y = df[CAT_FEATURES + NUM_FEATURES], df["breached"].values
    aucs, briers, oof = [], [], np.zeros(len(df))
    for r in range(repeats):
        for tr, te in StratifiedKFold(5, shuffle=True, random_state=r).split(X, y):
            m = make().fit(X.iloc[tr], y[tr])
            p = m.predict_proba(X.iloc[te])[:, 1]
            aucs.append(roc_auc_score(y[te], p))
            briers.append(brier_score_loss(y[te], p))
            if r == 0:
                oof[te] = p
    return {"auc": round(float(np.mean(aucs)), 3), "auc_std": round(float(np.std(aucs)), 3),
            "brier": round(float(np.mean(briers)), 3), "oof": oof}


def _threshold_table(y: np.ndarray, p: np.ndarray) -> list[dict]:
    out = []
    for t in (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9):
        flag = p >= t
        tp = int((flag & (y == 1)).sum())
        out.append({"threshold": t, "flagged_share": round(float(flag.mean()), 3),
                    "precision": round(tp / flag.sum(), 3) if flag.sum() else None,
                    "recall": round(tp / (y == 1).sum(), 3)})
    return out


def recommend_threshold(table: list[dict], min_precision: float = 0.90, max_flagged: float = 0.30) -> float:
    """Lowest threshold whose out-of-fold precision >= 90% while flagging <= 30% of cases.
    With a ~78% base rate, a fixed 0.6 would flag ~90% of cases: pure alert fatigue."""
    ok = [r for r in table if r["precision"] is not None and r["precision"] >= min_precision
          and r["flagged_share"] <= max_flagged]
    return min(r["threshold"] for r in ok) if ok else 0.9


def train(db: Session) -> dict:
    df = history_frame(db)
    results = {name: _cv(df, make) for name, make in CANDIDATES.items()}
    best = max(results, key=lambda n: (results[n]["auc"], -list(CANDIDATES).index(n) * 1e-9))
    X, y = df[CAT_FEATURES + NUM_FEATURES], df["breached"].values
    model = CANDIDATES[best]().fit(X, y)
    lgbm = model if best == "lightgbm" else LGBMModel().fit(X, y)  # importance is reported from LightGBM either way
    card = {
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "data_snapshot": df.attrs["snapshot"],
        "rows": int(len(df)), "positives": int(y.sum()), "base_rate": round(float(y.mean()), 3),
        "label_rule": "resolved: days_taken > sla_days; unresolved past SLA at snapshot: breached",
        "features": CAT_FEATURES + NUM_FEATURES,
        "cv": {n: {k: v for k, v in r.items() if k != "oof"} for n, r in results.items()},
        "chosen": best,
        "thresholds_oof": (table := _threshold_table(y, results[best]["oof"])),
        "recommended_early_warning_threshold": recommend_threshold(table),
        "feature_importance_lightgbm_gain": lgbm.importance(),
        "note": "Synthetic data; judging uses new cases. Treat risk as a ranking signal, not a promise.",
    }
    model_path().parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "lgbm": lgbm, "name": best}, model_path())
    card_path().write_text(json.dumps(card, indent=2), encoding="utf-8")
    return card


# ---------- runtime ----------

_loaded = None
_lock = threading.Lock()


def get_model(db: Session) -> dict:
    """Load the saved model (train it first if missing)."""
    global _loaded
    if _loaded is None:
        with _lock:
            if _loaded is None:
                if not model_path().exists():
                    train(db)
                _loaded = joblib.load(model_path())
    return _loaded


def model_card() -> dict | None:
    return json.loads(card_path().read_text(encoding="utf-8")) if card_path().exists() else None


def _contributions(bundle: dict, X: pd.DataFrame) -> dict:
    """Per-feature push on the log-odds, from the SAME model that produced the risk score."""
    name, model = bundle["name"], bundle["model"]
    if name == "lightgbm":
        return model.contributions(X)
    if name == "logistic":
        pre, lr = model.named_steps["pre"], model.named_steps["lr"]
        xt = pre.transform(X)
        xt = xt.toarray()[0] if hasattr(xt, "toarray") else np.asarray(xt)[0]
        out: dict[str, float] = {}
        for fname, value, coef in zip(pre.get_feature_names_out(), xt, lr.coef_[0]):
            orig = next(f for f in CAT_FEATURES + NUM_FEATURES if fname.split("__", 1)[1].startswith(f))
            out[orig] = out.get(orig, 0.0) + float(value * coef)
        return out
    # baseline: the category rate is the whole story
    return {"category_id": 1.0}


def predict_breach(db: Session, X: pd.DataFrame) -> tuple[float, dict]:
    bundle = get_model(db)
    p = float(bundle["model"].predict_proba(X)[0, 1])
    try:
        top = sorted(_contributions(bundle, X).items(), key=lambda kv: -abs(kv[1]))[:3]
        drivers = [{"feature": f, "value": X.iloc[0][f].item() if hasattr(X.iloc[0][f], "item") else X.iloc[0][f],
                    "push": "towards breach" if v > 0 else "away from breach", "weight": round(v, 3)} for f, v in top]
    except Exception:
        drivers = []
    return p, {"model": bundle["name"], "drivers": drivers}


def reset() -> None:
    global _loaded
    _loaded = None


if __name__ == "__main__":
    from app.db.session import SessionLocal, init_db

    init_db()
    with SessionLocal() as s:
        if len(sys.argv) > 1 and sys.argv[1] == "train":
            c = train(s)
            print(json.dumps({k: c[k] for k in ("rows", "base_rate", "cv", "chosen", "thresholds_oof",
                                                 "feature_importance_lightgbm_gain")}, indent=2))
        else:
            print("usage: python -m app.ml.sla train")
