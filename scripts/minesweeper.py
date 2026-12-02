
import json
import os
import random
import re
from pathlib import Path
from urllib.parse import quote

ROWS = 6
COLS = 6
MINES = 6

STATE_FILE = Path("scripts/minesweeper_state.json")
README_FILE = Path("README.md")

REPO = "WilfredoAM22/WilfredoAM22"

START_MARKER = "<!-- MINESWEEPER:START -->"
END_MARKER = "<!-- MINESWEEPER:END -->"

NUM_EMOJIS = {
    0: "⬜",
    1: "1️⃣",
    2: "2️⃣",
    3: "3️⃣",
    4: "4️⃣",
    5: "5️⃣",
    6: "6️⃣",
    7: "7️⃣",
    8: "8️⃣",
}


def new_game(wins=0, losses=0):
    board = [[0 for _ in range(COLS)] for _ in range(ROWS)]
    revealed = [[False for _ in range(COLS)] for _ in range(ROWS)]

    positions = random.sample(
        range(ROWS * COLS),
        MINES
    )

    for position in positions:
        row, col = divmod(position, COLS)
        board[row][col] = "M"

    for row in range(ROWS):
        for col in range(COLS):
            if board[row][col] == "M":
                continue

            count = 0

            for nr, nc in neighbors(row, col):
                if board[nr][nc] == "M":
                    count += 1

            board[row][col] = count

    return {
        "board": board,
        "revealed": revealed,
        "status": "playing",
        "last_player": "Nadie aún",
        "wins": wins,
        "losses": losses,
    }


def neighbors(row, col):
    for nr in range(max(0, row - 1), min(ROWS, row + 2)):
        for nc in range(max(0, col - 1), min(COLS, col + 2)):
            if (nr, nc) != (row, col):
                yield nr, nc


def validate_state(state):
    if not isinstance(state, dict):
        raise ValueError("El estado del juego no es válido.")

    board = state.get("board")
    revealed = state.get("revealed")

    if not isinstance(board, list) or len(board) != ROWS:
        raise ValueError("El tablero tiene dimensiones incorrectas.")

    if not isinstance(revealed, list) or len(revealed) != ROWS:
        raise ValueError("La matriz de casillas reveladas no es válida.")

    for row in range(ROWS):
        if not isinstance(board[row], list) or len(board[row]) != COLS:
            raise ValueError("Una fila del tablero tiene dimensiones incorrectas.")

        if not isinstance(revealed[row], list) or len(revealed[row]) != COLS:
            raise ValueError("Una fila de casillas reveladas no es válida.")

    mine_count = sum(
        cell == "M"
        for row in board
        for cell in row
    )

    if mine_count != MINES:
        raise ValueError("El tablero no contiene exactamente seis minas.")
        
        for row in range(ROWS):
    for col in range(COLS):
        if board[row][col] == "M":
            continue

        expected = sum(
            board[nr][nc] == "M"
            for nr, nc in neighbors(row, col)
        )

        if board[row][col] != expected:
            raise ValueError(
                f"Conteo incorrecto de minas en {row}, {col}."
            )

    for row in range(ROWS):
        for col in range(COLS):
            cell = board[row][col]

            if cell != "M" and (
                not isinstance(cell, int) or not 0 <= cell <= 8
            ):
                raise ValueError("El tablero contiene valores inválidos.")

            if not isinstance(revealed[row][col], bool):
                raise ValueError("El estado de una casilla no es válido.")

    if state.get("status") not in ("playing", "won", "lost"):
        raise ValueError("El estado de la partida no es válido.")

    if not isinstance(state.get("wins"), int) or state["wins"] < 0:
        raise ValueError("El contador de victorias no es válido.")

    if not isinstance(state.get("losses"), int) or state["losses"] < 0:
        raise ValueError("El contador de derrotas no es válido.")

    if not isinstance(state.get("last_player"), str):
        raise ValueError("El nombre del último jugador no es válido.")


def load_state():
    if not STATE_FILE.exists():
        return new_game()

    try:
        with STATE_FILE.open("r", encoding="utf-8") as file:
            state = json.load(file)
    except (json.JSONDecodeError, OSError) as error:
        raise ValueError(
            "No se pudo leer el estado del juego. "
            "No se sobrescribirá el archivo."
        ) from error

    validate_state(state)
    return state


def save_state(state):
    validate_state(state)

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)

    with STATE_FILE.open("w", encoding="utf-8") as file:
        json.dump(state, file, indent=2, ensure_ascii=False)
        file.write("\n")


def reveal(state, row, col):
    if state["status"] != "playing":
        raise ValueError("La partida ya terminó.")

    if not (0 <= row < ROWS and 0 <= col < COLS):
        raise ValueError("La coordenada está fuera del tablero.")

    if state["revealed"][row][col]:
        raise ValueError("Esa casilla ya fue revelada.")

    if state["board"][row][col] == "M":
        state["revealed"][row][col] = True
        state["status"] = "lost"
        state["losses"] += 1

        for r in range(ROWS):
            for c in range(COLS):
                if state["board"][r][c] == "M":
                    state["revealed"][r][c] = True

        return

    # Descubrimiento iterativo de casillas vacías.
    pending = [(row, col)]

    while pending:
        current_row, current_col = pending.pop()

        if state["revealed"][current_row][current_col]:
            continue

        if state["board"][current_row][current_col] == "M":
            continue

        state["revealed"][current_row][current_col] = True

        if state["board"][current_row][current_col] == 0:
            for nr, nc in neighbors(current_row, current_col):
                if (
                    not state["revealed"][nr][nc]
                    and state["board"][nr][nc] != "M"
                ):
                    pending.append((nr, nc))

    safe_revealed = sum(
        state["revealed"][r][c] and state["board"][r][c] != "M"
        for r in range(ROWS)
        for c in range(COLS)
    )

    if safe_revealed == ROWS * COLS - MINES:
        state["status"] = "won"
        state["wins"] += 1


def cell_link(row, col):
    coordinate = f"{chr(65 + col)}{row + 1}"

    title = f"minesweeper:{coordinate}"
    body = f"Jugada comunitaria: revelar la casilla {coordinate}."

    url = (
        f"https://github.com/{REPO}/issues/new"
        f"?title={quote(title, safe='')}"
        f"&body={quote(body, safe='')}"
    )

    return f"[🟦]({url})"


def render_markdown(state):
    if state["status"] == "playing":
        status_text = "🟢 **Partida en curso** — Haz clic en una casilla `🟦` para jugar"
    elif state["status"] == "won":
        status_text = "🏆 **¡Partida ganada!** — Inicia una nueva partida"
    else:
        status_text = "💥 **Partida terminada** — Se descubrió una mina"

    lines = [
        START_MARKER,
        '<div align="center">',
        "",
        status_text + "<br>",
        (
            f"<sub>Victorias: <b>{state['wins']}</b> · "
            f"Derrotas: <b>{state['losses']}</b> · "
            f"Último turno: <b>@{state['last_player']}</b></sub>"
        ),
        "",
        "| | A | B | C | D | E | F |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for row in range(ROWS):
        cells = [f"**{row + 1}**"]

        for col in range(COLS):
            value = state["board"][row][col]

            if state["revealed"][row][col]:
                if value == "M":
                    emoji = "💣"
                else:
                    emoji = NUM_EMOJIS[value]
            else:
                if state["status"] == "lost" and value == "M":
                    emoji = "💣"
                elif state["status"] == "won":
                    emoji = NUM_EMOJIS[value]
                else:
                    emoji = cell_link(row, col)

            cells.append(emoji)

        lines.append("| " + " | ".join(cells) + " |")

    reset_title = "minesweeper:reset"
    reset_body = "Solicitar una nueva partida comunitaria."

    reset_url = (
        f"https://github.com/{REPO}/issues/new"
        f"?title={quote(reset_title, safe='')}"
        f"&body={quote(reset_body, safe='')}"
    )

    lines.extend([
        "",
        (
            f"[![Reiniciar partida]"
            f"(https://img.shields.io/badge/🔄_Nueva_Partida-161B22"
            f"?style=flat-square&labelColor=D29922)]({reset_url})"
        ),
        "",
        "</div>",
        END_MARKER,
    ])

    return "\n".join(lines)


def update_readme(block):
    if not README_FILE.exists():
        raise FileNotFoundError("No se encontró README.md.")

    content = README_FILE.read_text(encoding="utf-8")

    if content.count(START_MARKER) != 1:
        raise ValueError("El marcador inicial debe aparecer exactamente una vez.")

    if content.count(END_MARKER) != 1:
        raise ValueError("El marcador final debe aparecer exactamente una vez.")

    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )

    updated_content, replacements = pattern.subn(
        lambda _: block,
        content,
        count=1,
    )

    if replacements != 1:
        raise ValueError("No se pudo actualizar el tablero del README.")

    README_FILE.write_text(updated_content, encoding="utf-8")


def main():
    issue_title = os.environ.get("ISSUE_TITLE", "").strip()
    issue_author = os.environ.get("ISSUE_AUTHOR", "").strip()

    state = load_state()

    # Ejecución manual: inicializa o actualiza el tablero sin jugar.
    if not issue_title:
        print("Ejecución manual: no se registrará ninguna jugada.")

    elif issue_title.lower() == "minesweeper:reset":
        state = new_game(
            wins=state["wins"],
            losses=state["losses"],
        )
        print("Se inició una nueva partida comunitaria.")

    else:
        match = re.fullmatch(
            r"minesweeper:([A-Fa-f][1-6])",
            issue_title,
        )

        if not match:
            raise ValueError("Título inválido. Usa minesweeper:A1 hasta F6.")

        coordinate = match.group(1).upper()

        col = ord(coordinate[0]) - ord("A")
        row = int(coordinate[1]) - 1

        reveal(state, row, col)

        if issue_author and re.fullmatch(r"[A-Za-z0-9-]{1,39}", issue_author):
            state["last_player"] = issue_author

        print(f"Jugada procesada: {coordinate}")

    save_state(state)
    update_readme(render_markdown(state))

    print("Estado guardado y README actualizado correctamente.")


if __name__ == "__main__":
    main()
