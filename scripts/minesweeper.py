"""Private-state Minesweeper engine and README renderer."""

from __future__ import annotations

import fcntl
import json
import os
import random
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROWS = 6
COLS = 6
MINES = 6
REPO = "WilfredoAM22/WilfredoAM22"

START_MARKER = "<!-- MINESWEEPER:START -->"
END_MARKER = "<!-- MINESWEEPER:END -->"

STATE_FILE = Path(os.getenv("STATE_FILE", "scripts/minesweeper_state.json"))
README_FILE = Path(os.getenv("README_FILE", "README.md"))

COORDINATE_PATTERN = re.compile(r"minesweeper:([A-Fa-f][1-6])\Z")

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
    """Create a valid 6 x 6 game with exactly six mines."""
    if type(wins) is not int or wins < 0:
        raise ValueError("wins must be a non-negative integer.")

    if type(losses) is not int or losses < 0:
        raise ValueError("losses must be a non-negative integer.")

    board = [[0 for _ in range(COLS)] for _ in range(ROWS)]
    revealed = [[False for _ in range(COLS)] for _ in range(ROWS)]

    positions = random.sample(range(ROWS * COLS), MINES)

    for position in positions:
        row, col = divmod(position, COLS)
        board[row][col] = "M"

    for row in range(ROWS):
        for col in range(COLS):
            if board[row][col] == "M":
                continue

            board[row][col] = sum(
                board[neighbor_row][neighbor_col] == "M"
                for neighbor_row, neighbor_col in neighbors(row, col)
            )

    return {
        "board": board,
        "revealed": revealed,
        "status": "playing",
        "last_player": "Nadie aún",
        "wins": wins,
        "losses": losses,
        "processed_issues": [],
    }


def neighbors(row, col):
    """Return valid neighboring coordinates, excluding the source cell."""
    if (
        type(row) is not int
        or type(col) is not int
        or not (0 <= row < ROWS and 0 <= col < COLS)
    ):
        raise ValueError("Coordinate outside the board.")

    for neighbor_row in range(max(0, row - 1), min(ROWS, row + 2)):
        for neighbor_col in range(max(0, col - 1), min(COLS, col + 2)):
            if (neighbor_row, neighbor_col) != (row, col):
                yield neighbor_row, neighbor_col


def validate_state(state):
    """Reject dimensions, counters or board values that would corrupt the game."""
    if not isinstance(state, dict):
        raise ValueError("State must be a JSON object.")

    board = state.get("board")
    revealed = state.get("revealed")

    if (
        not isinstance(board, list)
        or len(board) != ROWS
        or any(
            not isinstance(row, list) or len(row) != COLS
            for row in board
        )
    ):
        raise ValueError("Board must be exactly 6 x 6.")

    if (
        not isinstance(revealed, list)
        or len(revealed) != ROWS
        or any(
            not isinstance(row, list) or len(row) != COLS
            for row in revealed
        )
    ):
        raise ValueError("Reveal matrix must be exactly 6 x 6.")

    if any(
        type(value) is not bool
        for row in revealed
        for value in row
    ):
        raise ValueError("Reveal values must be booleans.")

    mine_count = sum(
        value == "M"
        for row in board
        for value in row
    )

    if mine_count != MINES:
        raise ValueError("Board must contain exactly six mines.")

    for row in range(ROWS):
        for col in range(COLS):
            value = board[row][col]

            if value == "M":
                continue

            if type(value) is not int or not 0 <= value <= 8:
                raise ValueError("Invalid board cell value.")

            expected = sum(
                board[neighbor_row][neighbor_col] == "M"
                for neighbor_row, neighbor_col in neighbors(row, col)
            )

            if value != expected:
                raise ValueError(
                    f"Incorrect adjacent-mine count at "
                    f"{chr(65 + col)}{row + 1}."
                )

    if state.get("status") not in ("playing", "won", "lost"):
        raise ValueError("Invalid game status.")

    for counter in ("wins", "losses"):
        if type(state.get(counter)) is not int or state[counter] < 0:
            raise ValueError(
                f"{counter} must be a non-negative integer."
            )

    if not isinstance(state.get("last_player"), str):
        raise ValueError("last_player must be a string.")

    processed_issues = state.get("processed_issues", [])

    if (
        not isinstance(processed_issues, list)
        or any(
            type(issue_number) is not int or issue_number <= 0
            for issue_number in processed_issues
        )
        or len(processed_issues) != len(set(processed_issues))
    ):
        raise ValueError("processed_issues is invalid.")

    mine_revealed = any(
        revealed[row][col] and board[row][col] == "M"
        for row in range(ROWS)
        for col in range(COLS)
    )

    safe_revealed = sum(
        revealed[row][col] and board[row][col] != "M"
        for row in range(ROWS)
        for col in range(COLS)
    )

    if state["status"] == "playing" and (
        mine_revealed
        or safe_revealed == ROWS * COLS - MINES
    ):
        raise ValueError("Playing state conflicts with revealed cells.")

    if state["status"] == "lost" and not mine_revealed:
        raise ValueError("Lost state must reveal at least one mine.")

    if state["status"] == "won" and (
        mine_revealed
        or safe_revealed != ROWS * COLS - MINES
    ):
        raise ValueError(
            "Won state must reveal all safe cells and no mines."
        )


@contextmanager
def state_lock(path=None):
    """Serialize local workflow operations on the runner."""
    target = Path(path or STATE_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)

    with target.with_suffix(target.suffix + ".lock").open(
        "a+",
        encoding="utf-8",
    ) as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def load_state(path=None):
    target = Path(path or STATE_FILE)

    if not target.exists():
        return new_game()

    try:
        state = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            "Private state is unreadable; refusing to overwrite it."
        ) from error

    validate_state(state)
    return state


def save_state(state, path=None):
    validate_state(state)

    target = Path(path or STATE_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)

    temporary_name = None

    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=target.parent,
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            json.dump(
                state,
                temporary_file,
                indent=2,
                ensure_ascii=False,
            )
            temporary_file.write("\n")
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_name, target)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)


def reveal(state, row, col):
    validate_state(state)

    if state["status"] != "playing":
        raise ValueError("The game has already ended.")

    if (
        type(row) is not int
        or type(col) is not int
        or not (0 <= row < ROWS and 0 <= col < COLS)
    ):
        raise ValueError("Coordinate outside the board.")

    if state["revealed"][row][col]:
        raise ValueError("That cell has already been revealed.")

    if state["board"][row][col] == "M":
        state["revealed"][row][col] = True
        state["status"] = "lost"
        state["losses"] += 1

        for revealed_row in range(ROWS):
            for revealed_col in range(COLS):
                if state["board"][revealed_row][revealed_col] == "M":
                    state["revealed"][revealed_row][revealed_col] = True

        return

    pending = [(row, col)]

    while pending:
        current_row, current_col = pending.pop()

        if (
            state["revealed"][current_row][current_col]
            or state["board"][current_row][current_col] == "M"
        ):
            continue

        state["revealed"][current_row][current_col] = True

        if state["board"][current_row][current_col] == 0:
            for neighbor_row, neighbor_col in neighbors(
                current_row,
                current_col,
            ):
                if (
                    not state["revealed"][neighbor_row][neighbor_col]
                    and state["board"][neighbor_row][neighbor_col] != "M"
                ):
                    pending.append((neighbor_row, neighbor_col))

    safe_revealed = sum(
        state["revealed"][revealed_row][revealed_col]
        and state["board"][revealed_row][revealed_col] != "M"
        for revealed_row in range(ROWS)
        for revealed_col in range(COLS)
    )

    if safe_revealed == ROWS * COLS - MINES:
        state["status"] = "won"
        state["wins"] += 1


def cell_link(row, col):
    if (
        type(row) is not int
        or type(col) is not int
        or not (0 <= row < ROWS and 0 <= col < COLS)
    ):
        raise ValueError("Coordinate outside the board.")

    coordinate = f"{chr(65 + col)}{row + 1}"
    title = quote(f"minesweeper:{coordinate}", safe="")
    body = quote(
        f"Community move: reveal {coordinate}.",
        safe="",
    )

    return (
        f"[🟦]"
        f"(https://github.com/{REPO}/issues/new"
        f"?title={title}&body={body})"
    )


def render_markdown(state):
    validate_state(state)

    status_text = {
        "playing": (
            "🟢 **Shared game in progress** "
            "· Select a cell to play."
        ),
        "won": (
            "🏆 **Community victory!** "
            "· Start a new game below."
        ),
        "lost": (
            "💥 **Game over** "
            "· A mine was revealed. Start a new game below."
        ),
    }[state["status"]]

    lines = [
        START_MARKER,
        '<div align="center">',
        "",
        status_text + "<br>",
        (
            f"<sub>Victories: <b>{state['wins']}</b>"
            f" · Defeats: <b>{state['losses']}</b>"
            f" · Last player: <b>{state['last_player']}</b></sub>"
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
                symbol = (
                    "💣"
                    if value == "M"
                    else NUM_EMOJIS[value]
                )
            elif state["status"] == "lost" and value == "M":
                symbol = "💣"
            elif state["status"] == "won":
                symbol = NUM_EMOJIS[value]
            else:
                symbol = cell_link(row, col)

            cells.append(symbol)

        lines.append("| " + " | ".join(cells) + " |")

    reset_title = quote("minesweeper:reset", safe="")

    lines.extend([
        "",
        (
            "[![New game]"
            "(https://img.shields.io/badge/↻_New_Game-161B22"
            "?style=flat-square&labelColor=D29922)"
            f"(https://github.com/{REPO}/issues/new"
            f"?title={reset_title})"
        ),
        "",
        "</div>",
        END_MARKER,
    ])

    return "\n".join(lines)


def update_readme(block, path=None):
    target = Path(path or README_FILE)

    if not target.is_file():
        raise FileNotFoundError("README.md was not found.")

    content = target.read_text(encoding="utf-8")

    if content.count(START_MARKER) != 1:
        raise ValueError(
            "START marker must appear exactly once."
        )

    if content.count(END_MARKER) != 1:
        raise ValueError(
            "END marker must appear exactly once."
        )

    start = content.index(START_MARKER)
    end = content.index(END_MARKER)

    if end < start:
        raise ValueError("Minesweeper markers are out of order.")

    if (
        not block.startswith(START_MARKER)
        or not block.endswith(END_MARKER)
    ):
        raise ValueError("Rendered block has invalid boundaries.")

    updated = (
        content[:start]
        + block
        + content[end + len(END_MARKER):]
    )

    temporary_name = None

    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=target.parent,
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            temporary_file.write(updated)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_name, target)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)


def api_get(url, token):
    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "community-minesweeper",
        },
    )

    try:
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError) as error:
        raise RuntimeError(
            "GitHub API queue read failed; Issues remain open."
        ) from error


def pending_issues(token):
    issues = []
    page = 1

    while True:
        batch = api_get(
            (
                "https://api.github.com/repos/"
                f"{REPO}/issues"
                "?state=open&per_page=100"
                f"&page={page}"
            ),
            token,
        )

        if not batch:
            break

        for issue in batch:
            if "pull_request" in issue:
                continue

            title = issue.get("title")

            if (
                isinstance(title, str)
                and title.lower().startswith("minesweeper:")
            ):
                issues.append(issue)

        if len(batch) < 100:
            break

        page += 1

    return sorted(issues, key=lambda issue: issue["number"])


def main():
    token = os.getenv("GITHUB_TOKEN")

    if not token:
        raise RuntimeError(
            "GITHUB_TOKEN is required to read the open Issue queue."
        )

    processed = []
    rejected = []

    with state_lock():
        state = load_state()

        for issue in pending_issues(token):
            issue_number = issue["number"]

            if issue_number in state["processed_issues"]:
                processed.append(issue_number)
                continue

            title = issue["title"].strip()

            if title.lower() == "minesweeper:reset":
                state = new_game(
                    wins=state["wins"],
                    losses=state["losses"],
                )
            else:
                match = COORDINATE_PATTERN.fullmatch(title)

                if not match:
                    rejected.append(issue_number)
                    continue

                coordinate = match.group(1).upper()
                row = int(coordinate[1]) - 1
                col = ord(coordinate[0]) - ord("A")

                try:
                    reveal(state, row, col)
                except ValueError:
                    rejected.append(issue_number)
                    continue

                author = issue.get("user", {}).get("login", "")

                if re.fullmatch(
                    r"[A-Za-z0-9-]{1,39}",
                    author,
                ):
                    state["last_player"] = author

            state["processed_issues"].append(issue_number)
            processed.append(issue_number)
            save_state(state)

        if not STATE_FILE.exists():
            save_state(state)

        update_readme(render_markdown(state))

    output = os.getenv("GITHUB_OUTPUT")

    if output:
        with open(output, "a", encoding="utf-8") as output_file:
            output_file.write(
                "processed="
                + json.dumps(processed)
                + "\n"
            )
            output_file.write(
                "rejected="
                + json.dumps(rejected)
                + "\n"
            )

    print(
        "Minesweeper queue processed "
        f"{len(processed)} accepted and "
        f"{len(rejected)} rejected moves "
        "without logging private board data."
    )


if __name__ == "__main__":
    main()
