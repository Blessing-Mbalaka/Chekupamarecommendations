import json
from pathlib import Path

from django.core.management.base import BaseCommand

from recommendations.evaluation import run_offline_benchmark


class Command(BaseCommand):
    help = "Evaluate recommendation ranking and RAG retrieval on the local labelled benchmark."

    def add_arguments(self, parser):
        parser.add_argument("--k", type=int, default=5)
        parser.add_argument("--output", type=Path)

    def handle(self, *args, **options):
        results = run_offline_benchmark(k=options["k"])
        payload = json.dumps(results, indent=2, ensure_ascii=False)
        if options["output"]:
            options["output"].parent.mkdir(parents=True, exist_ok=True)
            options["output"].write_text(payload + "\n", encoding="utf-8")
            self.stdout.write(self.style.SUCCESS(f"Wrote {options['output']}"))
        else:
            self.stdout.write(payload)
