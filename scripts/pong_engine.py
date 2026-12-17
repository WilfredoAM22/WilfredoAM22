"""Deterministic, side-effect-free Pong turn simulation."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Mapping

BOARD_WIDTH = 800
BOARD_HEIGHT = 400
PADDLE_WIDTH = 12
PADDLE_HEIGHT = 64
BALL_SIZE = 12
PLAYER_PADDLE_X = 32
CPU_PADDLE_X = BOARD_WIDTH - 32 - PADDLE_WIDTH
INITIAL_BALL_SPEED = 5.0
MAX_SERVE_ANGLE = math.radians(35)
MIN_SERVE_VX = INITIAL_BALL_SPEED * math.cos(MAX_SERVE_ANGLE)
MAX_BOUNCE_ANGLE = 0.9
MAX_SEED = (1 << 64) - 1
LCG_MULTIPLIER = 6364136223846793005
LCG_INCREMENT = 1442695040888963407
PLAYER_ACTIONS = ("up", "stay", "down")
MAX_SAFE_BALL_SPEED = PADDLE_WIDTH + BALL_SIZE
TICK_SECONDS = 0.15
SERVE_JUMP_SECONDS = 0.02
AUTHOR_PATTERN = re.compile(r"[A-Za-z0-9-]{1,39}\Z")
STATE_FIELDS = frozenset({
    "player_y",
    "cpu_y",
    "ball_x",
    "ball_y",
    "ball_vx",
    "ball_vy",
    "score_player",
    "score_cpu",
    "wins_player",
    "wins_cpu",
    "seed",
    "last_move",
    "last_author",
    "last_outcome",
    "turn",
})
OUTCOMES = frozenset({
    "start",
    "continue",
    "point_player",
    "point_cpu",
    "win_player",
    "win_cpu",
})

DEFAULT_CONFIG: dict[str, int | float] = {
    "ticks_per_turn": 8,
    "paddle_step": 24,
    "points_to_win": 7,
    "cpu_max_speed": 5,
    "cpu_dead_zone": 12,
    "ball_acceleration": 1.04,
    "ball_max_speed": 12,
}


@dataclass(frozen=True)
class TurnResult:
    state: dict[str, Any]
    events: tuple[str, ...]
    outcome: str
    trajectory: tuple[dict[str, float], ...]
    cpu_trajectory: tuple[dict[str, float], ...]
    player_from: float
    player_to: float
    ticks_played: int
    serve_jump: dict[str, Any] | None


def normalize_config(config: Mapping[str, Any] | None = None) -> dict[str, int | float]:
    """Merge config overrides with defaults and reject invalid values."""
    if config is None:
        return DEFAULT_CONFIG.copy()
    if not isinstance(config, Mapping):
        raise ValueError("La configuración debe ser un objeto JSON.")

    unknown_keys = set(config) - set(DEFAULT_CONFIG)
    if unknown_keys:
        raise ValueError(f"Claves de configuración desconocidas: {sorted(unknown_keys)}")

    normalized = DEFAULT_CONFIG.copy()
    normalized.update(config)

    for key in ("ticks_per_turn", "paddle_step", "points_to_win"):
        value = normalized[key]
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{key} debe ser un entero positivo.")

    for key in (
        "cpu_max_speed",
        "cpu_dead_zone",
        "ball_acceleration",
        "ball_max_speed",
    ):
        value = normalized[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} debe ser numérico.")
        if not _is_finite_number(value):
            raise ValueError(f"{key} debe ser finito.")

    if normalized["cpu_max_speed"] <= 0:
        raise ValueError("cpu_max_speed debe ser positivo.")
    if normalized["cpu_dead_zone"] < 0:
        raise ValueError("cpu_dead_zone no puede ser negativo.")
    if normalized["ball_acceleration"] < 1:
        raise ValueError("ball_acceleration debe ser al menos 1.")
    if normalized["ball_max_speed"] < INITIAL_BALL_SPEED:
        raise ValueError(f"ball_max_speed debe ser al menos {INITIAL_BALL_SPEED:g}.")
    if normalized["ball_max_speed"] > MAX_SAFE_BALL_SPEED:
        raise ValueError(
            "ball_max_speed no puede superar el ancho combinado de paleta y pelota "
            f"({MAX_SAFE_BALL_SPEED})."
        )
    return normalized


def new_game(
    seed: int = 0,
    record: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Create a centered game state and deterministic first serve."""
    _validate_seed(seed)
    if record is None:
        wins_player, wins_cpu = 0, 0
    elif (
        isinstance(record, Mapping)
        and _is_nonnegative_int(record.get("player"))
        and _is_nonnegative_int(record.get("cpu"))
    ):
        wins_player, wins_cpu = record["player"], record["cpu"]
    else:
        raise ValueError("El récord debe contener victorias válidas de player y cpu.")

    state: dict[str, Any] = {
        "player_y": float((BOARD_HEIGHT - PADDLE_HEIGHT) / 2),
        "cpu_y": float((BOARD_HEIGHT - PADDLE_HEIGHT) / 2),
        "ball_x": float((BOARD_WIDTH - BALL_SIZE) / 2),
        "ball_y": float((BOARD_HEIGHT - BALL_SIZE) / 2),
        "ball_vx": 0.0,
        "ball_vy": 0.0,
        "score_player": 0,
        "score_cpu": 0,
        "wins_player": wins_player,
        "wins_cpu": wins_cpu,
        "seed": seed,
        "last_move": "stay",
        "last_author": "Nadie",
        "last_outcome": "start",
        "turn": 0,
    }
    _serve(state, direction=None)
    validate_state(state)
    return state


def validate_state(
    state: Mapping[str, Any],
    config: Mapping[str, Any] | None = None,
) -> None:
    """Reject malformed, out-of-bounds, or impossible persisted game states."""
    if not isinstance(state, Mapping):
        raise ValueError("El estado del juego debe ser un objeto JSON.")
    settings = normalize_config(config)
    actual_fields = set(state)
    if actual_fields != STATE_FIELDS:
        missing = sorted(STATE_FIELDS - actual_fields)
        extra = sorted(actual_fields - STATE_FIELDS)
        raise ValueError(
            f"Campos de estado inválidos; faltan {missing}, sobran {extra}."
        )

    numeric_fields = ("player_y", "cpu_y", "ball_x", "ball_y", "ball_vx", "ball_vy")
    for key in numeric_fields:
        value = state[key]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not _is_finite_number(value)
        ):
            raise ValueError(f"El campo {key} debe ser un número finito.")

    if not 0 <= state["player_y"] <= BOARD_HEIGHT - PADDLE_HEIGHT:
        raise ValueError("La paleta del jugador está fuera del tablero.")
    if not 0 <= state["cpu_y"] <= BOARD_HEIGHT - PADDLE_HEIGHT:
        raise ValueError("La paleta de la CPU está fuera del tablero.")
    if not 0 <= state["ball_x"] <= BOARD_WIDTH - BALL_SIZE:
        raise ValueError("La pelota está fuera de los límites horizontales.")
    if not 0 <= state["ball_y"] <= BOARD_HEIGHT - BALL_SIZE:
        raise ValueError("La pelota está fuera de los límites verticales.")
    speed = math.hypot(state["ball_vx"], state["ball_vy"])
    if state["ball_vx"] == 0:
        raise ValueError("La velocidad horizontal de la pelota no puede ser cero.")
    if speed > settings["ball_max_speed"] + 1e-9:
        raise ValueError("La velocidad de la pelota supera ball_max_speed.")

    for key in ("score_player", "score_cpu", "wins_player", "wins_cpu", "turn"):
        if not _is_nonnegative_int(state[key]):
            raise ValueError(f"El campo {key} debe ser un entero no negativo.")
    for key in ("score_player", "score_cpu"):
        if state[key] >= settings["points_to_win"]:
            raise ValueError(f"El campo {key} debe ser menor que points_to_win.")
    _validate_seed(state["seed"])

    if state["last_move"] not in PLAYER_ACTIONS:
        raise ValueError("El último movimiento no es válido.")
    if not isinstance(state["last_author"], str) or not AUTHOR_PATTERN.fullmatch(
        state["last_author"]
    ):
        raise ValueError("El autor debe cumplir ^[A-Za-z0-9-]{1,39}$.")
    if (
        not isinstance(state["last_outcome"], str)
        or state["last_outcome"] not in OUTCOMES
    ):
        raise ValueError("El resultado del último movimiento no es válido.")


def simulate_turn(
    state: Mapping[str, Any],
    action: str,
    author: str,
    config: Mapping[str, Any] | None = None,
) -> TurnResult:
    """Apply one action and simulate until the tick limit or first point."""
    settings = normalize_config(config)
    validate_state(state, settings)
    if not isinstance(action, str) or action not in PLAYER_ACTIONS:
        raise ValueError("La acción debe ser exactamente up, stay o down.")
    if not isinstance(author, str) or not AUTHOR_PATTERN.fullmatch(author):
        raise ValueError("El autor debe cumplir ^[A-Za-z0-9-]{1,39}$.")

    next_state = dict(state)
    player_from = float(state["player_y"])
    next_state["player_y"] = _move_player(
        player_from,
        action,
        settings["paddle_step"],
    )
    next_state["last_move"] = action
    next_state["last_author"] = author
    next_state["turn"] += 1

    trajectory: list[dict[str, float]] = [
        _ball_point(next_state["ball_x"], next_state["ball_y"], 0.0)
    ]
    cpu_trajectory: list[dict[str, float]] = [
        _paddle_point(next_state["cpu_y"], 0.0)
    ]
    events: list[str] = []
    outcome = "continue"
    serve_jump: dict[str, Any] | None = None
    ticks_played = 0

    for tick in range(1, settings["ticks_per_turn"] + 1):
        ticks_played = tick
        tick_start = (tick - 1) * TICK_SECONDS
        next_state["cpu_y"] = _move_cpu(next_state, settings)
        point_result, point_time = _simulate_ball_tick(
            next_state,
            settings,
            tick_start,
            trajectory,
            events,
        )

        if point_result is None:
            _append_point(
                trajectory,
                _ball_point(
                    next_state["ball_x"],
                    next_state["ball_y"],
                    tick * TICK_SECONDS,
                ),
            )
            _append_point(
                cpu_trajectory,
                _paddle_point(next_state["cpu_y"], tick * TICK_SECONDS),
            )
            continue

        point_outcome, serve_direction = point_result
        events.append(point_outcome)
        winner = _record_point(next_state, point_outcome, settings)
        if winner is not None:
            events.append(winner)
            outcome = winner
        else:
            outcome = point_outcome

        jump_from = {
            "x": float(next_state["ball_x"]),
            "y": float(next_state["ball_y"]),
        }
        _serve(next_state, serve_direction)
        jump_to = {
            "x": float(next_state["ball_x"]),
            "y": float(next_state["ball_y"]),
        }
        jump_end = point_time + SERVE_JUMP_SECONDS
        _append_point(
            trajectory,
            _ball_point(jump_to["x"], jump_to["y"], jump_end),
        )
        serve_jump = {
            "time": point_time,
            "duration": SERVE_JUMP_SECONDS,
            "from": jump_from,
            "to": jump_to,
        }
        _append_point(
            cpu_trajectory,
            _paddle_point(next_state["cpu_y"], tick * TICK_SECONDS),
        )
        break

    next_state["last_outcome"] = outcome
    validate_state(next_state, settings)
    return TurnResult(
        state=next_state,
        events=tuple(events),
        outcome=outcome,
        trajectory=tuple(trajectory),
        cpu_trajectory=tuple(cpu_trajectory),
        player_from=player_from,
        player_to=float(next_state["player_y"]),
        ticks_played=ticks_played,
        serve_jump=serve_jump,
    )


def _simulate_ball_tick(
    state: dict[str, Any],
    config: Mapping[str, int | float],
    tick_start: float,
    trajectory: list[dict[str, float]],
    events: list[str],
) -> tuple[tuple[str, int] | None, float | None]:
    remaining = 1.0
    elapsed = 0.0

    for _ in range(8):
        collision = _next_collision(state, remaining)
        if collision is None:
            state["ball_x"] += state["ball_vx"] * remaining
            state["ball_y"] += state["ball_vy"] * remaining
            return None, None

        collision_type, collision_time, side = collision
        state["ball_x"] += state["ball_vx"] * collision_time
        state["ball_y"] += state["ball_vy"] * collision_time
        elapsed += collision_time
        remaining = max(0.0, remaining - collision_time)
        event_time = tick_start + elapsed * TICK_SECONDS

        if collision_type == "wall":
            if side == "top":
                state["ball_y"] = 0.0
                state["ball_vy"] = abs(state["ball_vy"])
            else:
                state["ball_y"] = float(BOARD_HEIGHT - BALL_SIZE)
                state["ball_vy"] = -abs(state["ball_vy"])
            events.append("wall_bounce")
            _append_point(
                trajectory,
                _ball_point(state["ball_x"], state["ball_y"], event_time),
            )
        elif collision_type == "paddle":
            _bounce_off_paddle(state, side, config)
            events.append(f"hit_{side}")
            _append_point(
                trajectory,
                _ball_point(state["ball_x"], state["ball_y"], event_time),
            )
        else:
            state["ball_x"] = 0.0 if side == "left" else float(BOARD_WIDTH - BALL_SIZE)
            _append_point(
                trajectory,
                _ball_point(state["ball_x"], state["ball_y"], event_time),
            )
            point_outcome = "point_cpu" if side == "left" else "point_player"
            serve_direction = -1 if side == "left" else 1
            return (point_outcome, serve_direction), event_time

        if remaining <= 1e-12:
            break

    if remaining > 1e-12:
        state["ball_x"] += state["ball_vx"] * remaining
        state["ball_y"] += state["ball_vy"] * remaining
    return None, None


def _next_collision(
    state: Mapping[str, Any],
    remaining: float,
) -> tuple[str, float, str] | None:
    candidates: list[tuple[float, int, str, str]] = []
    x, y = state["ball_x"], state["ball_y"]
    vx, vy = state["ball_vx"], state["ball_vy"]

    if vy < 0:
        time = (0 - y) / vy
        if -1e-12 <= time <= remaining + 1e-12:
            candidates.append((max(0.0, time), 0, "wall", "top"))
    elif vy > 0:
        time = (BOARD_HEIGHT - BALL_SIZE - y) / vy
        if -1e-12 <= time <= remaining + 1e-12:
            candidates.append((max(0.0, time), 0, "wall", "bottom"))

    if vx < 0 and x >= PLAYER_PADDLE_X + PADDLE_WIDTH:
        time = (PLAYER_PADDLE_X + PADDLE_WIDTH - x) / vx
        if -1e-12 <= time <= remaining + 1e-12:
            impact_y = y + vy * max(0.0, time)
            if _vertical_overlap(impact_y, state["player_y"]):
                candidates.append((max(0.0, time), 1, "paddle", "player"))
    elif vx > 0 and x <= CPU_PADDLE_X - BALL_SIZE:
        time = (CPU_PADDLE_X - BALL_SIZE - x) / vx
        if -1e-12 <= time <= remaining + 1e-12:
            impact_y = y + vy * max(0.0, time)
            if _vertical_overlap(impact_y, state["cpu_y"]):
                candidates.append((max(0.0, time), 1, "paddle", "cpu"))

    if vx < 0 and x >= 0:
        time = (0 - x) / vx
        if -1e-12 <= time <= remaining + 1e-12:
            candidates.append((max(0.0, time), 2, "goal", "left"))
    elif vx > 0 and x <= BOARD_WIDTH - BALL_SIZE:
        time = (BOARD_WIDTH - BALL_SIZE - x) / vx
        if -1e-12 <= time <= remaining + 1e-12:
            candidates.append((max(0.0, time), 2, "goal", "right"))

    if not candidates:
        return None
    time, _, collision_type, side = min(candidates)
    return collision_type, time, side


def _bounce_off_paddle(
    state: dict[str, Any],
    side: str,
    config: Mapping[str, int | float],
) -> None:
    paddle_y = state["player_y"] if side == "player" else state["cpu_y"]
    paddle_center = paddle_y + PADDLE_HEIGHT / 2
    ball_center = state["ball_y"] + BALL_SIZE / 2
    impact = _clamp((ball_center - paddle_center) / (PADDLE_HEIGHT / 2), -1, 1)
    angle = impact * MAX_BOUNCE_ANGLE
    speed = min(
        math.hypot(state["ball_vx"], state["ball_vy"])
        * config["ball_acceleration"],
        config["ball_max_speed"],
    )
    horizontal_direction = 1 if side == "player" else -1
    state["ball_vx"] = horizontal_direction * abs(speed * math.cos(angle))
    state["ball_vy"] = speed * math.sin(angle)
    state["ball_x"] = float(
        PLAYER_PADDLE_X + PADDLE_WIDTH
        if side == "player"
        else CPU_PADDLE_X - BALL_SIZE
    )


def _record_point(
    state: dict[str, Any],
    point_outcome: str,
    config: Mapping[str, int | float],
) -> str | None:
    if point_outcome == "point_player":
        state["score_player"] += 1
        winning_score = state["score_player"]
        record_key = "wins_player"
        winner = "win_player"
    else:
        state["score_cpu"] += 1
        winning_score = state["score_cpu"]
        record_key = "wins_cpu"
        winner = "win_cpu"

    if winning_score < config["points_to_win"]:
        return None

    state[record_key] += 1
    state["score_player"] = 0
    state["score_cpu"] = 0
    center_y = float((BOARD_HEIGHT - PADDLE_HEIGHT) / 2)
    state["player_y"] = center_y
    state["cpu_y"] = center_y
    return winner


def _serve(state: dict[str, Any], direction: int | None) -> None:
    seed = (LCG_MULTIPLIER * state["seed"] + LCG_INCREMENT) & MAX_SEED
    state["seed"] = seed
    fraction = seed / (MAX_SEED + 1)
    angle = (2 * fraction - 1) * MAX_SERVE_ANGLE
    if direction is None:
        direction = 1 if seed & 1 else -1
    speed = INITIAL_BALL_SPEED
    state["ball_x"] = float((BOARD_WIDTH - BALL_SIZE) / 2)
    state["ball_y"] = float((BOARD_HEIGHT - BALL_SIZE) / 2)
    state["ball_vx"] = direction * speed * math.cos(angle)
    state["ball_vy"] = speed * math.sin(angle)


def _move_player(y: float, action: str, step: int) -> float:
    if action == "up":
        y -= step
    elif action == "down":
        y += step
    return _clamp(y, 0, BOARD_HEIGHT - PADDLE_HEIGHT)


def _move_cpu(
    state: Mapping[str, Any],
    config: Mapping[str, int | float],
) -> float:
    target_y = state["ball_y"] + BALL_SIZE / 2 - PADDLE_HEIGHT / 2
    difference = target_y - state["cpu_y"]
    if abs(difference) <= config["cpu_dead_zone"]:
        return state["cpu_y"]

    movement = math.copysign(
        min(abs(difference), config["cpu_max_speed"]),
        difference,
    )
    return _clamp(
        state["cpu_y"] + movement,
        0,
        BOARD_HEIGHT - PADDLE_HEIGHT,
    )


def _vertical_overlap(ball_y: float, paddle_y: float) -> bool:
    return ball_y + BALL_SIZE >= paddle_y and ball_y <= paddle_y + PADDLE_HEIGHT


def _ball_point(x: float, y: float, time: float) -> dict[str, float]:
    return {"x": float(x), "y": float(y), "t": float(time)}


def _paddle_point(y: float, time: float) -> dict[str, float]:
    return {"y": float(y), "t": float(time)}


def _append_point(points: list[dict[str, float]], point: dict[str, float]) -> None:
    if points and point["t"] <= points[-1]["t"] + 1e-12:
        points[-1] = point
    else:
        points.append(point)


def _validate_seed(seed: Any) -> None:
    if not _is_nonnegative_int(seed) or seed > MAX_SEED:
        raise ValueError("La semilla debe ser un entero de 64 bits no negativo.")


def _is_nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_finite_number(value: int | float) -> bool:
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(value, maximum))
