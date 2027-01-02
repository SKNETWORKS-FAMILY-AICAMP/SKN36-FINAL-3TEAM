"""강사용 교재 PDF를 나눈 결과를 확인한다. 저장은 manual_revision으로 한다."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from contents.embeddings import EMBEDDING_ERRORS, embed_texts
from contents.manual_chunks import STRATEGIES, build_chunks
from contents.manual_parser import MANUALS, ManualError, file_sha256, parse_manual, read_pdf
from contents.manual_store import chunk_texts, save_documents
from contents.models import ManualDocument, SearchChunk

BATCH = 8
# 이 명령으로 저장하면 판본 확인과 외부 AI 승인을 거치지 않고 챗봇이 교재를 쓰게 된다.
# 아래의 저장 코드는 정리할 때까지 합성 교재 테스트에서만 쓴다.
CAN_SAVE = False


class Command(BaseCommand):
    help = "교재 PDF를 동작별로 나눈 결과를 확인합니다. 저장은 manual_revision 명령으로 합니다."

    def add_arguments(self, parser):
        for manual in MANUALS:
            parser.add_argument(f"--{manual}", metavar="PDF", help=f"{manual} 교재 PDF 파일 위치")
        parser.add_argument("--apply", action="store_true", help="더 이상 쓰지 않습니다. manual_revision을 쓰세요.")

    def handle(self, *args, **options):
        if options["apply"] and not CAN_SAVE:
            raise CommandError(
                "load_manuals로는 저장할 수 없습니다. manual_revision의 register, prepare, activate를 차례로 쓰세요.")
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
            self.stdout.write("CHECK ONLY. 저장은 manual_revision 명령으로 합니다.")
            return
        for manual, (documents, sha256) in parsed.items():
            vectors, created = self.embed_all(manual, documents)
            with transaction.atomic():
                save_manual(manual, documents, sha256, vectors)
            self.stdout.write(self.style.SUCCESS(f"SAVED {manual}: documents={len(documents)} embedded={created}"))

    def embed_all(self, manual, documents):
        """{글: 벡터}. 이미 저장된 글은 다시 임베딩하지 않는다."""
        texts = chunk_texts(documents)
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
    save_documents(documents, sha256, vectors)
