import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils.translation import gettext as _

from chat.assistant import active, collection_name
from chat.chroma_query_handler import embed, open_collection


class Command(BaseCommand):
    help = _('Index Q&A pairs from a JSON file into Chroma. Idempotent: skips existing ids.')

    def add_arguments(self, parser):
        parser.add_argument('--archivo', default=None,
                            help=_('Path to the JSON file (relative to BASE_DIR or absolute). '
                                   'Default: faq.json of the active assistant (ASSISTANT).'))
        parser.add_argument('--coleccion', default=None,
                            help=_('Chroma collection. Default: the active assistant\'s collection.'))

    def handle(self, *args, archivo, coleccion, **opciones):
        ruta = Path(archivo) if archivo else active().faq_path
        coleccion = coleccion or collection_name()
        if not ruta.is_absolute():
            ruta = Path(settings.BASE_DIR) / ruta
        if not ruta.exists():
            raise CommandError(_('missing file: {path}').format(path=ruta))
        pares = json.loads(ruta.read_text(encoding='utf-8'))

        col = open_collection(create=True, name=coleccion)

        existentes = set(col.get()['ids'])
        nuevos = 0
        for i, par in enumerate(pares):
            pid = par.get('id', f'semilla_{i}')
            if pid in existentes:
                continue
            emb = embed(par['question'])
            col.add(ids=[pid], documents=[par['answer']],
                    metadatas=[{'source': pid, 'question': par['question']}],
                    embeddings=[emb])
            nuevos += 1
        self.stdout.write(self.style.SUCCESS(
            _('{new} new, {existing} already indexed. Total in {collection}: {total}').format(
                new=nuevos, existing=len(existentes), collection=coleccion, total=col.count())))
