"""Création des clients Nakala (lecture, écriture) et ShareDocs.

Seul endroit où ils sont construits : les tests les remplacent ici.
Les identifiants ShareDocs viennent de l'environnement, jamais du disque."""

from __future__ import annotations

import os
from pathlib import Path

import typer

from archives_tool.external.nakala.write_client import NakalaEcritureClient
from archives_tool.config import ConfigLocale
from archives_tool.external.sharedocs import (
    ClientShareDocs,
    ShareDocsHoteInterdit,
)
from archives_tool.external.nakala.client import (
    ClientLectureNakala,
)

_CONFIG_OPTION_NAKALA = typer.Option(
    Path("config_local.yaml"),
    "--config",
    help="Config locale (section `nakala:` requise : base_url + clé API).",
)


def _client_nakala_ou_sortie(config: ConfigLocale) -> ClientLectureNakala:
    if config.nakala is None:
        typer.echo(
            "Erreur : aucune section `nakala:` dans le config_local.yaml "
            "(base_url + api_key).",
            err=True,
        )
        raise typer.Exit(2)
    n = config.nakala
    return ClientLectureNakala(
        n.base_url, n.api_key, timeout=n.timeout, verify_ssl=n.verify_ssl
    )


def _client_ecriture_nakala_ou_sortie(config: ConfigLocale) -> NakalaEcritureClient:
    """Construit un client d'écriture Nakala depuis la config, ou sort (2)."""
    if config.nakala is None:
        typer.echo(
            "Erreur : aucune section `nakala:` dans le config_local.yaml.", err=True
        )
        raise typer.Exit(2)
    n = config.nakala
    if not n.api_key:
        typer.echo(
            "Erreur : `nakala.api_key` est obligatoire pour le dépôt (écriture).",
            err=True,
        )
        raise typer.Exit(2)
    return NakalaEcritureClient(
        n.base_url, n.api_key, timeout=n.timeout, verify_ssl=n.verify_ssl
    )


#: Identifiants ShareDocs en variables d'environnement — jamais sur disque,
#: jamais en config (cf. décision credentials, deploiement-future.md).
_ENV_SHAREDOCS_USER = "COLLEC_SHAREDOCS_USER"


_ENV_SHAREDOCS_PASS = "COLLEC_SHAREDOCS_PASS"


def _client_sharedocs_ou_sortie(
    config: ConfigLocale, base_url_override: str | None = None
) -> ClientShareDocs:
    """ClientShareDocs depuis la config (base_url + hôtes) + identifiants en
    variables d'env. Sort proprement (exit 2) si mal configuré."""
    base_url = base_url_override or (
        config.sharedocs.base_url if config.sharedocs else None
    )
    if not base_url:
        typer.echo(
            "Erreur : aucune base_url ShareDocs. Renseigner `sharedocs.base_url` "
            "dans le config_local.yaml ou passer --base-url.",
            err=True,
        )
        raise typer.Exit(2)
    user = os.environ.get(_ENV_SHAREDOCS_USER)
    password = os.environ.get(_ENV_SHAREDOCS_PASS)
    if not (user and password):
        typer.echo(
            f"Erreur : identifiants ShareDocs absents — définir {_ENV_SHAREDOCS_USER} "
            f"et {_ENV_SHAREDOCS_PASS} dans l'environnement (jamais sur disque).",
            err=True,
        )
        raise typer.Exit(2)
    hotes = (
        frozenset(config.sharedocs.hotes_autorises)
        if config.sharedocs and config.sharedocs.hotes_autorises
        else None
    )
    try:
        return ClientShareDocs(base_url, user, password, hotes_autorises=hotes)
    except ShareDocsHoteInterdit as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None
