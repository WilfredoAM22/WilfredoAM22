
import json
import os
import random
import re
import tempfile
from pathlib import Path

ROWS = 6
COLS = 6
MINES = 6

STATE_FILE = Path(os.environ.get("STATE_FILE", "minesweeper_state.json"))
README_FILE = Path(os.environ.get("README_FILE", "README.md"))

START_MARKER = "<!-- MINESWEEPER:START -->"
END_MARKER = "<!-- MINESWEEPER:END -->"

STATUS_VALUES = {"playing", "won", "lost"}
COORDINATE_PATTERN = re.compile(r"^minesweeper:([A-F][1-6])$", re.I)


def neighbors(row, col):
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue

            nr, nc = row + dr, col + dc

            if 0 <= nr < ROWS and 0 <= nc < COLS:
                yield nr, nc


def new_game(wins=0, losses=0):
    mine_positions = set(
        random.sample(range(ROWS * COLS), MINES)
    )

    board = []

    for row in range(ROWS):
        current_row = []

        for col in range(COLS):
            position = row * COLS + col

            if position in mine_positions:
                current_row.append("M")
            else:
                count = sum(
                    nr * COLS + nc in mine_positions
                    for nr, nc in neighbors(row, col)
                )
                current_row.append(count)

        board.append(current_row)

    return {
        "board": board,
        "revealed": [
            [False for _ in range(COLS)]
            for _ in range(ROWS)
        ],
        "status": "playing",
        "last_player": "Nadie aún",
        "wins": wins,
        "losses": losses,
        "processed_issues": []
    }


def validate_state(state):
    if not isinstance(state, dict):
        raise ValueError("El estado debe ser un objeto JSON.")

    required = {
        "board",
        "revealed",
        "status",
        "last_player",
        "wins",
        "losses"
    }

    if not required.issubset(state):
        raise ValueError("Faltan campos obligatorios.")

    board = state["board"]
    revealed = state["revealed"]

    if not isinstance(board, list) or len(board) != ROWS:
        raise ValueError("Dimensiones incorrectas del tablero.")

    if not isinstance(revealed, list) or len(revealed) != ROWS:
        raise ValueError("Dimensiones incorrectas de revelado.")

    for row in range(ROWS):
        if not isinstance(board[row], list) or len(board[row]) != COLS:
            raise ValueError("Fila incorrecta en el tablero.")

        if not isinstance(revealed[row], list) or len(revealed[row]) != COLS:
            raise ValueError("Fila incorrecta en revelado.")

        for col in range(COLS):
            if not isinstance(revealed[row][col], bool):
                raise ValueError("Casilla revelada inválida.")

            value = board[row][col]

            if value != "M" and (
                type(value) is not int or not 0 <= value <= 8
            ):
                raise ValueError("Valor de casilla inválido.")

    mine_count = sum(
        value == "M"
        for row in board
        for value in row
    )

    if mine_count != MINES:
        raise ValueError("El tablero debe tener exactamente seis minas.")

    for row in range(ROWS):
        for col in range(COLS):
            if board[row][col] == "M":
                continue

            expected = sum(
                board[nr][nc] == "M"
                for nr, nc in neighbors(row, col)
            )

            if board[row][col] != expected:
                raise ValueError("Conteo incorrecto de minas adyacentes.")

    if state["status"] not in STATUS_VALUES:
        raise ValueError("Estado de partida inválido.")

    for key in ("wins", "losses"):
        if type(state[key]) is not int or state[key] < 0:
            raise ValueError(f"Contador inválido: {key}.")

    if not isinstance(state["last_player"], str):
        raise ValueError("Jugador inválido.")

    processed = state.setdefault("processed_issues", [])

    if not isinstance(processed, list):
        raise ValueError("Registro de Issues inválido.")

    if any(type(issue) is not int or issue < 1 for issue in processed):
        raise ValueError("Número de Issue inválido.")

    return state


def load_state():
    if not STATE_FILE.exists():
        return new_game()

    try:
        with STATE_FILE.open("r", encoding="utf-8") as file:
            state = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError("No se puede leer el estado privado.") from error

    return validate_state(state)


def save_state(state):
    validate_state(state)

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        dir=STATE_FILE.parent,
        prefix=".minesweeper-",
        suffix=".tmp"
    )

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(
                state,
                file,
                ensure_ascii=False,
                indent=2
            )
            file.write("\n")

        os.replace(temporary_name, STATE_FILE)

    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def reveal(state, row, col):
    if state["status"] != "playing":
        return "La partida ya terminó."

    if state["revealed"][row][col]:
        return "Esa casilla ya fue revelada."

    board = state["board"]
    revealed = state["revealed"]

    if board[row][col] == "M":
        state["status"] = "lost"
        state["losses"] += 1

        for r in range(ROWS):
            for c in range(COLS):
                if board[r][c] == "M":
                    revealed[r][c] = True

        return "💥 Has encontrado una mina. Partida perdida."

    pending = [(row, col)]

    while pending:
        current_row, current_col = pending.pop()

        if revealed[current_row][current_col]:
            continue

        if board[current_row][current_col] == "M":
            continue

        revealed[current_row][current_col] = True

        if board[current_row][current_col] == 0:
            for nr, nc in neighbors(current_row, current_col):
                if not revealed[nr][nc] and board[nr][nc] != "M":
                    pending.append((nr, nc))

    safe_revealed = sum(
        revealed[r][c] and board[r][c] != "M"
        for r in range(ROWS)
        for c in range(COLS)
    )

    if safe_revealed == ROWS * COLS - MINES:
        state["status"] = "won"
        state["wins"] += 1
        return "🏆 ¡Victoria! Has descubierto todas las casillas seguras."

    return "✅ Jugada registrada correctamente."


def render_markdown(state):
    board = state["board"]
    revealed = state["revealed"]

    lines = [
        "### 💣 Buscaminas comunitario",
        "",
        f"**Estado:** {state['status']}  ",
        f"**Último jugador:** {state['last_player']}  ",
        f"**Victorias:** {state['wins']} · **Derrotas:** {state['losses']}",
        "",
        "Selecciona una casilla creando un Issue con el formato "
        "`minesweeper:A1`.",
        "",
        "|   | A | B | C | D | E | F |",
        "|---|---|---|---|---|---|---|"
    ]

    for row in range(ROWS):
        cells = []

        for col in range(COLS):
            if revealed[row][col]:
                value = board[row][col]

                if value == "M":
                    symbol = "💥"
                elif value == 0:
                    symbol = "⬜"
                else:
                    symbol = str(value)
            else:
                symbol = "⬛"

            cells.append(symbol)

        lines.append(
            f"| {row + 1} | " + " | ".join(cells) + " |"
        )

    return "\n".join(lines)


def update_readme(state):
    if not README_FILE.exists():
        raise FileNotFoundError("No se encontró README.md.")

    content = README_FILE.read_text(encoding="utf-8")

    if content.count(START_MARKER) != 1:
        raise ValueError("Marcador START inexistente o duplicado.")

    if content.count(END_MARKER) != 1:
        raise ValueError("Marcador END inexistente o duplicado.")

    start = content.index(START_MARKER) + len(START_MARKER)
    end = content.index(END_MARKER)

    if start > end:
        raise ValueError("Los marcadores están desordenados.")

    replacement = "\n\n" + render_markdown(state) + "\n\n"

    updated = content[:start] + replacement + content[end:]

    if updated != content:
        README_FILE.write_text(updated, encoding="utf-8")


def main():
    if not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("Falta GITHUB_TOKEN.")

    issue_title = os.environ.get("ISSUE_TITLE", "").strip()
    issue_author = os.environ.get("ISSUE_AUTHOR", "Desconocido")
    issue_number = os.environ.get("ISSUE_NUMBER", "")

    state = load_state()

    if issue_number:
        try:
            issue_number = int(issue_number)
        except ValueError as error:
            raise ValueError("Número de Issue inválido.") from error

        if issue_number in state["processed_issues"]:
            return

    if issue_title.lower() == "minesweeper:reset":
        state = new_game(
            wins=state["wins"],
            losses=state["losses"]
        )
        message = "🔄 Partida reiniciada."

    else:
        match = COORDINATE_PATTERN.fullmatch(issue_title)

        if not match:
            raise ValueError("Formato inválido. Usa minesweeper:A1.")

        coordinate = match.group(1).upper()

        col = ord(coordinate[0]) - ord("A")
        row = int(coordinate[1]) - 1

        message = reveal(state, row, col)

    state["last_player"] = issue_author

    if issue_number:
        state["processed_issues"].append(issue_number)
        state["processed_issues"] = state["processed_issues"][-500:]

    save_state(state)
    update_readme(state)

    print(message)


if __name__ == "__main__":
    main()
# CONTENIDO PENDIENTE
