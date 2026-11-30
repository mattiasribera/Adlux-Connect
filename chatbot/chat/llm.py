"""LLM client. The provider is chosen with LLM_PROVIDER:

- ollama (default): local model through Ollama. OLLAMA_BASE_URL, LLM_MODEL (default llama3.2).
- openai: any OpenAI-compatible Chat Completions API (OpenRouter, Groq, LM Studio...).
  LLM_BASE_URL (e.g. https://api.groq.com/openai/v1), LLM_MODEL (required), LLM_API_KEY (optional).
- anthropic: any Anthropic-compatible Messages API (Anthropic, or a proxy such as free-claude-code).
  LLM_BASE_URL (e.g. http://localhost:8082), LLM_MODEL (required), LLM_API_KEY (optional).
"""
import json
import os
import urllib.error
import urllib.request

from .assistant import active, build_prompt

TEMPERATURE = 0.1
TIMEOUT_SECONDS = 120


class LLMError(Exception):
    pass


class OllamaClient:
    def __init__(self):
        from langchain_ollama import OllamaLLM  # imported here: the openai provider does not need it
        self.model = OllamaLLM(
            model=os.environ.get('LLM_MODEL', 'llama3.2'),
            temperature=TEMPERATURE,
            base_url=os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434'),
        )

    def complete(self, prompt):
        return self.model.invoke(input=prompt)


class _HTTPClient:
    """Shared plumbing of the HTTP providers: configuration, POST and error mapping."""
    provider = ''

    def __init__(self, base_url=None, model=None, api_key=None, opener=urllib.request.urlopen):
        self.base_url = (base_url or os.environ.get('LLM_BASE_URL', '')).rstrip('/')
        self.model = model or os.environ.get('LLM_MODEL', '')
        self.api_key = api_key if api_key is not None else os.environ.get('LLM_API_KEY', '')
        if not self.base_url or not self.model:
            raise LLMError(f'LLM_PROVIDER={self.provider} needs LLM_BASE_URL and LLM_MODEL')
        self.opener = opener

    def _post(self, path, payload, headers):
        request = urllib.request.Request(
            f'{self.base_url}{path}', data=json.dumps(payload).encode(),
            headers={'Content-Type': 'application/json', **headers}, method='POST')
        try:
            with self.opener(request, timeout=TIMEOUT_SECONDS) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as error:
            raise LLMError(f'LLM API answered {error.code}') from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise LLMError(f'LLM API unreachable: {error}') from error


class OpenAICompatibleClient(_HTTPClient):
    provider = 'openai'

    def complete(self, prompt):
        headers = {'Authorization': f'Bearer {self.api_key}'} if self.api_key else {}
        data = self._post('/chat/completions', {
            'model': self.model,
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': TEMPERATURE,
            'stream': False,
        }, headers)
        try:
            return data['choices'][0]['message']['content'].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise LLMError('unexpected LLM API response') from error


class AnthropicCompatibleClient(_HTTPClient):
    provider = 'anthropic'
    # Room for models that reason before answering; the FAQ answers themselves are short.
    MAX_TOKENS = 1024

    def complete(self, prompt):
        headers = {'anthropic-version': '2023-06-01'}
        if self.api_key:
            headers['x-api-key'] = self.api_key
        data = self._post('/v1/messages', {
            'model': self.model,
            'max_tokens': self.MAX_TOKENS,
            'messages': [{'role': 'user', 'content': prompt}],
        }, headers)
        try:
            text = ''.join(b.get('text', '') for b in data['content'] if b.get('type') == 'text').strip()
        except (KeyError, TypeError, AttributeError) as error:
            raise LLMError('unexpected LLM API response') from error
        if not text:
            raise LLMError('LLM API returned no text')
        return text


PROVIDERS = {'ollama': OllamaClient, 'openai': OpenAICompatibleClient, 'anthropic': AnthropicCompatibleClient}

client = None


def make_client(provider=None):
    provider = (provider or os.environ.get('LLM_PROVIDER', 'ollama')).lower()
    if provider not in PROVIDERS:
        raise LLMError(f"unknown LLM_PROVIDER '{provider}'; use: {', '.join(PROVIDERS)}")
    return PROVIDERS[provider]()


def initialise_model():
    global client
    client = make_client()


def generate_response(user_query, retrieved_data):
    if client is None:
        initialise_model()
    return client.complete(build_prompt(active(), user_query, retrieved_data))
