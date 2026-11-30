"""Assistant profiles: the engine is domain-agnostic, each assistant is a folder.

assistants/<slug>/
    assistant.json  name, organization, description, collection (Chroma), extra instructions
    faq.json        [{"id", "question", "answer"}, ...] indexed by `manage.py indexar_faq`
    eval.json       [{"question", "expected": [faq ids]}, ...] run by `manage.py evaluar`;
                    an empty "expected" marks an out-of-scope question

The active profile comes from the ASSISTANT environment variable (default: hsjd).
"""
import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ASSISTANTS_DIR = Path(__file__).resolve().parent.parent / 'assistants'
DEFAULT_ASSISTANT = 'hsjd'


class AssistantNotFound(Exception):
    pass


@dataclass(frozen=True)
class Assistant:
    slug: str
    name: str
    organization: str
    description: str
    collection: str
    instructions: str
    faq_path: Path
    eval_path: Path

    def eval_questions(self):
        if not self.eval_path.exists():
            return []
        cases = json.loads(self.eval_path.read_text(encoding='utf-8'))
        return [c if isinstance(c, dict) else {'question': c, 'expected': []} for c in cases]


def available():
    return sorted(p.parent.name for p in ASSISTANTS_DIR.glob('*/assistant.json'))


@lru_cache(maxsize=None)
def load(slug):
    folder = ASSISTANTS_DIR / slug
    config_file = folder / 'assistant.json'
    if not config_file.exists():
        raise AssistantNotFound(
            f"assistant '{slug}' not found; available: {', '.join(available()) or 'none'}")
    data = json.loads(config_file.read_text(encoding='utf-8'))
    return Assistant(
        slug=slug,
        name=data['name'],
        organization=data['organization'],
        description=data.get('description', ''),
        collection=data.get('collection', slug),
        instructions=data.get('instructions', ''),
        faq_path=folder / 'faq.json',
        eval_path=folder / 'eval.json',
    )


def active():
    return load(os.environ.get('ASSISTANT', DEFAULT_ASSISTANT))


def collection_name():
    """Chroma collection of the active assistant; COLECCION_FAQ still overrides it."""
    return os.environ.get('COLECCION_FAQ') or active().collection


def build_prompt(assistant, question, context):
    # Minimal prompt, measured on llama3.2 3B:
    # - Without the "only the Context" rule it invented data and provenance.
    # - A block of strict rules with exact replies made it over-refuse even with the right context.
    # - The 3B model only grounds on the canonical "Context" label; "Retrieved Information" was ignored.
    # Format: instruction + Context + Question + "Answer:".
    extra = f'{assistant.instructions} ' if assistant.instructions else ''
    return (
        f'You are {assistant.name}, the AI assistant of {assistant.organization}. '
        'Answer using only the Context below. '
        "If it does not contain the answer, say you don't have that information. "
        f"{extra}Answer in the user's language. Be concise.\n\n"
        f'Context: {context}\n\n'
        f'Question: {question}\n'
        'Answer:'
    )
