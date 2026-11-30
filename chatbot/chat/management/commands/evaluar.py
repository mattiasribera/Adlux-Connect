import json

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.test import Client
from django.test.utils import setup_test_environment

from chat.assistant import active
from chat.chroma_query_handler import EMBEDDING_MODEL, TOP_K, search


class Command(BaseCommand):
    help = ('Corre el eval.json del asistente activo. Por defecto pasa por el chat completo (RAG + LLM) '
            'y muestra latencia y fuente; con --recuperacion mide solo la búsqueda, sin LLM.')

    def add_arguments(self, parser):
        parser.add_argument('--recuperacion', action='store_true',
                            help='Mide acierto de la búsqueda contra el campo "expected", sin llamar al LLM.')

    def handle(self, *args, recuperacion, **opciones):
        asistente = active()
        casos = asistente.eval_questions()
        if not casos:
            self.stderr.write(f'{asistente.slug}: no hay eval.json')
            return
        self.stdout.write(f'Asistente: {asistente.name} ({asistente.slug})\n')
        if recuperacion:
            self.recuperacion(casos)
        else:
            self.chat_completo(casos)

    def recuperacion(self, casos):
        self.stdout.write(f'Embeddings: {EMBEDDING_MODEL}, top-{TOP_K}\n')
        self.stdout.write('| pregunta | esperado | 1º resultado | acierto |')
        self.stdout.write('|---|---|---|---|')
        evaluadas = primero = entre_k = 0
        for caso in casos:
            esperado = caso.get('expected', [])
            ids = [h['id'] for h in search(caso['question'], TOP_K)]
            if not esperado:
                marca = 'fuera de alcance'
            else:
                evaluadas += 1
                primero += bool(ids) and ids[0] in esperado
                entre_k += any(i in esperado for i in ids)
                marca = '1º' if ids and ids[0] in esperado else (f'top-{TOP_K}' if any(i in esperado for i in ids) else 'no')
            self.stdout.write(f"| {caso['question']} | {', '.join(esperado) or '-'} | {ids[0] if ids else '-'} | {marca} |")
        if evaluadas:
            self.stdout.write(f'\nacierto 1º: {primero}/{evaluadas} · acierto top-{TOP_K}: {entre_k}/{evaluadas}')

    def chat_completo(self, casos):
        setup_test_environment()
        admin = get_user_model().objects.filter(is_superuser=True).first()
        if admin is None:
            self.stderr.write('crea un superusuario primero (manage.py createsuperuser)')
            return
        c = Client()
        c.force_login(admin)

        filas, con_fuente = [], 0
        for caso in casos:
            q = caso['question']
            r = c.post('/chat/', data=json.dumps({'message': q}), content_type='application/json')
            d = r.json()
            lat = str(d.get('response_time', '-'))
            fuente = d.get('fuente') or '-'
            if fuente != '-':
                con_fuente += 1
            filas.append((q, lat, fuente, (d.get('response') or '')[:100].replace('\n', ' ')))

        self.stdout.write('| pregunta | latencia | fuente | respuesta |')
        self.stdout.write('|---|---|---|---|')
        for q, lat, fuente, resp in filas:
            self.stdout.write(f'| {q} | {lat} | {fuente[:60]} | {resp} |')
        self.stdout.write(f'\ncon fuente: {con_fuente}/{len(filas)}')
