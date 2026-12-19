from .openai_compat import OpenAICompatProvider, VLLMProvider
from .transformers_local import TransformersProvider

PROVIDER_CLASSES = {
    "vllm": VLLMProvider,
    "openai_compat": OpenAICompatProvider,
    "transformers": TransformersProvider,
}


def build(spec):
    cls = PROVIDER_CLASSES.get(spec.provider)
    if cls is None:
        raise ValueError(f"unknown provider {spec.provider} for model {spec.name}")
    return cls(spec)
