import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import minesweeper as game


class MinesweeperTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.directory = Path(self.temporary_directory.name)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def make_board(self, mines):
        board = [[0 for _ in range(6)] for _ in range(6)]

        for row, col in mines:
            board[row][col] = "M"

        for row in range(6):
            for col in range(6):
                if board[row][col] != "M":
                    board[row][col] = sum(
                        board[neighbor_row][neighbor_col] == "M"
                        for neighbor_row, neighbor_col
                        in game.neighbors(row, col)
                    )

        return {
            "board": board,
            "revealed": [[False for _ in range(6)] for _ in range(6)],
            "status": "playing",
            "last_player": "Nadie aún",
            "wins": 0,
            "losses": 0,
            "processed_issues": [],
        }

    def test_board_generation(self):
        state = game.new_game()

        game.validate_state(state)

        self.assertEqual(len(state["board"]), 6)
        self.assertTrue(
            all(len(row) == 6 for row in state["board"])
        )
        self.assertEqual(
            sum(
                value == "M"
                for row in state["board"]
                for value in row
            ),
            6,
        )

    def test_adjacent_numbers_and_neighbors(self):
        state = game.new_game()

        self.assertEqual(
            len(list(game.neighbors(0, 0))),
            3,
        )
        self.assertEqual(
            len(list(game.neighbors(3, 3))),
            8,
        )

        with self.assertRaises(ValueError):
            list(game.neighbors(-1, 0))

        for row in range(6):
            for col in range(6):
                if state["board"][row][col] == "M":
                    continue

                expected = sum(
                    state["board"][neighbor_row][neighbor_col] == "M"
                    for neighbor_row, neighbor_col
                    in game.neighbors(row, col)
                )

                self.assertEqual(
                    state["board"][row][col],
                    expected,
                )

    def test_empty_space_flood_fill(self):
        state = self.make_board([
            (0, 0),
            (0, 5),
            (5, 0),
            (5, 5),
            (0, 3),
            (5, 3),
        ])

        game.reveal(state, 2, 2)

        self.assertTrue(
            all(
                state["revealed"][row][col]
                for row in range(1, 5)
                for col in range(1, 5)
            )
        )

        self.assertEqual(state["status"], "playing")

    def test_defeat_after_revealing_mine(self):
        state = self.make_board([
            (0, 0),
            (0, 1),
            (0, 2),
            (0, 3),
            (0, 4),
            (0, 5),
        ])

        game.reveal(state, 0, 0)

        self.assertEqual(state["status"], "lost")
        self.assertEqual(state["losses"], 1)
        self.assertTrue(
            all(state["revealed"][0][col] for col in range(6))
        )

    def test_victory_after_revealing_all_safe_cells(self):
        state = self.make_board([
            (0, 0),
            (0, 1),
            (0, 2),
            (0, 3),
            (0, 4),
            (0, 5),
        ])

        for row in range(1, 6):
            for col in range(6):
                if not state["revealed"][row][col]:
                    game.reveal(state, row, col)

        self.assertEqual(state["status"], "won")
        self.assertEqual(state["wins"], 1)

    def test_invalid_coordinate_duplicate_move_and_finished_game(self):
        state = self.make_board([
            (0, 0),
            (0, 1),
            (0, 2),
            (0, 3),
            (0, 4),
            (0, 5),
        ])

        with self.assertRaises(ValueError):
            game.reveal(state, -1, 0)

        with self.assertRaises(ValueError):
            game.reveal(state, 6, 0)

        game.reveal(state, 2, 2)

        with self.assertRaises(ValueError):
            game.reveal(state, 2, 2)

        lost_state = self.make_board([
            (0, 0),
            (0, 1),
            (0, 2),
            (0, 3),
            (0, 4),
            (0, 5),
        ])

        game.reveal(lost_state, 0, 0)

        with self.assertRaises(ValueError):
            game.reveal(lost_state, 1, 1)

    def test_reset_preserves_counters(self):
        with patch.object(
            game.random,
            "sample",
            return_value=[0, 1, 2, 3, 4, 5],
        ):
            state = game.new_game(wins=3, losses=2)

        self.assertEqual(state["wins"], 3)
        self.assertEqual(state["losses"], 2)
        self.assertEqual(state["status"], "playing")
        self.assertFalse(
            any(
                revealed
                for row in state["revealed"]
                for revealed in row
            )
        )

    def test_corrupted_json_is_not_overwritten(self):
        state_file = self.directory / "state.json"
        state_file.write_text("{broken", encoding="utf-8")

        with self.assertRaises(ValueError):
            game.load_state(state_file)

        self.assertEqual(
            state_file.read_text(encoding="utf-8"),
            "{broken",
        )

    def test_incorrect_adjacent_count_is_rejected(self):
        state = self.make_board([
            (0, 0),
            (0, 1),
            (0, 2),
            (0, 3),
            (0, 4),
            (0, 5),
        ])

        state["board"][1][0] += 1

        with self.assertRaises(ValueError):
            game.validate_state(state)

    def test_readme_update_preserves_everything_outside_markers(self):
        readme_file = self.directory / "README.md"

        readme_file.write_text(
            (
                "prefix\n"
                f"{game.START_MARKER}\n"
                "old board\n"
                f"{game.END_MARKER}\n"
                "suffix\n"
            ),
            encoding="utf-8",
        )

        block = game.render_markdown(game.new_game())

        game.update_readme(block, readme_file)

        updated = readme_file.read_text(encoding="utf-8")

        self.assertTrue(updated.startswith("prefix\n"))
        self.assertTrue(updated.endswith("\nsuffix\n"))
        self.assertEqual(updated.count(game.START_MARKER), 1)
        self.assertEqual(updated.count(game.END_MARKER), 1)
        self.assertIn("minesweeper:A1", updated)

    def test_private_state_round_trip_does_not_expose_mines(self):
        state_file = self.directory / "private.json"
        state = game.new_game()

        game.save_state(state, state_file)

        loaded = game.load_state(state_file)

        self.assertEqual(loaded, state)

        rendered = game.render_markdown(state)

        self.assertNotIn('"M"', rendered)
        self.assertNotIn("minesweeper_state.json", rendered)

    def test_save_rejects_invalid_mine_count(self):
        state = game.new_game()
        state["board"][0][0] = 0

        state_file = self.directory / "invalid.json"

        with self.assertRaises(ValueError):
            game.save_state(state, state_file)

        self.assertFalse(state_file.exists())


if __name__ == "__main__":
    unittest.main()
