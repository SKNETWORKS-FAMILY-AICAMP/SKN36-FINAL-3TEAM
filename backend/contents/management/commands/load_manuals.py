"""강사용 교재 PDF를 챗봇 검색용으로 PostgreSQL에 넣는다."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from contents.embeddings import EMBEDDING_ERRORS, embed_texts
from contents.manual_chunks import STRATEGIES, build_chunks, render
from contents.manual_parser import MANUALS, ManualError, file_sha256, normalize, parse_manual, read_pdf
from contents.models import DocumentAlias, ExerciseLink, ExerciseMuscle, ManualDocument, SearchChunk

BATCH = 8


class Command(BaseCommand):
    help = "교재 PDF를 동작별로 나누어 저장합니다. --apply가 없으면 확인만 하고 저장하지 않습니다."

    def add_arguments(self, parser):
        for manual in MANUALS:
            parser.add_argument(f"--{manual}", metavar="PDF", help=f"{manual} 교재 PDF 파일 위치")
        parser.add_argument("--apply", action="store_true", help="임베딩을 만들고 DB에 저장합니다.")

    def handle(self, *args, **options):
        files = {manual: options[manual] for manual in MANUALS if options[manual]}
        if not files:
            raise CommandError("--mat 또는 --reformer로 교재 PDF 파일을 적어 주세요.")
        parsed = {}
        for manual, name in files.items():
            path = Path(name)
            if not path.is_file():
                raise CommandError(f"파일을 찾지 못했습니다: {path}")
            try:
                parsed[manual] = parse_manual(manual, read_pdf(path)), file_sha256(path)
            except ManualError as error:
                raise CommandError(f"{manual}: {error}") from None
            documents = parsed[manual][0]
            counts = ", ".join(
                f"{strategy}={sum(len(build_chunks(item, strategy)) for item in documents)}" for strategy in STRATEGIES)
            motions = sum(item.kind == "exercise" for item in documents)
            self.stdout.write(f"{manual}: motions={motions} guides={len(documents) - motions} chunks {counts}")
        if not options["apply"]:
            self.stdout.write("CHECK ONLY. 저장하려면 --apply를 붙이세요.")
            return
        for manual, (documents, sha256) in parsed.items():
            vectors, created = self.embed_all(manual, documents)
            with transaction.atomic():
                save_manual(manual, documents, sha256, vectors)
            self.stdout.write(self.style.SUCCESS(f"SAVED {manual}: documents={len(documents)} embedded={created}"))

    def embed_all(self, manual, documents):
        """{글: 벡터}. 이미 저장된 글은 다시 임베딩하지 않는다."""
        texts = list(dict.fromkeys(
            text for item in documents for strategy in STRATEGIES for _, text in build_chunks(item, strategy)))
        vectors = dict(SearchChunk.objects.filter(document__manual=manual).values_list("content", "embedding"))
        new = [text for text in texts if text not in vectors]
        for start in range(0, len(new), BATCH):
            batch = new[start:start + BATCH]
            try:
                vectors.update(zip(batch, embed_texts(batch, timeout=300)))
            except EMBEDDING_ERRORS as error:
                raise CommandError(
                    f"Ollama에서 임베딩을 만들지 못했습니다({type(error).__name__}). "
                    "Ollama와 bge-m3를 확인하고 다시 실행하세요. 저장된 내용은 바뀌지 않았습니다.") from None
            self.stdout.write(f"{manual}: embedding {min(start + BATCH, len(new))}/{len(new)}")
        return vectors, len(new)


def save_manual(manual, documents, sha256, vectors):
    """교재 한 권을 통째로 바꾼다."""
    ManualDocument.objects.filter(manual=manual).delete()
    ManualDocument.objects.bulk_create([
        ManualDocument(
            id=item.id, manual=manual, kind=item.kind, title=item.title, chapter=item.chapter,
            page_start=item.page_start, page_end=item.page_end, sections=item.sections,
            practical_checks=item.practical_checks, spring=item.spring, footbar=item.footbar, headrest=item.headrest,
            full_text=render(item), source_sha256=sha256,
        ) for item in documents
    ])
    SearchChunk.objects.bulk_create([
        SearchChunk(document_id=item.id, strategy=strategy, part=part, content=text, embedding=vectors[text])
        for item in documents for strategy in STRATEGIES for part, text in build_chunks(item, strategy)
    ])
    exercises = [item for item in documents if item.kind == "exercise"]
    aliases = {(item.id, normalize(name)): name for item in exercises for name in (item.called, item.title) if name}
    DocumentAlias.objects.bulk_create([
        DocumentAlias(document_id=document_id, key=key, name=name) for (document_id, key), name in aliases.items()
    ])
    ExerciseMuscle.objects.bulk_create([
        ExerciseMuscle(document_id=item.id, role=name.lower(), raw_text=item.values(name)[0])
        for item in exercises for name in ("Primary", "Assisting", "Stabilising")
    ])
    ExerciseLink.objects.bulk_create([
        ExerciseLink(from_document_id=item.id, to_document_id=target, link_type=kind, source_text=text)
        for item in exercises for target, kind, text in item.links
    ])
