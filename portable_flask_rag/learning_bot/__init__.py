from __future__ import annotations

from .bot_configs import BotSettings


def create_app(settings: BotSettings | None = None):
    # Imports stay inside the factory so the content-export script can reuse the
    # embedding code before Flask is installed in a fresh environment.
    from pathlib import Path

    from flask import Flask

    from .bot_embedding import EmbeddingService
    from .generation import AnswerGenerator
    from .retrieval import RetrievalIndex
    from .routes import web

    package_root = Path(__file__).resolve().parent.parent
    settings = settings or BotSettings.from_env(package_root)
    settings.validate()

    app = Flask(
        __name__,
        template_folder=str(package_root / "templates"),
        static_folder=str(package_root / "static"),
    )
    app.config.update(
        SECRET_KEY=settings.secret_key,
        MAX_CONTENT_LENGTH=32 * 1024,
        JSON_SORT_KEYS=False,
    )

    embeddings = EmbeddingService(settings)
    index = RetrievalIndex(settings=settings, embeddings=embeddings)
    generator = AnswerGenerator(settings=settings)

    app.extensions["bot_settings"] = settings
    app.extensions["bot_embeddings"] = embeddings
    app.extensions["bot_index"] = index
    app.extensions["bot_generator"] = generator
    app.register_blueprint(web)
    return app


__all__ = ["create_app", "BotSettings"]

