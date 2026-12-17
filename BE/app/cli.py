"""운영 명령. 사용법: python -m app.cli <command>"""
from __future__ import annotations

from datetime import datetime, timezone

import click

from .config import load_config
from .db import connect, init_db
from .logging_config import configure_logging
from .rss_import import RssImportError, import_rss_files


@click.group()
@click.pass_context
def cli(ctx: click.Context) -> None:
    """Tech Blog Aggregator 운영 명령."""
    # 테스트에서는 obj로 설정을 넘긴다. 그 외에는 환경변수에서 읽고 DB를 준비한다.
    if not ctx.obj:
        config = load_config()
        init_db(config["DATABASE_URL"])
        configure_logging(config)
        ctx.obj = config


pass_config = click.make_pass_decorator(dict)


@cli.command("import-rss")
@click.argument("blogs_json", type=click.Path(exists=True, dir_okay=False))
@click.argument("posts_json", type=click.Path(exists=True, dir_okay=False))
@pass_config
def import_rss_command(config: dict, blogs_json: str, posts_json: str) -> None:
    """RSS 수집기가 만든 blogs.json·posts.json을 DB에 넣는다. 여러 번 실행해도 안전하다."""
    try:
        result = import_rss_files(config["DATABASE_URL"], blogs_json, posts_json)
    except RssImportError as error:
        raise click.ClickException(str(error)) from None
    click.echo(
        f"블로그 {result['blogs']}개, 새 글 {result['new']}개, "
        f"이미 있던 글 {result['existing']}개를 반영했습니다."
    )
    if result["invalid"]:
        click.echo(f"제목이나 링크가 없어 건너뛴 글: {result['invalid']}개")
    if result["unknown_blogs"]:
        click.echo("blogs.json에 없는 블로그라 건너뛴 글의 블로그: " + ", ".join(result["unknown_blogs"]))


@cli.command("prune-auth-tokens")
@pass_config
def prune_auth_tokens_command(config: dict) -> None:
    """만료된 인증 토큰을 삭제한다."""
    now = datetime.now(timezone.utc).isoformat()
    with connect(config["DATABASE_URL"]) as db:
        cursor = db.execute("DELETE FROM auth_tokens WHERE expires_at <= %s", (now,))
        action_cursor = db.execute(
            "DELETE FROM auth_action_tokens WHERE expires_at <= %s OR used_at IS NOT NULL",
            (now,),
        )
    click.echo(
        f"만료된 인증 토큰 {cursor.rowcount}개와 인증 작업 토큰 "
        f"{action_cursor.rowcount}개를 삭제했습니다."
    )


@cli.command("prune-login-attempts")
@pass_config
def prune_login_attempts_command(config: dict) -> None:
    """오래된 로그인 제한 기록을 삭제한다."""
    cutoff = int(datetime.now(timezone.utc).timestamp()) - config["AUTH_LOGIN_WINDOW_SECONDS"]
    with connect(config["DATABASE_URL"]) as db:
        cursor = db.execute(
            "DELETE FROM login_attempts WHERE window_started_at <= %s", (cutoff,)
        )
    click.echo(f"오래된 로그인 시도 기록 {cursor.rowcount}개를 삭제했습니다.")


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    cli()
