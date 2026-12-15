"""Environnement Alembic."""

from __future__ import annotations

from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from archives_tool.db import configurer_sqlite
from archives_tool.models import Base

config = context.config
if config.config_file_name is not None:
    # `disable_existing_loggers=False` : sans ca, `fileConfig` desactive
    # TOUS les loggers deja initialises (incluant
    # `archives_tool.api.services.nakala_fichiers` et `nakala_depot`).
    # Effet de bord pernicieux : les tests `caplog` (passes 8 + 21) qui
    # tournent APRES un test ayant declenche `command.upgrade` ne
    # capturent plus aucun log -> 16 tests regressent silencieusement.
    # Decouvert passe 26-revue : interaction `test_migration` ↔ tests
    # logging des autres modules dans la meme run pytest.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Autre base que celle d'`alembic.ini` : `uv run alembic -x db=chemin upgrade
# head`. Option explicite plutôt qu'`ARCHIVES_DB` : une variable restée posée
# dans le shell ne doit pas diriger les migrations des tests vers une vraie base.
_cible = context.get_x_argument(as_dictionary=True).get("db")
if _cible:
    config.set_main_option("sqlalchemy.url", f"sqlite:///{Path(_cible).as_posix()}")


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    # Alembic met la base à jour : un retard de migration est attendu ici.
    configurer_sqlite(connectable, pour_migration=True)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
