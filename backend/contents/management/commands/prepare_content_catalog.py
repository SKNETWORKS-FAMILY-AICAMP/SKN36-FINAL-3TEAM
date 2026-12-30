from django.core.management.base import BaseCommand, CommandError

from config.api import ApiError
from contents.catalog import catalog_session


class Command(BaseCommand):
    help = "Prepare the unique motion ID constraint for the Neo4j content catalog."

    def handle(self, *args, **options):
        try:
            with catalog_session(max_seconds=60) as session:
                session.run(
                    "CREATE CONSTRAINT motion_id_unique IF NOT EXISTS "
                    "FOR (motion:Motion) REQUIRE motion.motion_id IS UNIQUE"
                ).consume()
                names = {row["name"] for row in session.run(
                    "SHOW CONSTRAINTS YIELD name, type, labelsOrTypes, properties "
                    "WHERE type IN ['UNIQUENESS', 'NODE_PROPERTY_UNIQUENESS'] "
                    "AND labelsOrTypes = ['Motion'] AND properties = ['motion_id'] RETURN name"
                )}
                if not names:
                    raise CommandError("Neo4j needs a unique Motion.motion_id constraint.")
        except ApiError as error:
            raise CommandError("Could not prepare the Neo4j catalog. Check connection settings.") from error
        self.stdout.write(self.style.SUCCESS("The Neo4j catalog constraint is ready."))
