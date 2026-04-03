import collections
import math
import random
import uuid
from dataclasses import dataclass, field


GRID_SIZE = 100
MAP_WIDTH = 3200
MAP_HEIGHT = 3200
INITIAL_SNAKE_LENGTH = 5
INITIAL_SNAKE_SPEED = 5.0
BOOST_MULTIPLIER = 1.75
MAX_FOOD = 100
FOOD_BATCH_SPAWN = 2
HEAD_RADIUS = 8.0
FOOD_RADIUS = 4.0
SAFE_SPAWN_RADIUS = 120.0
INVULNERABILITY_TICKS = 50
BOOST_LOSS_CHANCE = 0.06
RESPAWN_DELAY_TICKS = 40
LEADERBOARD_SIZE = 5


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def distance(self, other: "Point") -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y}


@dataclass
class Food:
    food_id: uuid.UUID
    position: Point
    value: int = 1
    radius: float = FOOD_RADIUS

    def to_dict(self) -> dict:
        return {
            "id": str(self.food_id),
            "position": self.position.to_dict(),
            "value": self.value,
        }


@dataclass
class Snake:
    snake_id: uuid.UUID
    body: collections.deque = field(default_factory=collections.deque)
    direction_angle: float = 0.0
    speed: float = INITIAL_SNAKE_SPEED
    length: int = INITIAL_SNAKE_LENGTH
    score: int = 0
    is_alive: bool = True
    is_boosting: bool = False
    head_radius: float = HEAD_RADIUS
    spawn_tick: int = 0

    @classmethod
    def create(
        cls,
        snake_id: uuid.UUID,
        x: float,
        y: float,
        initial_direction_angle: float = 0.0,
        spawn_tick: int = 0,
    ) -> "Snake":
        snake = cls(
            snake_id=snake_id,
            direction_angle=initial_direction_angle,
            spawn_tick=spawn_tick,
        )
        for index in range(INITIAL_SNAKE_LENGTH):
            snake.body.append(
                Point(
                    x - index * math.cos(initial_direction_angle) * snake.speed,
                    y - index * math.sin(initial_direction_angle) * snake.speed,
                )
            )
        return snake

    def get_head(self) -> Point:
        return self.body[0]

    def move(self) -> None:
        if not self.is_alive:
            return

        current_speed = self.speed * (BOOST_MULTIPLIER if self.is_boosting else 1.0)
        head = self.get_head()
        new_x = head.x + current_speed * math.cos(self.direction_angle)
        new_y = head.y + current_speed * math.sin(self.direction_angle)

        if not (0 <= new_x < MAP_WIDTH and 0 <= new_y < MAP_HEIGHT):
            self.is_alive = False
            return

        self.body.appendleft(Point(new_x, new_y))

        if self.is_boosting and self.length > INITIAL_SNAKE_LENGTH and random.random() < BOOST_LOSS_CHANCE:
            self.length -= 1
        while len(self.body) > self.length:
            self.body.pop()

    def eat_food(self, food_item: Food) -> None:
        self.length += food_item.value
        self.score += food_item.value

    def set_direction(self, angle: float) -> None:
        self.direction_angle = float(angle) % (2 * math.pi)

    def set_boost(self, enabled: bool) -> None:
        self.is_boosting = bool(enabled)

    def to_dict(self) -> dict:
        return {
            "id": str(self.snake_id),
            "body": [point.to_dict() for point in self.body],
            "direction_angle": self.direction_angle,
            "speed": self.speed,
            "length": self.length,
            "score": self.score,
            "is_alive": self.is_alive,
            "is_boosting": self.is_boosting,
            "spawn_tick": self.spawn_tick,
        }


class GameWorld:
    def __init__(self):
        self.snakes: dict[uuid.UUID, Snake] = {}
        self.food: dict[uuid.UUID, Food] = {}
        self.snake_grid = collections.defaultdict(set)
        self.food_grid = collections.defaultdict(set)
        self.game_tick = 0
        self.pending_respawns: dict[uuid.UUID, int] = {}

    def add_snake(
        self, snake_id: uuid.UUID, x: float | None = None, y: float | None = None, initial_direction_angle: float = 0.0
    ) -> Snake:
        spawn_x, spawn_y = self._find_spawn_position() if x is None or y is None else (x, y)
        snake = Snake.create(snake_id, spawn_x, spawn_y, initial_direction_angle, self.game_tick)
        self.snakes[snake_id] = snake
        self._index_snake(snake)
        return snake

    def remove_snake(self, snake_id: uuid.UUID) -> None:
        snake = self.snakes.pop(snake_id, None)
        if not snake:
            return
        self._deindex_snake(snake)

    def _get_grid_coords(self, x: float, y: float) -> tuple[int, int]:
        return int(x // GRID_SIZE), int(y // GRID_SIZE)

    def _get_neighbor_cells(self, point: Point, radius_in_cells: int = 1) -> list[tuple[int, int]]:
        cell_x, cell_y = self._get_grid_coords(point.x, point.y)
        cells = []
        for dx in range(-radius_in_cells, radius_in_cells + 1):
            for dy in range(-radius_in_cells, radius_in_cells + 1):
                cells.append((cell_x + dx, cell_y + dy))
        return cells

    def _index_snake(self, snake: Snake) -> None:
        seen_cells = set()
        for segment in snake.body:
            cell = self._get_grid_coords(segment.x, segment.y)
            if cell not in seen_cells:
                self.snake_grid[cell].add(snake.snake_id)
                seen_cells.add(cell)

    def _deindex_snake(self, snake: Snake) -> None:
        seen_cells = set()
        for segment in snake.body:
            cell = self._get_grid_coords(segment.x, segment.y)
            if cell in seen_cells:
                continue
            self.snake_grid[cell].discard(snake.snake_id)
            if not self.snake_grid[cell]:
                self.snake_grid.pop(cell, None)
            seen_cells.add(cell)

    def _index_food(self, food: Food) -> None:
        cell = self._get_grid_coords(food.position.x, food.position.y)
        self.food_grid[cell].add(food.food_id)

    def _deindex_food(self, food: Food) -> None:
        cell = self._get_grid_coords(food.position.x, food.position.y)
        self.food_grid[cell].discard(food.food_id)
        if not self.food_grid[cell]:
            self.food_grid.pop(cell, None)

    def _find_spawn_position(self) -> tuple[float, float]:
        for _ in range(50):
            x = random.uniform(100, MAP_WIDTH - 100)
            y = random.uniform(100, MAP_HEIGHT - 100)
            candidate = Point(x, y)
            if self._is_spawn_safe(candidate):
                return x, y
        return random.uniform(100, MAP_WIDTH - 100), random.uniform(100, MAP_HEIGHT - 100)

    def _is_spawn_safe(self, candidate: Point) -> bool:
        for snake in self.snakes.values():
            for segment in snake.body:
                if candidate.distance(segment) < SAFE_SPAWN_RADIUS:
                    return False
        return True

    def _spawn_food(self) -> None:
        while len(self.food) < MAX_FOOD:
            food_id = uuid.uuid4()
            point = Point(random.uniform(0, MAP_WIDTH), random.uniform(0, MAP_HEIGHT))
            food = Food(food_id=food_id, position=point)
            self.food[food_id] = food
            self._index_food(food)
            if len(self.food) % FOOD_BATCH_SPAWN == 0:
                break

    def _spawn_food_at(self, point: Point, value: int = 1) -> None:
        if len(self.food) >= MAX_FOOD:
            return
        food_id = uuid.uuid4()
        food = Food(food_id=food_id, position=point, value=value)
        self.food[food_id] = food
        self._index_food(food)

    def _iter_nearby_snakes(self, point: Point) -> list[Snake]:
        nearby_ids = set()
        for cell in self._get_neighbor_cells(point):
            nearby_ids.update(self.snake_grid.get(cell, set()))
        return [self.snakes[snake_id] for snake_id in nearby_ids if snake_id in self.snakes]

    def _iter_nearby_food(self, point: Point) -> list[Food]:
        nearby_ids = set()
        for cell in self._get_neighbor_cells(point):
            nearby_ids.update(self.food_grid.get(cell, set()))
        return [self.food[food_id] for food_id in nearby_ids if food_id in self.food]

    def _check_collisions(self) -> None:
        consumed_food_ids: set[uuid.UUID] = set()
        dead_snake_ids: set[uuid.UUID] = set()

        for snake_id, snake in list(self.snakes.items()):
            if not snake.is_alive:
                dead_snake_ids.add(snake_id)
                continue

            head = snake.get_head()
            is_invulnerable = (self.game_tick - snake.spawn_tick) < INVULNERABILITY_TICKS

            if is_invulnerable:
                for food_item in self._iter_nearby_food(head):
                    if food_item.food_id in consumed_food_ids:
                        continue
                    if head.distance(food_item.position) < snake.head_radius + food_item.radius:
                        snake.eat_food(food_item)
                        consumed_food_ids.add(food_item.food_id)
                continue

            for other_snake in self._iter_nearby_snakes(head):
                if other_snake.snake_id == snake_id or not other_snake.is_alive:
                    continue
                for segment in other_snake.body:
                    if head.distance(segment) < snake.head_radius + HEAD_RADIUS / 2:
                        snake.is_alive = False
                        dead_snake_ids.add(snake_id)
                        break
                if snake_id in dead_snake_ids:
                    break

            if snake_id in dead_snake_ids:
                continue

            self_segments = list(snake.body)[4:]
            for segment in self_segments:
                if head.distance(segment) < snake.head_radius:
                    snake.is_alive = False
                    dead_snake_ids.add(snake_id)
                    break

            if snake_id in dead_snake_ids:
                continue

            for food_item in self._iter_nearby_food(head):
                if food_item.food_id in consumed_food_ids:
                    continue
                if head.distance(food_item.position) < snake.head_radius + food_item.radius:
                    snake.eat_food(food_item)
                    consumed_food_ids.add(food_item.food_id)

        for food_id in consumed_food_ids:
            food_item = self.food.pop(food_id, None)
            if food_item:
                self._deindex_food(food_item)

        for snake_id in dead_snake_ids:
            snake = self.snakes.get(snake_id)
            if snake:
                step = max(1, len(snake.body) // 6)
                for segment in list(snake.body)[::step]:
                    self._spawn_food_at(segment, value=2)
                self.pending_respawns[snake_id] = self.game_tick + RESPAWN_DELAY_TICKS
            self.remove_snake(snake_id)

    def _process_respawns(self) -> None:
        ready_ids = [
            snake_id for snake_id, respawn_tick in self.pending_respawns.items()
            if self.game_tick >= respawn_tick
        ]
        for snake_id in ready_ids:
            self.pending_respawns.pop(snake_id, None)
            if snake_id not in self.snakes:
                self.add_snake(snake_id, initial_direction_angle=random.uniform(0, math.tau))

    def update(self) -> None:
        self.game_tick += 1

        for snake in list(self.snakes.values()):
            self._deindex_snake(snake)
            snake.move()
            if snake.is_alive:
                self._index_snake(snake)

        if len(self.food) < MAX_FOOD:
            self._spawn_food()

        self._check_collisions()
        self._process_respawns()

    def get_leaderboard(self) -> list[dict]:
        ranked_snakes = sorted(
            self.snakes.values(),
            key=lambda snake: (snake.score, snake.length),
            reverse=True,
        )
        return [
            {
                "id": str(snake.snake_id),
                "score": snake.score,
                "length": snake.length,
            }
            for snake in ranked_snakes[:LEADERBOARD_SIZE]
        ]

    def get_aoi_entities(self, snake_id: uuid.UUID) -> dict:
        snake = self.snakes.get(snake_id)
        if not snake:
            return {"snakes": [], "food": []}

        head = snake.get_head()
        visible_snake_ids = set()
        visible_food_ids = set()

        for cell in self._get_neighbor_cells(head, radius_in_cells=2):
            visible_snake_ids.update(self.snake_grid.get(cell, set()))
            visible_food_ids.update(self.food_grid.get(cell, set()))

        return {
            "snakes": [self.snakes[s_id].to_dict() for s_id in visible_snake_ids if s_id in self.snakes],
            "food": [self.food[f_id].to_dict() for f_id in visible_food_ids if f_id in self.food],
        }
