"""Update the persisted Pong game, SVG, README block, and issue comment."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import quote

try:
    from .pong_engine import (
        BALL_SIZE,
        BOARD_HEIGHT,
        BOARD_WIDTH,
        CPU_PADDLE_X,
        PADDLE_HEIGHT,
        PADDLE_WIDTH,
        PLAYER_PADDLE_X,
        DEFAULT_CONFIG,
        TurnResult,
        new_game,
        normalize_config,
        simulate_turn,
        validate_state,
    )
except ImportError:
    from pong_engine import (  # type: ignore[no-redef]
        BALL_SIZE,
        BOARD_HEIGHT,
        BOARD_WIDTH,
        CPU_PADDLE_X,
        PADDLE_HEIGHT,
        PADDLE_WIDTH,
        PLAYER_PADDLE_X,
        DEFAULT_CONFIG,
        TurnResult,
        new_game,
        normalize_config,
        simulate_turn,
        validate_state,
    )

ROOT = Path(__file__).resolve().parents[1]
START_MARKER = "<!-- PONG:START -->"
END_MARKER = "<!-- PONG:END -->"
TITLE_PATTERN = re.compile(r"pong\|(up|stay|down)\Z")
REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
ACTION_LABELS = {"up": "▲ SUBIR", "stay": "● QUIETO", "down": "▼ BAJAR"}
ACTION_BODY = "Pulsa Submit new issue sin cambiar el título"
SVG_NS = "http://www.w3.org/2000/svg"
SEGMENTS = {
    "0": "abcdef",
    "1": "bc",
    "2": "abged",
    "3": "abgcd",
    "4": "fgbc",
    "5": "afgcd",
    "6": "afgecd",
    "7": "abc",
    "8": "abcdefg",
    "9": "abfgcd",
}


def parse_issue_title(title: str) -> str | None:
    """Return the whitelisted action for an exact title, or None."""
    if not isinstance(title, str):
        return None
    match = TITLE_PATTERN.fullmatch(title)
    return match.group(1) if match else None


def load_config(root: Path = ROOT) -> dict[str, int | float]:
    path = root / "data" / "pong-config.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"No se pudo leer data/pong-config.json: {error}") from error
    if not isinstance(config, dict) or set(config) != set(DEFAULT_CONFIG):
        raise ValueError(
            "data/pong-config.json debe contener exactamente los siete parámetros."
        )
    return normalize_config(config)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def state_json(state: Mapping[str, Any]) -> str:
    return json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def render_svg(
    state: Mapping[str, Any],
    result: TurnResult | None = None,
    config: Mapping[str, Any] | None = None,
) -> str:
    """Render a static SVG or an animated replay of the most recent turn."""
    validate_state(state, config)
    duration = 0.0
    if result is not None:
        duration = max(
            0.15,
            result.trajectory[-1]["t"],
            result.cpu_trajectory[-1]["t"],
        ) + 2.5

    left_paddle = [
        f'<rect x="{PLAYER_PADDLE_X}" y="{_number(state["player_y"])}" '
        f'width="{PADDLE_WIDTH}" height="{PADDLE_HEIGHT}" fill="#E6EDF3">'
    ]
    right_paddle = [
        f'<rect x="{CPU_PADDLE_X}" y="{_number(state["cpu_y"])}" '
        f'width="{PADDLE_WIDTH}" height="{PADDLE_HEIGHT}" fill="#E6EDF3">'
    ]
    ball = [
        f'<rect x="{_number(state["ball_x"])}" y="{_number(state["ball_y"])}" '
        f'width="{BALL_SIZE}" height="{BALL_SIZE}" fill="#E6EDF3">'
    ]

    if result is not None:
        player_times = [0.0, min(0.15, duration - 2.5)]
        left_paddle.append(
            _animate(
                "y",
                [result.player_from, result.player_to],
                player_times,
                duration,
            )
        )
        right_paddle.append(
            _animate(
                "y",
                [point["y"] for point in result.cpu_trajectory],
                [point["t"] for point in result.cpu_trajectory],
                duration,
            )
        )
        ball.extend([
            _animate(
                "x",
                [point["x"] for point in result.trajectory],
                [point["t"] for point in result.trajectory],
                duration,
            ),
            _animate(
                "y",
                [point["y"] for point in result.trajectory],
                [point["t"] for point in result.trajectory],
                duration,
            ),
        ])

    left_paddle.append("</rect>")
    right_paddle.append("</rect>")
    ball.append("</rect>")
    left_score = _render_digit(
        str(state["score_player"]),
        342,
        32,
        "#3FB950",
    )
    right_score = _render_digit(
        str(state["score_cpu"]),
        434,
        32,
        "#D29922",
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="{SVG_NS}" width="800" height="400" '
        'viewBox="0 0 800 400" shape-rendering="crispEdges">\n'
        "  <defs>\n"
        '    <clipPath id="boardClip"><rect x="1" y="1" width="798" '
        'height="398"/></clipPath>\n'
        "  </defs>\n"
        '  <rect x="0" y="0" width="800" height="400" fill="#0D1117"/>\n'
        '  <g clip-path="url(#boardClip)">\n'
        '    <line x1="400" y1="0" x2="400" y2="400" stroke="#E6EDF3" '
        'stroke-width="2" stroke-dasharray="8 10"/>\n'
        f"    {left_score}\n"
        f"    {right_score}\n"
        f"    {''.join(left_paddle)}\n"
        f"    {''.join(right_paddle)}\n"
        f"    {''.join(ball)}\n"
        "  </g>\n"
        '  <rect x="0.5" y="0.5" width="799" height="399" fill="none" '
        'stroke="#30363D" stroke-width="1"/>\n'
        "</svg>\n"
    )


def render_readme_block(
    state: Mapping[str, Any],
    repo: str,
    branch: str,
) -> str:
    if not REPO_PATTERN.fullmatch(repo):
        raise ValueError("PONG_REPO debe tener el formato owner/repository.")
    image_branch = quote(branch, safe="/")
    image_url = (
        f"https://raw.githubusercontent.com/{repo}/{image_branch}/assets/pong.svg"
        f"?v={state['turn']}"
    )
    title_url = (
        f"https://raw.githubusercontent.com/{repo}/{image_branch}/assets/pong-title.svg"
    )
    action_links = []
    for action in ("up", "stay", "down"):
        title = quote(f"pong|{action}", safe="")
        body = quote(ACTION_BODY, safe="")
        url = f"https://github.com/{repo}/issues/new?title={title}&body={body}"
        icon, label = ACTION_LABELS[action].split(" ", 1)
        action_links.append(
            f'<td align="center" bgcolor="#24334A">'
            f'<a href="{html.escape(url, quote=True)}">'
            f"<kbd>{icon}</kbd><br><strong>{label}</strong></a></td>"
        )

    last_action = ACTION_LABELS[state["last_move"]]
    author = html.escape(state["last_author"], quote=True)
    lines = [
        START_MARKER,
        "",
        "<sub><code>04 / ARCADE MODE</code></sub><br>",
        "<sub><code>PLAYER 01 · SYSTEM ONLINE</code></sub>",
        "",
        f'<h1 align="center"><img src="{title_url}" alt="PONG" width="280"></h1>',
        "",
        "<sub><code>&gt; PONG --INTERACTIVE · DISPLAY 01</code></sub>",
        "",
        '<table align="center" width="100%" border="1" cellpadding="12" cellspacing="0">',
        "<tr>",
        '<td align="left"><sub><code>ARCADE DISPLAY / ORIGINAL SVG</code></sub></td>',
        '<td align="right"><sub><code>800 × 400</code></sub></td>',
        "</tr>",
        '<tr><td colspan="2" align="center" bgcolor="#070F18">',
        f'<img src="{image_url}" alt="Tablero Pong de WilfredoAM22" width="800">',
        "</td></tr>",
        "</table>",
        "",
        '<table align="center" width="100%" border="1" cellpadding="8" cellspacing="0">',
        '<tr><th colspan="3" align="center"><sub><code>'
        "INPUT / MOVIMIENTO DE PALETA IZQUIERDA"
        "</code></sub></th></tr>",
        "<tr>",
        *action_links,
        "</tr>",
        "</table>",
        "",
        '<table align="center" width="100%" border="1" cellpadding="8" cellspacing="0">',
        '<tr><th align="center"><sub><code>OUTPUT / SCOREBOARD'
        "</code></sub></th></tr>",
        '<tr><td align="left" bgcolor="#16202F">',
        (
            "<code>&gt; SCORE VISITANTES "
            f"{state['score_player']} : CPU {state['score_cpu']} | "
            f"LAST {last_action} @{author}</code><br>"
        ),
        (
            "<code>&gt; RECORD VISITANTES "
            f"{state['wins_player']} : CPU {state['wins_cpu']}</code>"
        ),
        "</td></tr>",
        "</table>",
        "",
        END_MARKER,
    ]
    return "\n".join(lines)


def replace_readme_block(content: str, replacement: str) -> str:
    if content.count(START_MARKER) != 1 or content.count(END_MARKER) != 1:
        raise ValueError(
            "README.md debe contener exactamente una pareja de marcadores PONG."
        )
    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )
    updated, count = pattern.subn(lambda _: replacement, content, count=1)
    if count != 1:
        raise ValueError("No se pudo reemplazar el bloque del README.")
    return updated


def render_comment(
    author: str,
    action: str,
    result: TurnResult,
    reset_notice: str = "",
) -> str:
    descriptions = []
    hits = sum(event.startswith("hit_") for event in result.events)
    bounces = result.events.count("wall_bounce")
    if hits:
        descriptions.append(f"{hits} golpe(s) de paleta")
    if bounces:
        descriptions.append(f"{bounces} rebote(s) en pared")
    if result.outcome == "point_player":
        descriptions.append("punto para visitantes")
    elif result.outcome == "point_cpu":
        descriptions.append("punto para la CPU")
    elif result.outcome == "win_player":
        descriptions.append("victoria de visitantes")
    elif result.outcome == "win_cpu":
        descriptions.append("victoria de la CPU")
    if not descriptions:
        descriptions.append("la pelota sigue en juego")

    state = result.state
    marker = f"{state['score_player']} - {state['score_cpu']}"
    record = f"{state['wins_player']} - {state['wins_cpu']}"
    prefix = f"{reset_notice}\n\n" if reset_notice else ""
    return (
        f"{prefix}🏓 @{author} movió {ACTION_LABELS[action]}. "
        f"Resultado: {', '.join(descriptions)}. "
        f"Marcador visitantes–CPU: **{marker}**. "
        f"Récord: **{record}**."
    )


def initialize(
    root: Path = ROOT,
    repo: str = "WilfredoAM22/WilfredoAM22",
    branch: str = "main",
    seed: int | None = None,
) -> dict[str, Any]:
    config = load_config(root)
    state = new_game(seed=secrets.randbits(64) if seed is None else seed)
    validate_state(state, config)
    _write_game_files(root, state, None, repo, branch)
    return state


def process_issue(
    title: str,
    author: str,
    repo: str = "WilfredoAM22/WilfredoAM22",
    branch: str = "main",
    root: Path = ROOT,
    comment_file: Path | None = None,
) -> bool:
    action = parse_issue_title(title)
    if action is None:
        _write_output("valid=false")
        _write_comment(
            "Issue ignorado: el título debe ser exactamente "
        "pong|up, pong|stay o pong|down.",
            comment_file,
        )
        return False

    _write_output("valid=true")
    config = load_config(root)
    state_path = root / "data" / "pong-state.json"
    reset_notice = ""
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        validate_state(state, config)
    except FileNotFoundError:
        state = new_game(seed=secrets.randbits(64))
        reset_notice = "El estado no existía; inicié una partida nueva."
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as error:
        state = new_game(seed=secrets.randbits(64))
        reset_notice = f"El estado estaba dañado; inicié una partida nueva ({error})."

    result = simulate_turn(state, action, author, config)
    _write_game_files(root, result.state, result, repo, branch)
    _write_comment(render_comment(author, action, result, reset_notice), comment_file)
    return True


def _write_game_files(
    root: Path,
    state: Mapping[str, Any],
    result: TurnResult | None,
    repo: str,
    branch: str,
) -> None:
    config = load_config(root)
    validate_state(state, config)
    readme_path = root / "README.md"
    try:
        readme = readme_path.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"No se pudo leer README.md: {error}") from error
    block = render_readme_block(state, repo, branch)
    updated_readme = replace_readme_block(readme, block)
    svg = render_svg(state, result, config)

    atomic_write_text(root / "data" / "pong-state.json", state_json(state))
    atomic_write_text(root / "assets" / "pong.svg", svg)
    atomic_write_text(readme_path, updated_readme)


def _render_digit(digit: str, x: int, y: int, color: str) -> str:
    segment_rectangles = {
        "a": (x + 4, y, 16, 4),
        "b": (x + 20, y + 4, 4, 14),
        "c": (x + 20, y + 22, 4, 14),
        "d": (x + 4, y + 36, 16, 4),
        "e": (x, y + 22, 4, 14),
        "f": (x, y + 4, 4, 14),
        "g": (x + 4, y + 18, 16, 4),
    }
    return "".join(
        f'<rect x="{sx}" y="{sy}" width="{width}" height="{height}" '
        f'fill="{color}"/>'
        for segment, (sx, sy, width, height) in segment_rectangles.items()
        if segment in SEGMENTS[digit]
    )


def _animate(
    attribute: str,
    values: list[float],
    times: list[float],
    duration: float,
) -> str:
    if len(values) != len(times) or not values:
        raise ValueError("Trayectoria de animación vacía o inconsistente.")
    normalized_times = [max(0.0, min(time / duration, 1.0)) for time in times]
    normalized_times.append(1.0)
    animation_values = [_number(value) for value in values]
    animation_values.append(animation_values[-1])
    key_times = ";".join(_number(value) for value in normalized_times)
    return (
        f'<animate attributeName="{attribute}" values="{";".join(animation_values)}" '
        f'keyTimes="{key_times}" calcMode="linear" dur="{_number(duration)}s" '
        'repeatCount="indefinite"/>'
    )


def _number(value: float) -> str:
    return f"{float(value):.6f}".rstrip("0").rstrip(".") or "0"


def _write_output(line: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(line + "\n")


def _write_comment(message: str, comment_file: Path | None = None) -> None:
    target = comment_file
    if target is None:
        value = os.environ.get("PONG_COMMENT_FILE")
        target = Path(value) if value else None
    if target is not None:
        atomic_write_text(target, message.rstrip() + "\n")
    else:
        print(message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true", help="initialize the game")
    args = parser.parse_args(argv)
    repo = os.environ.get("PONG_REPO", "WilfredoAM22/WilfredoAM22")
    branch = os.environ.get("PONG_BRANCH", "main")
    comment_value = os.environ.get("PONG_COMMENT_FILE")
    comment_file = Path(comment_value) if comment_value else None

    if args.init:
        initialize(ROOT, repo, branch)
        print("Partida Pong inicializada.")
        return 0

    title = os.environ.get("ISSUE_TITLE", "")
    author = os.environ.get("ISSUE_AUTHOR", "")
    try:
        processed = process_issue(
            title,
            author,
            repo,
            branch,
            ROOT,
            comment_file,
        )
    except Exception as error:
        _write_comment(
            f"No se pudo procesar el turno de Pong: {error}",
            comment_file,
        )
        print(f"Error procesando Pong: {error}", file=sys.stderr)
        return 1
    return 0 if processed or parse_issue_title(title) is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
