from litgleaner.application.context import RuntimeSettings
from litgleaner.domain.chunker import ChunkerConfig
from litgleaner.domain.embedding import EmbeddingSettings
from litgleaner.domain.hashing import stable_hash
from litgleaner.infra.config import LoadedConfig


def survey_sources_version(config: LoadedConfig) -> str:
    sources = {name: item.model_dump(mode="json") for name, item in config.sources.items()}
    fulltext = [item.model_dump(mode="json") for item in config.app.fulltext]
    return stable_hash((sources, fulltext, config.app.parser.model_dump(mode="json")))


def runtime_settings(config: LoadedConfig) -> RuntimeSettings:
    chunker = config.app.chunker
    version = survey_sources_version(config)
    return RuntimeSettings(
        max_attempts=config.app.jobs.max_attempts,
        backoff_seconds=config.app.jobs.backoff_seconds,
        max_defer_hours=config.app.jobs.max_defer_hours,
        job_concurrency=config.app.jobs.concurrency,
        assess_token_budget=config.app.assess.token_budget,
        chunker=ChunkerConfig(chunker.target_tokens, chunker.max_tokens, chunker.overlap_sentences),
        timezone=config.timezone,
        ui_language=config.app.language.ui,
        reading_language=config.app.language.reading,
        survey=config.app.survey,
        survey_sources_version=version,
        map=config.app.map,
        outline=config.app.outline,
        embedding=EmbeddingSettings.model_validate(
            config.memory.embedding.model_dump(include={"max_input_chars", "batch_size"})
        ),
        memory_policy=config.memory.candidates,
        relate=config.memory.relate,
    )
