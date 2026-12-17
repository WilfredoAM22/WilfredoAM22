import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.dom import minidom

from scripts import update_pong
from scripts.pong_engine import DEFAULT_CONFIG, new_game, simulate_turn


README_TEMPLATE = """<div align="center">

<!-- PONG:START -->
<!-- PONG:END -->

</div>
"""


class UpdatePongTests(unittest.TestCase):
    def make_root(self, root):
        (root / "data").mkdir(parents=True, exist_ok=True)
        (root / "assets").mkdir(parents=True, exist_ok=True)
        (root / "data" / "pong-config.json").write_text(
            json.dumps(DEFAULT_CONFIG),
            encoding="utf-8",
        )
        (root / "README.md").write_text(README_TEMPLATE, encoding="utf-8")
        return root

    def test_issue_title_allowlist_requires_exact_case_and_value(self):
        accepted = {
            "pong|up": "up",
            "pong|stay": "stay",
            "pong|down": "down",
        }
        rejected = (
            "pong|UP",
            "pong|up ",
            "pong|up;x",
            "pong|",
            "Pong|up",
            "pong|left",
            "",
        )
        for title, action in accepted.items():
            with self.subTest(title=title):
                self.assertEqual(update_pong.parse_issue_title(title), action)
        for title in rejected:
            with self.subTest(title=title):
                self.assertIsNone(update_pong.parse_issue_title(title))

    def test_svg_is_well_formed_with_and_without_animation(self):
        state = new_game(seed=12)
        static_svg = update_pong.render_svg(state)
        static_doc = minidom.parseString(static_svg)
        self.assertEqual(static_doc.documentElement.localName, "svg")
        self.assertEqual(static_doc.documentElement.getAttribute("viewBox"), "0 0 800 400")
        self.assertEqual(
            static_doc.documentElement.getAttribute("shape-rendering"),
            "crispEdges",
        )
        self.assertEqual(static_doc.getElementsByTagName("animate").length, 0)
        self.assertEqual(static_doc.getElementsByTagName("clipPath").length, 1)
        self.assertEqual(static_doc.getElementsByTagName("text").length, 0)

        result = simulate_turn(state, "up", "visitor", {"ticks_per_turn": 2})
        animated_doc = minidom.parseString(update_pong.render_svg(result.state, result))
        self.assertGreater(animated_doc.getElementsByTagName("animate").length, 0)
        animations = animated_doc.getElementsByTagName("animate")
        self.assertTrue(
            all(
                animation.getAttribute("repeatCount") == "indefinite"
                for animation in animations
            )
        )
        self.assertTrue(
            all(animation.getAttribute("dur") == "2.8s" for animation in animations)
        )

    def test_readme_block_replacement_and_missing_marker_error(self):
        content = README_TEMPLATE
        replacement = update_pong.render_readme_block(
            new_game(seed=2),
            "WilfredoAM22/WilfredoAM22",
            "main",
        )
        updated = update_pong.replace_readme_block(content, replacement)
        self.assertIn("<!-- PONG:START -->", updated)
        self.assertIn("raw.githubusercontent.com/WilfredoAM22/WilfredoAM22/main/assets/pong.svg?v=0", updated)
        self.assertIn("title=pong%7Cup", updated)
        self.assertIn("Pulsa%20Submit%20new%20issue", updated)
        self.assertIn("04 / ARCADE MODE", replacement)
        self.assertIn("PLAYER 01 · SYSTEM ONLINE", replacement)
        self.assertIn("assets/pong-title.svg", replacement)
        self.assertIn("&gt; PONG --INTERACTIVE · DISPLAY 01", replacement)
        self.assertIn("INPUT / MOVIMIENTO DE PALETA IZQUIERDA", replacement)
        self.assertIn("<kbd>▲</kbd>", replacement)
        self.assertIn("OUTPUT / SCOREBOARD", replacement)
        self.assertIn("&gt; SCORE VISITANTES 0 : CPU 0 | LAST ", replacement)
        self.assertIn("&gt; RECORD VISITANTES 0 : CPU 0", replacement)
        self.assertNotIn("<!-- PONG:END -->\n<!-- PONG:END -->", updated)

        with self.assertRaisesRegex(ValueError, "marcadores"):
            update_pong.replace_readme_block("<div>sin marcadores</div>", replacement)

    def test_invalid_title_writes_notice_without_touching_game_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self.make_root(Path(temporary))
            comments = root / "comment.txt"
            outputs = root / "github-output.txt"
            with patch.dict(
                os.environ,
                {"GITHUB_OUTPUT": str(outputs)},
                clear=True,
            ):
                processed = update_pong.process_issue(
                    "pong|UP",
                    "visitor",
                    root=root,
                    comment_file=comments,
                )
            self.assertFalse(processed)
            self.assertFalse((root / "data" / "pong-state.json").exists())
            self.assertFalse((root / "assets" / "pong.svg").exists())
            self.assertEqual((root / "README.md").read_text(encoding="utf-8"), README_TEMPLATE)
            self.assertIn("valid=false", outputs.read_text(encoding="utf-8"))
            self.assertIn("Issue ignorado", comments.read_text(encoding="utf-8"))

    def test_damaged_state_is_reinitialized_and_reported(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self.make_root(Path(temporary))
            state_path = root / "data" / "pong-state.json"
            state_path.write_text("{broken", encoding="utf-8")
            comments = root / "comment.txt"
            self.assertTrue(
                update_pong.process_issue(
                    "pong|stay",
                    "visitor",
                    root=root,
                    comment_file=comments,
                )
            )
            new_state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(new_state["turn"], 1)
            self.assertIn("estado estaba dañado", comments.read_text(encoding="utf-8"))
            self.assertTrue((root / "assets" / "pong.svg").exists())

    def test_init_then_local_turn_writes_state_svg_readme_and_comment(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self.make_root(Path(temporary))
            comments = root / "comment.txt"
            outputs = root / "github-output.txt"
            environment = {
                "ISSUE_TITLE": "pong|down",
                "ISSUE_AUTHOR": "local-tester",
                "PONG_REPO": "WilfredoAM22/WilfredoAM22",
                "PONG_BRANCH": "main",
                "PONG_COMMENT_FILE": str(comments),
                "GITHUB_OUTPUT": str(outputs),
            }
            with patch.object(update_pong, "ROOT", root), patch.dict(
                os.environ,
                environment,
                clear=True,
            ), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(update_pong.main(["--init"]), 0)
                self.assertEqual(update_pong.main([]), 0)

            state = json.loads((root / "data" / "pong-state.json").read_text(encoding="utf-8"))
            self.assertEqual(state["turn"], 1)
            self.assertEqual(state["last_move"], "down")
            self.assertTrue((root / "assets" / "pong.svg").exists())
            self.assertIn("v=1", (root / "README.md").read_text(encoding="utf-8"))
            self.assertIn("@local-tester", comments.read_text(encoding="utf-8"))
            self.assertIn("Marcador visitantes–CPU", comments.read_text(encoding="utf-8"))
            self.assertIn("valid=true", outputs.read_text(encoding="utf-8"))

    def test_invalid_config_fails_before_writing_game_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = self.make_root(Path(temporary))
            config_path = root / "data" / "pong-config.json"
            config = DEFAULT_CONFIG.copy()
            config["ball_max_speed"] = 25
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ball_max_speed"):
                update_pong.process_issue(
                    "pong|up",
                    "visitor",
                    root=root,
                    comment_file=root / "comment.txt",
                )
            self.assertFalse((root / "data" / "pong-state.json").exists())
            self.assertFalse((root / "assets" / "pong.svg").exists())


if __name__ == "__main__":
    unittest.main()
