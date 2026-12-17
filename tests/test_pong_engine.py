import copy
import math
import random
import unittest

from scripts.pong_engine import (
    BALL_SIZE,
    BOARD_HEIGHT,
    CPU_PADDLE_X,
    DEFAULT_CONFIG,
    LCG_INCREMENT,
    LCG_MULTIPLIER,
    MAX_SAFE_BALL_SPEED,
    MAX_SEED,
    MAX_SERVE_ANGLE,
    MIN_SERVE_VX,
    PADDLE_HEIGHT,
    PLAYER_PADDLE_X,
    SERVE_JUMP_SECONDS,
    new_game,
    normalize_config,
    simulate_turn,
    validate_state,
)


def make_state(**updates):
    state = new_game(seed=1234)
    state.update(updates)
    return state


class PongEngineTests(unittest.TestCase):
    def test_new_game_is_deterministic_for_same_seed(self):
        self.assertEqual(new_game(seed=42), new_game(seed=42))
        self.assertNotEqual(new_game(seed=42), new_game(seed=43))

    def test_same_input_returns_identical_result_without_mutating_state(self):
        state = new_game(seed=42)
        original = copy.deepcopy(state)
        config = {"ticks_per_turn": 5, "cpu_dead_zone": 8}
        first = simulate_turn(state, "down", "visitor", config)
        second = simulate_turn(state, "down", "visitor", config)
        self.assertEqual(first, second)
        self.assertEqual(state, original)
        self.assertEqual(
            set(first.__dataclass_fields__),
            {
                "state",
                "events",
                "outcome",
                "trajectory",
                "cpu_trajectory",
                "player_from",
                "player_to",
                "ticks_played",
                "serve_jump",
            },
        )

    def test_lcg_seed_advances_once_for_each_serve(self):
        initial_seed = 1234
        state = new_game(seed=initial_seed)
        first_serve_seed = (
            LCG_MULTIPLIER * initial_seed + LCG_INCREMENT
        ) & MAX_SEED
        self.assertEqual(state["seed"], first_serve_seed)

        state.update(ball_x=1, ball_y=50, ball_vx=-5, ball_vy=0)
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 8})
        next_seed = (
            LCG_MULTIPLIER * first_serve_seed + LCG_INCREMENT
        ) & MAX_SEED
        self.assertEqual(result.state["seed"], next_seed)

    def test_serve_angle_and_minimum_horizontal_speed_for_500_seeds(self):
        max_slope = math.tan(MAX_SERVE_ANGLE)
        for seed in range(500):
            with self.subTest(seed=seed):
                state = new_game(seed=seed)
                self.assertLessEqual(
                    abs(state["ball_vy"]) / abs(state["ball_vx"]),
                    max_slope + 1e-12,
                )
                self.assertGreaterEqual(abs(state["ball_vx"]), MIN_SERVE_VX)

    def test_default_config_contains_all_seven_tuning_values(self):
        self.assertEqual(
            DEFAULT_CONFIG,
            {
                "ticks_per_turn": 8,
                "paddle_step": 24,
                "points_to_win": 7,
                "cpu_max_speed": 5,
                "cpu_dead_zone": 12,
                "ball_acceleration": 1.04,
                "ball_max_speed": 12,
            },
        )

    def test_player_moves_one_step_and_stays_within_board(self):
        state = make_state(player_y=5)
        result = simulate_turn(state, "up", "visitor", {"ticks_per_turn": 1})
        self.assertEqual(result.state["player_y"], 0)
        self.assertEqual(state["player_y"], 5)
        result = simulate_turn(
            make_state(player_y=100),
            "down",
            "visitor",
            {"ticks_per_turn": 1},
        )
        self.assertEqual(result.state["player_y"], 124)

    def test_trajectory_has_timestamps_and_cpu_trajectory_tracks_ticks(self):
        result = simulate_turn(
            new_game(seed=9),
            "stay",
            "visitor",
            {"ticks_per_turn": 4},
        )
        self.assertEqual(result.trajectory[0], {"x": 394.0, "y": 194.0, "t": 0.0})
        self.assertEqual(result.ticks_played, 4)
        self.assertEqual(len(result.cpu_trajectory), 5)
        self.assertEqual(result.cpu_trajectory[-1]["t"], 0.6)
        self.assertIsNone(result.serve_jump)

    def test_cpu_moves_at_maximum_speed_and_holds_inside_dead_zone(self):
        state = make_state(
            ball_x=400,
            ball_y=300,
            ball_vx=5,
            ball_vy=0,
            cpu_y=100,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertEqual(result.state["cpu_y"], 105)

        state = make_state(
            ball_x=400,
            ball_y=126,
            ball_vx=5,
            ball_vy=0,
            cpu_y=100,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertEqual(result.state["cpu_y"], 100)

    def test_cpu_dead_zone_boundary_of_12_and_13_pixels(self):
        for ball_y, expected_y in ((138, 100), (139, 105)):
            with self.subTest(ball_y=ball_y):
                state = make_state(
                    ball_x=400,
                    ball_y=ball_y,
                    ball_vx=5,
                    ball_vy=0,
                    cpu_y=100,
                )
                result = simulate_turn(
                    state,
                    "stay",
                    "visitor",
                    {"ticks_per_turn": 1, "cpu_dead_zone": 12},
                )
                self.assertEqual(result.state["cpu_y"], expected_y)

    def test_ball_bounces_off_top_wall(self):
        state = make_state(ball_x=400, ball_y=1, ball_vx=5, ball_vy=-3)
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertIn("wall_bounce", result.events)
        self.assertGreater(result.state["ball_vy"], 0)
        self.assertGreater(result.state["ball_y"], 0)

    def test_ball_bounces_off_bottom_wall(self):
        state = make_state(ball_x=400, ball_y=387, ball_vx=5, ball_vy=5)
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertIn("wall_bounce", result.events)
        self.assertLess(result.state["ball_vy"], 0)
        self.assertLess(result.state["ball_y"], BOARD_HEIGHT - BALL_SIZE)

    def test_swept_collision_catches_ball_at_maximum_permitted_speed(self):
        state = make_state(
            player_y=168,
            ball_x=65,
            ball_y=194,
            ball_vx=-24,
            ball_vy=0,
        )
        result = simulate_turn(
            state,
            "stay",
            "visitor",
            {
                "ticks_per_turn": 1,
                "ball_acceleration": 1,
                "ball_max_speed": MAX_SAFE_BALL_SPEED,
            },
        )
        self.assertIn("hit_player", result.events)
        self.assertGreater(result.state["ball_vx"], 0)
        self.assertGreaterEqual(result.state["ball_x"], PLAYER_PADDLE_X + 12)

    def test_paddle_impact_position_controls_vertical_direction(self):
        impact_cases = (
            ("upper", 168, -1),
            ("center", 194, 0),
            ("lower", 220, 1),
        )
        for name, ball_y, expected_sign in impact_cases:
            with self.subTest(impact=name):
                state = make_state(
                    player_y=168,
                    ball_x=49,
                    ball_y=ball_y,
                    ball_vx=-5,
                    ball_vy=0,
                )
                result = simulate_turn(
                    state,
                    "stay",
                    "visitor",
                    {"ticks_per_turn": 1},
                )
                self.assertIn("hit_player", result.events)
                if expected_sign < 0:
                    self.assertLess(result.state["ball_vy"], 0)
                elif expected_sign > 0:
                    self.assertGreater(result.state["ball_vy"], 0)
                else:
                    self.assertAlmostEqual(result.state["ball_vy"], 0)

    def test_wall_and_player_paddle_corner_collision(self):
        state = make_state(
            player_y=0,
            ball_x=53,
            ball_y=1,
            ball_vx=-10,
            ball_vy=-3,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertIn("wall_bounce", result.events)
        self.assertIn("hit_player", result.events)
        self.assertGreater(result.state["ball_vx"], 0)
        self.assertLess(result.state["ball_vy"], 0)

    def test_ball_speed_accelerates_on_hit_without_exceeding_limit(self):
        state = make_state(
            player_y=168,
            ball_x=53,
            ball_y=194,
            ball_vx=-10,
            ball_vy=0,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 1})
        self.assertIn("hit_player", result.events)
        self.assertAlmostEqual(
            math.hypot(result.state["ball_vx"], result.state["ball_vy"]),
            10.4,
        )

        fast_state = make_state(
            player_y=168,
            ball_x=53,
            ball_y=194,
            ball_vx=-11.9,
            ball_vy=0,
        )
        capped = simulate_turn(
            fast_state,
            "stay",
            "visitor",
            {"ticks_per_turn": 1},
        )
        self.assertLessEqual(
            math.hypot(capped.state["ball_vx"], capped.state["ball_vy"]),
            12,
        )

    def test_player_point_stops_turn_and_serves_towards_cpu(self):
        state = make_state(ball_x=788, ball_y=50, ball_vx=5, ball_vy=0)
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 8})
        self.assertEqual(result.outcome, "point_player")
        self.assertEqual(result.events.count("point_player"), 1)
        self.assertEqual(result.ticks_played, 1)
        self.assertEqual(result.state["score_player"], 1)
        self.assertGreater(result.state["ball_vx"], 0)
        self.assertEqual(result.serve_jump["duration"], SERVE_JUMP_SECONDS)
        self.assertEqual(result.cpu_trajectory[-1]["t"], 0.15)
        self.assertEqual(result.trajectory[-1]["x"], (800 - BALL_SIZE) / 2)
        self.assertEqual(result.trajectory[-1]["y"], (BOARD_HEIGHT - BALL_SIZE) / 2)

    def test_cpu_point_stops_turn_and_serves_towards_player(self):
        state = make_state(ball_x=1, ball_y=50, ball_vx=-5, ball_vy=0)
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 8})
        self.assertEqual(result.outcome, "point_cpu")
        self.assertEqual(result.events.count("point_cpu"), 1)
        self.assertEqual(result.ticks_played, 1)
        self.assertEqual(result.state["score_cpu"], 1)
        self.assertLess(result.state["ball_vx"], 0)
        self.assertEqual(len(result.trajectory), 3)
        self.assertAlmostEqual(
            result.trajectory[-1]["t"] - result.trajectory[-2]["t"],
            SERVE_JUMP_SECONDS,
        )

    def test_player_victory_updates_record_once_resets_paddles_and_scores(self):
        state = make_state(
            score_player=6,
            wins_player=2,
            wins_cpu=5,
            player_y=0,
            cpu_y=0,
            ball_x=788,
            ball_y=50,
            ball_vx=5,
            ball_vy=0,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 8})
        center = (BOARD_HEIGHT - PADDLE_HEIGHT) / 2
        self.assertEqual(result.outcome, "win_player")
        self.assertEqual(result.events.count("win_player"), 1)
        self.assertEqual(result.state["wins_player"], 3)
        self.assertEqual(result.state["wins_cpu"], 5)
        self.assertEqual(result.state["score_player"], 0)
        self.assertEqual(result.state["score_cpu"], 0)
        self.assertEqual(result.state["player_y"], center)
        self.assertEqual(result.state["cpu_y"], center)
        self.assertEqual(result.player_to, center)
        self.assertEqual(result.ticks_played, 1)

    def test_cpu_victory_updates_its_record_without_changing_players(self):
        state = make_state(
            score_cpu=6,
            wins_player=4,
            wins_cpu=2,
            ball_x=1,
            ball_y=50,
            ball_vx=-5,
            ball_vy=0,
        )
        result = simulate_turn(state, "stay", "visitor", {"ticks_per_turn": 8})
        self.assertEqual(result.outcome, "win_cpu")
        self.assertEqual(result.state["wins_cpu"], 3)
        self.assertEqual(result.state["wins_player"], 4)
        self.assertEqual(result.state["score_player"], 0)
        self.assertEqual(result.state["score_cpu"], 0)
        self.assertEqual(result.ticks_played, 1)

    def test_config_rejects_unknown_keys_types_and_out_of_range_values(self):
        self.assertEqual(
            normalize_config({"ball_max_speed": MAX_SAFE_BALL_SPEED})[
                "ball_max_speed"
            ],
            MAX_SAFE_BALL_SPEED,
        )
        invalid_configs = (
            {"mystery": 1},
            {"ticks_per_turn": True},
            {"paddle_step": 0},
            {"points_to_win": -1},
            {"cpu_max_speed": "5"},
            {"cpu_dead_zone": -1},
            {"ball_acceleration": 0.9},
            {"ball_max_speed": MAX_SAFE_BALL_SPEED + 1},
            {"ball_max_speed": float("inf")},
        )
        for config in invalid_configs:
            with self.subTest(config=config), self.assertRaises(ValueError):
                normalize_config(config)

    def test_state_validation_rejects_missing_and_extra_fields(self):
        state = new_game(seed=3)
        for key in state:
            with self.subTest(missing=key):
                malformed = state.copy()
                del malformed[key]
                with self.assertRaises(ValueError):
                    validate_state(malformed)
        with self.assertRaises(ValueError):
            validate_state({**state, "unexpected": 1})

    def test_state_validation_rejects_bad_types_and_non_finite_numbers(self):
        state = new_game(seed=3)
        for field in ("player_y", "ball_x", "ball_vx"):
            for value in ("invalid", None, True, float("nan"), float("inf")):
                with self.subTest(field=field, value=value):
                    malformed = state.copy()
                    malformed[field] = value
                    with self.assertRaises(ValueError):
                        validate_state(malformed)
        for field, value in (
            ("score_player", "1"),
            ("score_cpu", None),
            ("wins_player", True),
            ("turn", False),
            ("seed", -1),
            ("last_author", "name with spaces"),
            ("last_outcome", []),
        ):
            with self.subTest(field=field, value=value):
                malformed = state.copy()
                malformed[field] = value
                with self.assertRaises(ValueError):
                    validate_state(malformed)

    def test_state_validation_rejects_bounds_scores_and_excess_speed(self):
        for updates in (
            {"player_y": -1},
            {"cpu_y": BOARD_HEIGHT},
            {"ball_x": -1},
            {"ball_y": BOARD_HEIGHT},
            {"score_player": 7},
            {"score_cpu": 7},
            {"ball_vx": 13},
        ):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                validate_state(make_state(**updates))

    def test_only_exact_actions_and_valid_actor_names_are_accepted(self):
        for action in ("UP", "up ", "left", None):
            with self.subTest(action=action), self.assertRaises(ValueError):
                simulate_turn(new_game(), action, "visitor")
        for author in ("bad name", "x" * 40, "", "visitor!"):
            with self.subTest(author=author), self.assertRaises(ValueError):
                simulate_turn(new_game(), "stay", author)
        self.assertEqual(
            simulate_turn(new_game(), "stay", "A-1").state["last_author"],
            "A-1",
        )

    def test_long_deterministic_run_keeps_valid_state_and_scores_points_and_wins(self):
        rng = random.Random(90125)
        state = new_game(seed=987654321)
        result_counts = {"point_player": 0, "point_cpu": 0, "win_player": 0, "win_cpu": 0}
        config = DEFAULT_CONFIG.copy()

        for turn in range(1500):
            action = rng.choice(("up", "stay", "down"))
            result = simulate_turn(state, action, "long-run-test", config)
            state = result.state
            validate_state(state, config)
            if result.outcome in result_counts:
                result_counts[result.outcome] += 1

        self.assertGreater(result_counts["point_player"] + result_counts["point_cpu"], 0)
        self.assertGreater(result_counts["win_player"] + result_counts["win_cpu"], 0)


if __name__ == "__main__":
    unittest.main()
