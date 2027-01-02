"""교재 판본을 등록, 준비, 전환, 복구한다. 교재 글은 화면에 적지 않는다."""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from contents import manual_load, manual_revisions
from contents.manual_ids import read_approved
from contents.manual_parser import MANUALS, ManualError, file_sha256, read_pdf
from contents.manual_revisions import RevisionError
from contents.models import ManualRevision


class Command(BaseCommand):
    help = "교재 판본을 등록(register), 준비(prepare), 전환(activate)합니다. 준비까지는 회원에게 보이는 내용이 바뀌지 않습니다."

    def add_arguments(self, parser):
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("list", help="판본 목록")
        register = actions.add_parser("register", help="교재 PDF를 초안으로 등록")
        register.add_argument("manual", choices=MANUALS)
        register.add_argument("pdf")
        register.add_argument("--ids", metavar="CSV", required=True, help="승인된 동작 ID 기준표")
        register.add_argument("--edition", required=True, help="교재에 적힌 판본 이름")
        prepare = actions.add_parser("prepare", help="임베딩과 Neo4j를 준비하고 두 DB를 대조. 이전 판본 복구에도 사용")
        prepare.add_argument("--same-motion", action="append", default=[], metavar="ID",
                             help="Neo4j의 이름이 교재와 다르지만 같은 동작인 ID")
        activate = actions.add_parser("activate", help="준비한 판본으로 전환")
        activate.add_argument("--remove-from-chat", action="store_true", help="외부 AI 승인 전이라 챗봇에서 교재를 뺌")
        reembed = actions.add_parser("reembed", help="임베딩 모델이 바뀌었을 때 사용 중인 판본을 다시 임베딩")
        stop = actions.add_parser("stop", help="준비를 그만둠")
        approve = actions.add_parser("approve", help="기관의 승인을 기록")
        approve.add_argument("kind", choices=("member", "external-ai"), help="회원 공개 또는 외부 AI 사용")
        approve.add_argument("--cancel", action="store_true", help="승인을 취소")
        for action in (prepare, activate, reembed, stop, approve):
            action.add_argument("revision", type=int, help="판본 번호")

    def handle(self, *args, action, **options):
        try:
            getattr(self, f"run_{action}")(options)
        except (ManualError, RevisionError) as error:
            raise CommandError(str(error)) from None

    def run_list(self, options):
        for item in ManualRevision.objects.defer("documents").order_by("manual", "id"):
            approvals = [label for label, value in (
                ("회원 공개 승인", item.member_approved_at), ("외부 AI 승인", item.external_ai_approved_at)) if value]
            self.stdout.write(f"{item.pk} {item.manual} {item.status} {item.edition} "
                              f"sha256 {item.source_sha256[:12]} {', '.join(approvals) or '승인 전'}")
        for warning in manual_load.find_warnings():
            self.stdout.write(self.style.WARNING(f"[확인] {warning}"))

    def run_register(self, options):
        pdf, ids = Path(options["pdf"]), Path(options["ids"])
        for path in (pdf, ids):
            if not path.is_file():
                raise CommandError(f"파일을 찾지 못했습니다: {path}")
        manual = options["manual"]
        revision, created = manual_load.register(
            manual, read_pdf(pdf), file_sha256(pdf), options["edition"], read_approved(ids)[manual])
        self.stdout.write(f"{'등록했습니다' if created else '이미 등록한 교재입니다'}: 판본 {revision.pk} ({revision.status})")

    def run_prepare(self, options):
        self.stdout.write(f"Neo4j {settings.NEO4J_URI or '설정 없음'}")
        created, renamed = manual_load.prepare(options["revision"], options["same_motion"], self.stdout.write)
        if renamed:
            self.stdout.write(f"관리자가 정한 이름을 그대로 둔 동작: {', '.join(renamed)}")
        self.stdout.write(self.style.SUCCESS(f"준비와 대조를 마쳤습니다. 새 임베딩 {created}개. 회원에게 보이는 내용은 그대로입니다."))

    def run_activate(self, options):
        counts = manual_load.activate(options["revision"], options["remove_from_chat"])
        self.stdout.write(self.style.SUCCESS(
            f"전환했습니다. 챗봇 검색에서 바꾼 문서 {counts['changed']}개, 뺀 문서 {counts['removed']}개"))

    def run_reembed(self, options):
        created = manual_load.reembed(options["revision"], self.stdout.write)
        self.stdout.write(self.style.SUCCESS(f"지금 켜진 모델로 맞췄습니다. 새 임베딩 {created}개"))

    def run_stop(self, options):
        manual_load.get_manual(options["revision"])
        revision = manual_revisions.stop_preparing(options["revision"])
        self.stdout.write(f"준비를 그만두었습니다: 판본 {revision.pk} ({revision.status})")

    def run_approve(self, options):
        kind = options["kind"].replace("-", "_")
        manual_load.set_approval(options["revision"], kind, not options["cancel"])
        self.stdout.write(f"{'승인을 취소했습니다' if options['cancel'] else '승인을 기록했습니다'}: {options['kind']}")
