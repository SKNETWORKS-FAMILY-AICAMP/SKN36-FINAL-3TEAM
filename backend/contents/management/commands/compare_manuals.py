"""새 교재 PDF를 저장하기 전에 무엇이 바뀌는지 확인한다. 어떤 DB에도 쓰지 않는다."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import Error

from contents.manual_compare import compare, count_embeddings, find_pending, list_chapters, loads_same, read_saved
from contents.manual_ids import read_approved
from contents.manual_parser import MANUALS, ManualError, file_sha256, read_pdf


class Command(BaseCommand):
    help = "교재 PDF를 승인된 동작 ID와 저장된 교재에 대조합니다. 읽기만 하고 저장하지 않습니다."

    def add_arguments(self, parser):
        for manual in MANUALS:
            parser.add_argument(f"--{manual}", metavar="PDF", help=f"{manual} 교재 PDF 파일 위치")
        parser.add_argument("--ids", metavar="CSV", required=True, help="승인된 동작 ID 기준표")
        parser.add_argument("--no-db", action="store_true", help="저장된 교재를 읽지 않고 기준표와만 비교합니다.")

    def handle(self, *args, **options):
        files = {manual: Path(options[manual]) for manual in MANUALS if options[manual]}
        if not files:
            raise CommandError("--mat 또는 --reformer로 교재 PDF 파일을 적어 주세요.")
        for path in (*files.values(), Path(options["ids"])):
            if not path.is_file():
                raise CommandError(f"파일을 찾지 못했습니다: {path}")
        try:
            approved = read_approved(options["ids"])
        except ManualError as error:
            raise CommandError(str(error)) from None
        # 한 교재에 문제가 있어도 나머지 교재의 결과까지 보여 준다.
        stopped = [manual for manual, path in files.items()
                   if not self.check_manual(manual, path, approved[manual], not options["no_db"])]
        self.stdout.write("\nCHECK ONLY. 아무것도 저장하지 않았습니다.")
        if stopped:
            raise CommandError(f"사람이 먼저 정할 것이 있습니다: {', '.join(stopped)}")

    def check_manual(self, manual, path, approved, use_db):
        """비교 결과를 적는다. 사람이 정할 것이 없으면 True"""
        self.stdout.write(f"\n== {manual} ==")
        try:
            pages, sha256 = read_pdf(path), file_sha256(path)
            saved = read_saved(manual) if use_db else []
            result = compare(manual, pages, approved, saved, sha256)
            embeddings = count_embeddings(manual, result.documents) if use_db else None
        except ManualError as error:
            self.stdout.write(self.style.ERROR(f"멈춤: {error}"))
            return False
        except Error as error:
            raise CommandError(f"저장된 교재를 읽지 못했습니다({type(error).__name__}). "
                               "DB를 켜고 migrate했는지 확인하거나 --no-db를 붙이세요.") from None
        self.report(manual, sha256, pages, saved, result, embeddings)
        return result.ready

    def report(self, manual, sha256, pages, saved, result, embeddings):
        write = self.stdout.write
        exercises = [item for item in result.documents if item.kind == "exercise"]
        write(f"PDF {len(pages)}쪽, sha256 {sha256}")
        write(f"동작 {len(exercises)}개, 공통 안내 {len(result.documents) - len(exercises)}개, "
              f"비교 대상: {'저장된 교재' if saved else '기준표'}")
        for number, (name, count, first) in enumerate(list_chapters(result.documents), start=1):
            write(f"  {number:02d} {name}: {count}개, {first}쪽부터")

        for text in result.conflicts:
            write(self.style.ERROR(f"[충돌] {text}"))
        paired = set()
        for kind, before, item in result.pairs:
            paired |= {before.id, item.id}
            write(self.style.WARNING(f"[{kind}] {before.id}: {before.title} → {item.title} ({item.page_start}쪽)"))
        for item in result.new:
            if item.id not in paired:
                write(self.style.WARNING(f"[신규 후보] {item.title} ({item.page_start}쪽)"))
        for item in result.missing:
            if item.id not in paired:
                write(self.style.WARNING(f"[삭제 후보] {item.id}: {item.title}"))
        if result.new:
            write(f"  ID는 자동으로 정하지 않습니다. 새 동작이면 쓰지 않은 번호는 {manual}-{result.next_number:03d}부터입니다.")
        for document_id, changed in sorted(result.changes.items()):
            write(f"[변경] {document_id}: {', '.join(changed)}")
        for document_id, kind, before, after in result.links:
            write(f"[연결] {document_id} {kind}: {', '.join(before) or '없음'} → {', '.join(after) or '없음'}")
        if not saved:
            write("저장된 교재가 없어 ID와 이름, 챕터, 쪽수만 확인했습니다. 내용과 동작 교체는 비교하지 않았습니다.")
        write(f"그대로 {result.unchanged}개, 변경 {len(result.changes)}개, 신규 {len(result.new)}개, "
              f"없어짐 {len(result.missing)}개, 충돌 {len(result.conflicts)}개")
        if embeddings:
            write("새로 임베딩할 글 {0}/{1}개. 임베딩 모델이나 버전이 바뀌었으면 {1}개 모두".format(*embeddings))
        if not loads_same(manual, pages, result.documents):
            write(self.style.ERROR("[저장 금지] 지금의 load_manuals로 저장하면 동작 ID나 연결이 이 결과와 달라집니다."))
        marked, pending = find_pending(pages, result.documents)
        if marked:
            write(self.style.WARNING(f"[승인 대기 표시] {', '.join(map(str, marked))}쪽"))
        if pending:
            write(self.style.WARNING(f"[검토 중인 문구] {', '.join(pending)}"))
