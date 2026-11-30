from django.core.management.base import BaseCommand
from django.utils.translation import gettext as _

from chat.assistant import collection_name
from chat.chroma_query_handler import embed, open_collection
from chat.models import Interaction


class Command(BaseCommand):
    help = _('Promote highly-rated answers to the FAQ. Idempotent.')

    def add_arguments(self, parser):
        parser.add_argument('--umbral', type=int, default=3,
                            help=_('Minimum feedback to promote (default: 3).'))

    def handle(self, *args, umbral, **opciones):
        coleccion = collection_name()
        col = open_collection(create=True, name=coleccion)

        existentes = set(col.get()['ids'])
        buenas = Interaction.objects.filter(feedback__gte=umbral).order_by('created_at')
        nuevas = 0
        for inter in buenas:
            # El id en Chroma es el UUID de la Interaction: procedencia
            # incluida y segunda pasada gratis (ya existe -> se omite).
            pid = str(inter.interaction_id)
            if pid in existentes:
                continue
            emb = embed(inter.user_message)
            col.add(ids=[pid], documents=[inter.bot_response],
                    metadatas=[{'source': pid, 'question': inter.user_message}],
                    embeddings=[emb])
            nuevas += 1
        self.stdout.write(self.style.SUCCESS(
            _('{promoted} promoted (threshold {threshold}). Total in {collection}: {total}').format(
                promoted=nuevas, threshold=umbral, collection=coleccion, total=col.count())))
