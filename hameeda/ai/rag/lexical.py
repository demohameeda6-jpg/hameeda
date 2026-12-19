import math
import re
from collections import Counter

SPLIT_RE = re.compile(r"[\s,.;:!?()\[\]{}\"'/\\|<>@#$%^&*+=~`\u0964\u061f\u060c\u3001\u3002\uff0c-]+")
STOP = {
    "the", "a", "an", "and", "or", "for", "in", "on", "at", "to", "of", "with", "is", "are", "i", "me", "my",
    "you", "your", "we", "can", "could", "would", "please", "hi", "hello", "hey", "thanks", "thank", "want",
    "need", "looking", "show", "any", "have", "has", "do", "does", "what", "which", "how", "much", "about",
    "some", "property", "properties", "available", "interested", "like", "get", "give", "tell", "chahiye",
    "hai", "ka", "ki", "ke", "mein", "se", "ko", "kya", "koi", "aur", "bhi",
}


def tokenize(text: str):
    out = []
    for w in SPLIT_RE.split((text or "").lower()):
        if len(w) < 2 or w in STOP:
            continue
        if w.endswith("bhk") and w[:-3].isdigit():
            out += [w[:-3], "bhk"]
            continue
        out.append(w)
    return out


class BM25:
    def __init__(self, docs, k1: float = 1.4, b: float = 0.72):
        self.k1, self.b = k1, b
        self.docs = [tokenize(d) for d in docs]
        self.lens = [len(d) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if self.lens else 0.0
        self.tf = [Counter(d) for d in self.docs]
        df = Counter()
        for d in self.docs:
            df.update(set(d))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str):
        q = tokenize(query)
        out = []
        for tf, ln in zip(self.tf, self.lens):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if not f:
                    continue
                s += self.idf.get(t, 0.0) * (f * (self.k1 + 1)) / (f + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1)))
            out.append(s)
        return out
