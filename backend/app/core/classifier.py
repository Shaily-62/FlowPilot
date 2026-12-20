"""Explainable transaction/expense classifier: TF-IDF + Logistic Regression, with manual-correction feedback.
Low-confidence predictions are returned as 'needs_review' instead of guessed."""
from __future__ import annotations
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score

SEED: dict[str, list[str]] = {
    "rent": ["shop rent december", "monthly rent payment", "landlord rent", "rent for shop", "room rent"],
    "supplier": ["fabric purchase", "cloth supplier payment", "raw material purchase", "wholesale stock", "goods from supplier", "buttons zip thread"],
    "salary": ["staff salary", "helper wages", "assistant salary payment", "worker wages weekly", "labour charges"],
    "utilities": ["electricity bill", "water bill", "internet recharge", "broadband payment", "mobile recharge postpaid", "gas cylinder"],
    "transport": ["auto fare", "delivery charges courier", "transport of goods", "bus ticket", "tempo hire"],
    "fuel": ["petrol bike", "diesel", "fuel refill", "cng fill", "petrol pump"],
    "food": ["lunch thali", "tea and snacks", "dinner restaurant", "chai samosa", "groceries vegetables", "breakfast"],
    "repair": ["sewing machine repair", "bike service", "phone repair", "maintenance work", "tyre puncture"],
    "other": ["miscellaneous", "cash withdrawal", "gift", "donation temple", "stationery"],
}


class TransactionClassifier:
    def __init__(self, min_confidence: float = 0.45):
        self.min_confidence = min_confidence
        self.examples: list[tuple[str, str]] = [(t, c) for c, ts in SEED.items() for t in ts]
        self.feedback: list[dict] = []
        self._fit()

    def _fit(self):
        X, y = zip(*self.examples)
        self.vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), lowercase=True, sublinear_tf=True)
        self.clf = LogisticRegression(max_iter=2000, C=10.0, random_state=0).fit(self.vec.fit_transform(X), y)

    def predict(self, text: str) -> dict:
        v = self.vec.transform([text or ""])
        p = self.clf.predict_proba(v)[0]
        order = np.argsort(-p)
        cat, conf = self.clf.classes_[order[0]], float(p[order[0]])
        contrib = v.toarray()[0] * self.clf.coef_[order[0]] if len(self.clf.classes_) > 2 else v.toarray()[0]
        names = self.vec.get_feature_names_out()
        top = [names[i] for i in np.argsort(-contrib)[:3] if contrib[i] > 0]
        return dict(category=str(cat) if conf >= self.min_confidence else "needs_review", suggested=str(cat), confidence=round(conf, 3),
                    alternatives=[dict(category=str(self.clf.classes_[j]), confidence=round(float(p[j]), 3)) for j in order[1:3]],
                    explanation=f"Matched text patterns: {', '.join(top) or 'none'}", model="tfidf_logreg")

    def add_feedback(self, text: str, category: str, user_id: str | None = None) -> None:
        """Record a manual correction and refit. Corrections are stored for audit and future training."""
        text = (text or "").strip()
        if not text or not category:
            raise ValueError("text and category are required")
        self.feedback.append(dict(text=text, category=category, user_id=user_id))
        self.examples.append((text, category))
        self._fit()

    def evaluate(self, labelled: list[tuple[str, str]], folds: int = 3) -> dict:
        """Cross-validated accuracy on labelled data supplied by the caller (not the built-in seed)."""
        X, y = zip(*labelled)
        counts = {c: y.count(c) for c in set(y)}
        k = min(folds, min(counts.values()))
        if k < 2:
            return dict(status="insufficient_data", accuracy=None)
        from sklearn.pipeline import make_pipeline
        pipe = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True), LogisticRegression(max_iter=2000, C=10.0))
        sc = cross_val_score(pipe, list(X), list(y), cv=k)
        return dict(status="ok", accuracy=round(float(sc.mean()), 3), folds=k, n=len(X))
