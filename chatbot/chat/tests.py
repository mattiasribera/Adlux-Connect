import io
import json
import os
import urllib.error
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, SimpleTestCase

from chat import assistant as assistants
from chat.chroma_query_handler import retrieve_documents
from chat.llm import AnthropicCompatibleClient, LLMError, OpenAICompatibleClient, make_client
from chat.models import ChatSession, Interaction
from login.models import CustomUser


class AssistantProfileTests(SimpleTestCase):
    def test_every_bundled_profile_is_complete(self):
        slugs = assistants.available()
        self.assertGreaterEqual(len(slugs), 3)
        for slug in slugs:
            with self.subTest(slug=slug):
                profile = assistants.load(slug)
                self.assertTrue(profile.name and profile.organization and profile.collection)
                pairs = json.loads(profile.faq_path.read_text(encoding='utf-8'))
                self.assertTrue(pairs)
                ids = [p['id'] for p in pairs]
                self.assertEqual(len(ids), len(set(ids)), 'duplicate ids')
                for p in pairs:
                    self.assertTrue(p['question'].strip() and p['answer'].strip())
                cases = profile.eval_questions()
                self.assertTrue(cases)
                for case in cases:
                    self.assertTrue(set(case['expected']) <= set(ids), case)
                self.assertTrue(any(not c['expected'] for c in cases), 'needs an out-of-scope question')

    def test_active_profile_comes_from_environment(self):
        with mock.patch.dict(os.environ, {'ASSISTANT': 'nexview'}):
            self.assertEqual(assistants.active().organization, 'NexView Tecnología')
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(assistants.active().slug, 'hsjd')

    def test_unknown_profile_lists_the_available_ones(self):
        with self.assertRaisesMessage(assistants.AssistantNotFound, 'available: biblioteca'):
            assistants.load('no-such-assistant')

    def test_collection_follows_profile_unless_overridden(self):
        with mock.patch.dict(os.environ, {'ASSISTANT': 'biblioteca'}, clear=True):
            self.assertEqual(assistants.collection_name(), 'biblioteca')
        with mock.patch.dict(os.environ, {'ASSISTANT': 'biblioteca', 'COLECCION_FAQ': 'otra'}):
            self.assertEqual(assistants.collection_name(), 'otra')

    def test_prompt_uses_profile_identity_and_grounding_rule(self):
        prompt = assistants.build_prompt(assistants.load('nexview'), '¿Envían?', 'Sí, enviamos.')
        self.assertIn('You are Nexi, the AI assistant of NexView Tecnología.', prompt)
        self.assertIn('Answer using only the Context below.', prompt)
        self.assertIn('Prices are in bolivianos (Bs).', prompt)
        self.assertTrue(prompt.endswith('Context: Sí, enviamos.\n\nQuestion: ¿Envían?\nAnswer:'))


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class OpenAICompatibleClientTests(SimpleTestCase):
    def test_posts_chat_completion_and_returns_the_message(self):
        sent = {}

        def opener(request, timeout):
            sent['url'] = request.full_url
            sent['auth'] = request.get_header('Authorization')
            sent['body'] = json.loads(request.data)
            return FakeResponse(json.dumps({'choices': [{'message': {'content': ' Hola \n'}}]}).encode())

        client = OpenAICompatibleClient('http://localhost:8082/v1/', 'some-model', 'secret', opener=opener)
        self.assertEqual(client.complete('prompt'), 'Hola')
        self.assertEqual(sent['url'], 'http://localhost:8082/v1/chat/completions')
        self.assertEqual(sent['auth'], 'Bearer secret')
        self.assertEqual(sent['body']['model'], 'some-model')
        self.assertEqual(sent['body']['messages'], [{'role': 'user', 'content': 'prompt'}])

    def test_no_key_sends_no_authorization_header(self):
        def opener(request, timeout):
            self.assertIsNone(request.get_header('Authorization'))
            return FakeResponse(b'{"choices": [{"message": {"content": "ok"}}]}')

        self.assertEqual(OpenAICompatibleClient('http://x/v1', 'm', '', opener=opener).complete('p'), 'ok')

    def test_http_error_and_bad_payload_become_llm_errors(self):
        def failing(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 429, 'Too Many Requests', {}, None)

        with self.assertRaisesMessage(LLMError, '429'):
            OpenAICompatibleClient('http://x/v1', 'm', '', opener=failing).complete('p')
        with self.assertRaises(LLMError):
            OpenAICompatibleClient('http://x/v1', 'm', '', opener=lambda r, timeout: FakeResponse(b'{}')).complete('p')

    def test_missing_configuration_is_reported(self):
        with mock.patch.dict(os.environ, {'LLM_PROVIDER': 'openai'}, clear=True):
            with self.assertRaisesMessage(LLMError, 'LLM_BASE_URL and LLM_MODEL'):
                make_client()

    def test_anthropic_client_posts_messages_and_joins_text_blocks(self):
        sent = {}

        def opener(request, timeout):
            sent['url'] = request.full_url
            sent['key'] = request.get_header('X-api-key')
            sent['version'] = request.get_header('Anthropic-version')
            sent['body'] = json.loads(request.data)
            return FakeResponse(json.dumps({'content': [
                {'type': 'thinking', 'thinking': 'hmm'},
                {'type': 'text', 'text': 'Abrimos '}, {'type': 'text', 'text': 'a las 8.'}]}).encode())

        client = AnthropicCompatibleClient('http://localhost:8082/', 'groq/openai/gpt-oss-120b', 'k', opener=opener)
        self.assertEqual(client.complete('prompt'), 'Abrimos a las 8.')
        self.assertEqual(sent['url'], 'http://localhost:8082/v1/messages')
        self.assertEqual((sent['key'], sent['version']), ('k', '2023-06-01'))
        self.assertEqual(sent['body']['messages'], [{'role': 'user', 'content': 'prompt'}])
        self.assertEqual(sent['body']['model'], 'groq/openai/gpt-oss-120b')

    def test_anthropic_client_without_text_is_an_error(self):
        opener = lambda r, timeout: FakeResponse(b'{"content": [{"type": "thinking", "thinking": "x"}]}')
        with self.assertRaisesMessage(LLMError, 'no text'):
            AnthropicCompatibleClient('http://x', 'm', '', opener=opener).complete('p')

    def test_unknown_provider_is_rejected(self):
        with self.assertRaisesMessage(LLMError, "unknown LLM_PROVIDER 'gpt'"):
            make_client('gpt')


class ChatViewTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(username='ana', email='ana@example.com', password='x-123456')
        self.client.force_login(self.user)

    def test_login_page_shows_the_active_assistant(self):
        self.client.logout()
        with mock.patch.dict(os.environ, {'ASSISTANT': 'biblioteca'}):
            html = self.client.get('/').content.decode()
        self.assertIn('Biblioteca Municipal Los Álamos', html)
        self.assertIn('Lía', html)

    @mock.patch('chat.views.retrieve_documents', return_value=('Abrimos a las 8.', 'horario'))
    def test_llm_failure_answers_503_instead_of_crashing(self, _retrieve):
        with mock.patch('chat.views.generate_response', side_effect=LLMError('down')):
            r = self.client.post('/chat/', data=json.dumps({'message': '¿Horario?'}), content_type='application/json')
        self.assertEqual(r.status_code, 503)
        self.assertIn('response', r.json())
        self.assertFalse(Interaction.objects.exists())


class PromoteFaqTests(TestCase):
    def test_promotes_well_rated_answers_and_reports_totals(self):
        user = CustomUser.objects.create_user(username='bo', email='bo@example.com', password='x-123456')
        session = ChatSession.objects.create(user=user)
        good = Interaction.objects.create(session=session, user_message='Q1', bot_response='A1', feedback=4)
        Interaction.objects.create(session=session, user_message='Q2', bot_response='A2', feedback=1)

        collection = mock.Mock()
        collection.get.return_value = {'ids': []}
        collection.count.return_value = 1
        cmd = 'chat.management.commands.promover_faq'
        out = io.StringIO()
        with mock.patch(f'{cmd}.open_collection', return_value=collection) as opened, \
                mock.patch(f'{cmd}.embed', return_value=[0.1]), \
                mock.patch.dict(os.environ, {'ASSISTANT': 'nexview'}):
            call_command('promover_faq', stdout=out)

        collection.add.assert_called_once()
        self.assertEqual(collection.add.call_args.kwargs['ids'], [str(good.interaction_id)])
        self.assertEqual(collection.add.call_args.kwargs['documents'], ['A1'])
        self.assertEqual(opened.call_args.kwargs, {'create': True, 'name': 'nexview'})
        self.assertIn('1 promoted', out.getvalue())
        self.assertIn('nexview', out.getvalue())


class RetrievalTests(SimpleTestCase):
    def test_context_holds_every_hit_and_source_is_the_best_one(self):
        hits = [{'id': 'a', 'question': 'Q1', 'answer': 'A1', 'distance': 0.1},
                {'id': 'b', 'question': 'Q2', 'answer': 'A2', 'distance': 0.3}]
        with mock.patch('chat.chroma_query_handler.search', return_value=hits):
            context, source = retrieve_documents('x')
        self.assertEqual(context, 'Q: Q1\nA: A1\n\nQ: Q2\nA: A2')
        self.assertEqual(source, 'Q1')

    def test_nothing_indexed_returns_none(self):
        with mock.patch('chat.chroma_query_handler.search', return_value=[]):
            self.assertEqual(retrieve_documents('x'), (None, None))
