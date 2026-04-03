import copy
import math
import random
import threading
import time
import turtle
from dataclasses import dataclass, field
from queue import Empty, Queue


@dataclass(frozen=True)
class GameConfig:
    map_limit: int = 1000
    tick_rate: float = 0.05
    max_foods: int = 40
    initial_length: int = 10
    segment_spacing: float = 15.0
    spawn_padding: int = 150
    safe_spawn_distance: float = 150.0
    food_radius: float = 20.0
    collision_radius: float = 16.0
    danger_radius: float = 85.0
    base_speed: float = 9.0
    min_speed: float = 5.5
    speed_decay_rate: float = 0.035
    acceleration_factor: float = 1.55
    boost_drop_chance: float = 0.12
    base_turn_rate: float = 6.5
    turn_decay_rate: float = 0.03
    invulnerability_duration: float = 2.5
    minimum_boost_length: int = 5
    bot_retarget_interval: float = 0.22


@dataclass
class SnakeState:
    snake_id: str
    color: str
    is_bot: bool = False
    body: list[tuple[float, float]] = field(default_factory=list)
    angle: float = 0.0
    target_angle: float = 0.0
    speed_mode: bool = False
    score: int = 0
    spawn_time: float = 0.0
    last_bot_update: float = 0.0

    @property
    def current_length(self) -> int:
        return len(self.body)

    def snapshot(self) -> dict:
        return {
            "body": [tuple(segment) for segment in self.body],
            "angle": self.angle,
            "target_angle": self.target_angle,
            "speed_mode": self.speed_mode,
            "color": self.color,
            "is_bot": self.is_bot,
            "score": self.score,
            "spawn_time": self.spawn_time,
            "last_bot_update": self.last_bot_update,
        }


class IOServer:
    def __init__(self, config: GameConfig | None = None):
        self.config = config or GameConfig()
        self.snakes: dict[str, SnakeState] = {}
        self.foods: list[list[float | int | str]] = []
        self.inbox: Queue = Queue()
        self.outbox: Queue = Queue()
        self.running = False
        self.thread: threading.Thread | None = None
        self.initial_snake_definitions: dict[str, tuple[str, bool]] = {}

    def spawn_snake(self, snake_id: str, color: str, is_bot: bool = False) -> None:
        x, y = self._get_safe_spawn_position()
        angle = random.uniform(0, 360)
        body = [
            self._get_head_position(x, y, angle, index * self.config.segment_spacing)
            for index in range(self.config.initial_length)
        ]
        self.snakes[snake_id] = SnakeState(
            snake_id=snake_id,
            color=color,
            is_bot=is_bot,
            body=body,
            angle=angle,
            target_angle=angle,
            spawn_time=time.time(),
            last_bot_update=0.0,
        )
        self.initial_snake_definitions[snake_id] = (color, is_bot)

    def _get_head_position(
        self, x: float, y: float, angle: float, offset: float
    ) -> tuple[float, float]:
        radians = math.radians(angle + 180)
        return (
            x + math.cos(radians) * offset,
            y + math.sin(radians) * offset,
        )

    def _get_safe_spawn_position(self) -> tuple[int, int]:
        for _ in range(100):
            x = random.randint(
                -self.config.map_limit + self.config.spawn_padding,
                self.config.map_limit - self.config.spawn_padding,
            )
            y = random.randint(
                -self.config.map_limit + self.config.spawn_padding,
                self.config.map_limit - self.config.spawn_padding,
            )
            if self._is_safe_spawn(x, y):
                return x, y

        return (
            random.randint(
                -self.config.map_limit + self.config.spawn_padding,
                self.config.map_limit - self.config.spawn_padding,
            ),
            random.randint(
                -self.config.map_limit + self.config.spawn_padding,
                self.config.map_limit - self.config.spawn_padding,
            ),
        )

    def _is_safe_spawn(self, x: float, y: float) -> bool:
        for snake in self.snakes.values():
            for segment_x, segment_y in snake.body:
                if math.hypot(x - segment_x, y - segment_y) < self.config.safe_spawn_distance:
                    return False
        return True

    def _generate_food(self) -> list[float | int | str]:
        x = random.randint(-self.config.map_limit + 50, self.config.map_limit - 50)
        y = random.randint(-self.config.map_limit + 50, self.config.map_limit - 50)
        color = random.choice(["red", "green", "blue", "yellow", "purple"])
        return [x, y, 1, color]

    def _ensure_food_supply(self) -> None:
        while len(self.foods) < self.config.max_foods:
            self.foods.append(self._generate_food())

    def reset_game(self) -> None:
        self.snakes.clear()
        self.foods.clear()
        self._drain_queue(self.inbox)
        definitions = list(self.initial_snake_definitions.items())
        for snake_id, (color, is_bot) in definitions:
            self.spawn_snake(snake_id, color, is_bot)
        self._ensure_food_supply()

    def _drain_queue(self, queue: Queue) -> None:
        while True:
            try:
                queue.get_nowait()
            except Empty:
                return

    def _drain_commands(self) -> None:
        while True:
            try:
                message = self.inbox.get_nowait()
            except Empty:
                return

            if isinstance(message, tuple) and len(message) == 2 and message[0] == "restart_game":
                self.reset_game()
                continue

            if not (isinstance(message, tuple) and len(message) == 3):
                continue

            snake_id, command, value = message
            snake = self.snakes.get(snake_id)
            if not snake:
                continue

            if command == "dir":
                snake.target_angle = float(value) % 360
            elif command == "speed":
                snake.speed_mode = bool(value)

    def _angle_to(self, start: tuple[float, float], target: tuple[float, float]) -> float:
        return math.degrees(math.atan2(target[1] - start[1], target[0] - start[0])) % 360

    def _normalize_angle(self, angle: float) -> float:
        return angle % 360

    def _find_nearest_food(self, position: tuple[float, float]) -> list[float | int | str] | None:
        if not self.foods:
            return None
        return min(self.foods, key=lambda food: math.dist(position, (food[0], food[1])))

    def _find_nearest_threat(self, snake_id: str, position: tuple[float, float]) -> tuple[float, float] | None:
        nearest_segment = None
        nearest_distance = float("inf")
        for other_id, other_snake in self.snakes.items():
            if other_id == snake_id:
                continue
            for segment in other_snake.body[: min(8, len(other_snake.body))]:
                distance = math.dist(position, segment)
                if distance < nearest_distance:
                    nearest_distance = distance
                    nearest_segment = segment
        if nearest_distance < self.config.danger_radius:
            return nearest_segment
        return None

    def _distance_to_boundary(self, head: tuple[float, float]) -> float:
        return min(
            self.config.map_limit - abs(head[0]),
            self.config.map_limit - abs(head[1]),
        )

    def _update_bot_target(self, snake: SnakeState, turn_rate: float) -> None:
        now = time.time()
        if now - snake.last_bot_update < self.config.bot_retarget_interval:
            return

        snake.last_bot_update = now
        head = snake.body[0]
        nearest_threat = self._find_nearest_threat(snake.snake_id, head)

        if nearest_threat:
            snake.target_angle = self._angle_to(nearest_threat, head)
            snake.speed_mode = snake.current_length > self.config.initial_length + 2
            return

        if self._distance_to_boundary(head) < self.config.spawn_padding:
            snake.target_angle = self._angle_to(head, (0.0, 0.0))
            snake.speed_mode = False
            return

        nearest_food = self._find_nearest_food(head)
        if nearest_food:
            snake.target_angle = self._angle_to(head, (nearest_food[0], nearest_food[1]))
            snake.speed_mode = (
                snake.current_length > self.config.initial_length + 3
                and math.dist(head, (nearest_food[0], nearest_food[1])) > 120
            )
            snake.target_angle = self._normalize_angle(snake.target_angle + random.uniform(-12, 12))
            return

        snake.target_angle = self._normalize_angle(snake.target_angle + random.uniform(-turn_rate * 3, turn_rate * 3))
        snake.speed_mode = False

    def _apply_turning(self, snake: SnakeState, turn_rate: float) -> None:
        angle_diff = (snake.target_angle - snake.angle + 540) % 360 - 180
        if abs(angle_diff) <= turn_rate:
            snake.angle = snake.target_angle
        else:
            snake.angle = (snake.angle + (turn_rate if angle_diff > 0 else -turn_rate)) % 360

    def _compute_speed(self, snake: SnakeState) -> tuple[float, bool]:
        base_speed = max(
            self.config.min_speed,
            self.config.base_speed - snake.current_length * self.config.speed_decay_rate,
        )
        is_boosting = snake.speed_mode and snake.current_length > self.config.minimum_boost_length
        return (
            base_speed * self.config.acceleration_factor if is_boosting else base_speed,
            is_boosting,
        )

    def _move_snake(self, snake: SnakeState, speed: float, is_boosting: bool) -> tuple[float, float]:
        head_x, head_y = snake.body[0]
        radians = math.radians(snake.angle)
        new_head = (head_x + math.cos(radians) * speed, head_y + math.sin(radians) * speed)
        snake.body.insert(0, new_head)

        if is_boosting and random.random() < self.config.boost_drop_chance and len(snake.body) > 2:
            tail_x, tail_y = snake.body.pop()
            self.foods.append([tail_x, tail_y, 1, snake.color])

        return new_head

    def _handle_food_collision(self, snake: SnakeState, new_head: tuple[float, float]) -> bool:
        grew = False
        for index in range(len(self.foods) - 1, -1, -1):
            food_x, food_y, value, _color = self.foods[index]
            if math.dist(new_head, (food_x, food_y)) < self.config.food_radius:
                snake.score += int(value)
                self.foods.pop(index)
                for _ in range(int(value)):
                    snake.body.append(snake.body[-1])
                grew = True
        return grew

    def _trim_snake_tail(self, snake: SnakeState, grew: bool) -> None:
        expected_length = self.config.initial_length + snake.score
        if not grew and len(snake.body) > expected_length:
            snake.body.pop()

    def _is_invulnerable(self, snake: SnakeState) -> bool:
        return (time.time() - snake.spawn_time) < self.config.invulnerability_duration

    def _hits_boundary(self, head: tuple[float, float]) -> bool:
        return abs(head[0]) > self.config.map_limit or abs(head[1]) > self.config.map_limit

    def _hits_self(self, snake: SnakeState, head: tuple[float, float]) -> bool:
        for segment in snake.body[4:]:
            if math.dist(head, segment) < self.config.collision_radius:
                return True
        return False

    def _hits_other(self, snake_id: str, head: tuple[float, float]) -> bool:
        for other_id, other_snake in self.snakes.items():
            if other_id == snake_id:
                continue
            for segment in other_snake.body:
                if math.dist(head, segment) < self.config.collision_radius:
                    return True
        return False

    def _collect_deaths(self, moved_heads: dict[str, tuple[float, float]]) -> list[str]:
        dead_snakes: list[str] = []
        for snake_id, new_head in moved_heads.items():
            snake = self.snakes.get(snake_id)
            if not snake or self._is_invulnerable(snake):
                continue
            if self._hits_boundary(new_head) or self._hits_self(snake, new_head) or self._hits_other(snake_id, new_head):
                dead_snakes.append(snake_id)
        return dead_snakes

    def _process_deaths(self, dead_snakes: list[str]) -> None:
        for snake_id in dead_snakes:
            snake = self.snakes.get(snake_id)
            if not snake:
                continue
            if snake_id == "Player":
                self.outbox.put(("player_died", snake.current_length))
            for index in range(0, len(snake.body), 3):
                body_x, body_y = snake.body[index]
                self.foods.append([body_x, body_y, 2, snake.color])
            color = snake.color
            is_bot = snake.is_bot
            del self.snakes[snake_id]
            self.spawn_snake(snake_id, color, is_bot)

    def _physics_tick(self) -> None:
        self._drain_commands()

        moved_heads: dict[str, tuple[float, float]] = {}
        for snake in list(self.snakes.values()):
            turn_rate = max(1.0, self.config.base_turn_rate - snake.current_length * self.config.turn_decay_rate)
            if snake.is_bot:
                self._update_bot_target(snake, turn_rate)
            self._apply_turning(snake, turn_rate)
            speed, is_boosting = self._compute_speed(snake)
            new_head = self._move_snake(snake, speed, is_boosting)
            moved_heads[snake.snake_id] = new_head
            grew = self._handle_food_collision(snake, new_head)
            self._trim_snake_tail(snake, grew)

        dead_snakes = self._collect_deaths(moved_heads)
        self._process_deaths(dead_snakes)
        self._ensure_food_supply()

        snapshot = {
            "snakes": {snake_id: snake.snapshot() for snake_id, snake in self.snakes.items()},
            "foods": copy.deepcopy(self.foods),
        }
        self.outbox.put(snapshot)

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.running = False
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1)

    def run(self) -> None:
        self._ensure_food_supply()
        while self.running:
            try:
                self._physics_tick()
            except Exception as exc:
                print(f"IOServer error: {type(exc).__name__}: {exc}")
                self.running = False
            time.sleep(self.config.tick_rate)


class IOClient:
    def __init__(self, server_inbox: Queue, server_outbox: Queue, my_id: str):
        self.inbox = server_outbox
        self.outbox = server_inbox
        self.my_id = my_id

        self.wn = turtle.Screen()
        self.wn.bgcolor("#111111")
        self.wn.setup(800, 800)
        self.wn.tracer(0)

        self.drawer = turtle.Turtle()
        self.drawer.hideturtle()
        self.drawer.penup()

        self.wn.listen()
        self.wn.getcanvas().bind("<Motion>", self._handle_mouse_motion_event)
        self.wn.onclick(self._handle_restart_button_click)
        self.wn.onkeypress(lambda: self.set_speed(True), "space")
        self.wn.onkeyrelease(lambda: self.set_speed(False), "space")

        self.map_limit = GameConfig().map_limit
        self.current_view_range = float(self.map_limit + 100)
        self.best_score = 0
        self.current_player_score = 0
        self.is_game_over = False
        self.last_world_packet: dict | None = None
        self.running = True
        self.button_restart_bounds: tuple[float, float, float, float] | None = None

    def draw_text(
        self,
        text: str,
        x: float,
        y: float,
        font_size: int = 20,
        font_color: str = "white",
        align: str = "center",
        font_name: str = "Arial",
    ) -> None:
        self.drawer.penup()
        self.drawer.goto(x, y)
        self.drawer.pencolor(font_color)
        self.drawer.write(text, align=align, font=(font_name, font_size, "normal"))

    def _handle_restart_button_click(self, x: float, y: float) -> None:
        if not self.is_game_over or not self.button_restart_bounds:
            return
        min_x, min_y, max_x, max_y = self.button_restart_bounds
        if min_x <= x <= max_x and min_y <= y <= max_y:
            self.handle_restart()

    def _handle_mouse_motion_event(self, event) -> None:
        if self.is_game_over:
            return
        width = self.wn.window_width()
        height = self.wn.window_height()
        mouse_x = event.x - (width / 2)
        mouse_y = (height / 2) - event.y
        angle = math.degrees(math.atan2(mouse_y, mouse_x))
        self.outbox.put((self.my_id, "dir", angle))

    def set_speed(self, state: bool) -> None:
        if not self.is_game_over:
            self.outbox.put((self.my_id, "speed", state))

    def handle_restart(self) -> None:
        self.is_game_over = False
        self.last_world_packet = None
        self.current_view_range = float(self.map_limit + 100)
        self.button_restart_bounds = None
        self.outbox.put(("restart_game", self.my_id))
        self._drain_inbox()
        self.outbox.put((self.my_id, "dir", 0.0))
        self.drawer.clear()

    def _drain_inbox(self) -> None:
        while True:
            try:
                message = self.inbox.get_nowait()
            except Empty:
                return
            if isinstance(message, tuple) and message[0] == "player_died":
                self.current_player_score = max(self.current_player_score, int(message[1]))
                self.is_game_over = True
            elif isinstance(message, dict):
                self.last_world_packet = message

    def start(self) -> None:
        self.running = True
        self.render()

    def _draw_rect(
        self,
        min_x: float,
        min_y: float,
        max_x: float,
        max_y: float,
        color: str = "#444444",
        pen_size: int = 5,
    ) -> None:
        self.drawer.pencolor(color)
        self.drawer.pensize(pen_size)
        self.drawer.penup()
        self.drawer.goto(min_x, min_y)
        self.drawer.pendown()
        self.drawer.goto(max_x, min_y)
        self.drawer.goto(max_x, max_y)
        self.drawer.goto(min_x, max_y)
        self.drawer.goto(min_x, min_y)
        self.drawer.penup()

    def _draw_map_border_fixed(self) -> None:
        self._draw_rect(-self.map_limit, -self.map_limit, self.map_limit, self.map_limit)

    def _draw_map_border_dynamic(self, head_x: float, head_y: float, view_range: float) -> None:
        map_min = -self.map_limit
        map_max = self.map_limit
        viewport_min_x = head_x - view_range
        viewport_max_x = head_x + view_range
        viewport_min_y = head_y - view_range
        viewport_max_y = head_y + view_range

        if map_min <= viewport_max_x and map_max >= viewport_min_x:
            visible_min_x = max(map_min, viewport_min_x)
            visible_max_x = min(map_max, viewport_max_x)
            if map_min >= viewport_min_y and map_min <= viewport_max_y:
                self.drawer.pencolor("#666666")
                self.drawer.pensize(6)
                self.drawer.penup()
                self.drawer.goto(visible_min_x, map_min)
                self.drawer.pendown()
                self.drawer.goto(visible_max_x, map_min)
                self.drawer.penup()
            if map_max >= viewport_min_y and map_max <= viewport_max_y:
                self.drawer.pencolor("#666666")
                self.drawer.pensize(6)
                self.drawer.penup()
                self.drawer.goto(visible_min_x, map_max)
                self.drawer.pendown()
                self.drawer.goto(visible_max_x, map_max)
                self.drawer.penup()

        if map_min <= viewport_max_y and map_max >= viewport_min_y:
            visible_min_y = max(map_min, viewport_min_y)
            visible_max_y = min(map_max, viewport_max_y)
            if map_min >= viewport_min_x and map_min <= viewport_max_x:
                self.drawer.pencolor("#666666")
                self.drawer.pensize(6)
                self.drawer.penup()
                self.drawer.goto(map_min, visible_min_y)
                self.drawer.pendown()
                self.drawer.goto(map_min, visible_max_y)
                self.drawer.penup()
            if map_max >= viewport_min_x and map_max <= viewport_max_x:
                self.drawer.pencolor("#666666")
                self.drawer.pensize(6)
                self.drawer.penup()
                self.drawer.goto(map_max, visible_min_y)
                self.drawer.pendown()
                self.drawer.goto(map_max, visible_max_y)
                self.drawer.penup()

    def _draw_game_over(self) -> None:
        self.wn.setworldcoordinates(-400, -400, 400, 400)
        self.best_score = max(self.best_score, self.current_player_score)
        self.draw_text("游戏结束", 0, 150, 40, "red")
        self.draw_text(f"本局长度: {self.current_player_score}", 0, 90, 24)
        self.draw_text(f"历史最佳: {self.best_score}", 0, 45, 20, "#88ff88")
        self.draw_text("点击下方按钮重新开始", 0, -80, 18, "cyan")

        button_width = 180
        button_height = 50
        button_x = 0
        button_y = -140
        self.button_restart_bounds = (
            button_x - button_width / 2,
            button_y - button_height / 2,
            button_x + button_width / 2,
            button_y + button_height / 2,
        )

        self.drawer.goto(self.button_restart_bounds[0], self.button_restart_bounds[1])
        self.drawer.pencolor("gray")
        self.drawer.fillcolor("darkgray")
        self.drawer.begin_fill()
        self.drawer.pendown()
        self.drawer.goto(self.button_restart_bounds[2], self.button_restart_bounds[1])
        self.drawer.goto(self.button_restart_bounds[2], self.button_restart_bounds[3])
        self.drawer.goto(self.button_restart_bounds[0], self.button_restart_bounds[3])
        self.drawer.goto(self.button_restart_bounds[0], self.button_restart_bounds[1])
        self.drawer.end_fill()
        self.drawer.penup()
        self.draw_text("重新开始", button_x, button_y - 10, 20)

    def _draw_world(self, world: dict) -> None:
        my_snake = world["snakes"].get(self.my_id)
        if not my_snake:
            self.draw_text("等待游戏数据...", 0, 0, 20, "gray")
            self._draw_map_border_fixed()
            return

        length = len(my_snake["body"])
        self.current_player_score = length
        target_view_range = 350 + (length * 1.5)
        self.current_view_range += (target_view_range - self.current_view_range) * 0.1
        head_x, head_y = my_snake["body"][0]

        self.wn.setworldcoordinates(
            head_x - self.current_view_range,
            head_y - self.current_view_range,
            head_x + self.current_view_range,
            head_y + self.current_view_range,
        )
        self._draw_map_border_dynamic(head_x, head_y, self.current_view_range)

        for food_x, food_y, value, color in world["foods"]:
            self.drawer.goto(food_x, food_y)
            self.drawer.dot(10 if int(value) > 1 else 5, color)

        for snake_id, snake in world["snakes"].items():
            self.drawer.color(snake["color"])
            for index, position in enumerate(snake["body"]):
                self.drawer.goto(position[0], position[1])
                self.drawer.dot(18 if index == 0 else 14)

        mode_text = "加速中" if my_snake["speed_mode"] else "巡航"
        self.wn.title(f"IO Arena | 长度: {length} | 模式: {mode_text}")

    def render(self) -> None:
        try:
            if not self.running:
                return

            self.drawer.clear()
            self._drain_inbox()

            if self.is_game_over:
                self._draw_game_over()
            elif self.last_world_packet:
                self._draw_world(self.last_world_packet)
            else:
                self.draw_text("等待游戏数据...", 0, 0, 20, "gray")
                self._draw_map_border_fixed()
        except Exception as exc:
            print(f"IOClient render error: {type(exc).__name__}: {exc}")
        finally:
            self.wn.update()
            self.wn.ontimer(self.render, 25)


if __name__ == "__main__":
    server = IOServer()
    server.spawn_snake("Player", "#00FFCC")

    colors = ["#FF5555", "#FFAA00", "#AA55FF", "#55FF55", "#FFFFFF"]
    for index in range(6):
        server.spawn_snake(f"Bot_{index}", random.choice(colors), is_bot=True)

    try:
        server.start()
        client = IOClient(server.inbox, server.outbox, "Player")
        client.start()
        turtle.mainloop()
    finally:
        server.stop()
