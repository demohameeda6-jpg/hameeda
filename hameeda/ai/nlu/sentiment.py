import re

from ..inference_client import inference

NEG = re.compile(r"\b(worst|useless|pathetic|stupid|idiot|rubbish|nonsense|ridiculous|horrible|terrible|fraud|scam|cheat|"
                 r"angry|upset|frustrat\w*|annoy\w*|irritat\w*|disappoint\w*|fed up|waste|bakwas|bekar|pagal|bad|hate|never)\b", re.IGNORECASE)
POS = re.compile(r"\b(great|good|nice|awesome|excellent|perfect|love|thanks|thank you|helpful|wonderful|amazing|"
                 r"accha|badhiya|shukriya|dhanyawad|super|happy)\b", re.IGNORECASE)


def lexicon(text: str) -> float:
    t = text or ""
    neg, pos = len(NEG.findall(t)), len(POS.findall(t))
    if "???" in t or "!!!" in t:
        neg += 1
    if neg == pos == 0:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / (pos + neg)))


def score(texts):
    model = inference.sentiment(texts)
    if model is not None:
        return model
    return [lexicon(t) for t in texts]


def conversation_sentiment(user_turns) -> float:
    recent = [t for t in user_turns[-5:] if t]
    if not recent:
        return 0.0
    vals = score(recent)
    weights = [1 + i for i in range(len(vals))]
    return round(sum(v * w for v, w in zip(vals, weights)) / sum(weights), 3)
