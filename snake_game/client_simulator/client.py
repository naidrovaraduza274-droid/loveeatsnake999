import asyncio
import json
import math
import random
from dataclasses import dataclass, field

import websockets


SERVER_URL = "ws://localhost:8766"
MAP_WIDTH = 2000
MAP_HEIGHT = 2000
EDGE_WARNING_DISTANCE = 180


@dataclass
class ClientState:
    player_id: str | None = None
    player_snake: dict | None = None
    leaderboard: list[dict] = field(default_factory=list)
    respawn_in: int = 0
    game_tick: int = 0
    visible_snakes: int = 0
    visible_food: int = 0
    last_error: str | None = None


client_state = ClientState()


def describe_border_distance(head: dict | None) -> str:
    if not head:
        return "unknown"
    x = float(head["x"])
    y = float(head["y"])
    left = x
    right = MAP_WIDTH - x
    bottom = y
    top = MAP_HEIGHT - y
    nearest = min(left, right, bottom, top)

    if nearest > EDGE_WARNING_DISTANCE:
        return f"safe ({nearest:.1f})"

    closest_side = min(
        [
            ("left", left),
            ("right", right),
            ("bottom", bottom),
            ("top", top),
        ],
        key=lambda item: item[1],
    )
    return f"warning: {closest_side[0]} border {closest_side[1]:.1f}"


def render_leaderboard(entries: list[dict]) -> str:
    if not entries:
        return "empty"
    return " | ".join(
        f"#{index + 1} {entry['id'][:8]} score={entry['score']} len={entry['length']}"
        for index, entry in enumerate(entries)
    )


def print_game_state() -> None:
    snake = client_state.player_snake
    print(f"\n--- Tick {client_state.game_tick} ---")
    print(f"Visible snakes: {client_state.visible_snakes} | Visible food: {client_state.visible_food}")
    print(f"Leaderboard: {render_leaderboard(client_state.leaderboard)}")

    if snake:
        head = snake["body"][0]
        print(f"My head: ({head['x']:.2f}, {head['y']:.2f})")
        print(f"My length: {snake['length']} | score: {snake['score']} | boost: {snake['is_boosting']}")
        print(f"Map border: {describe_border_distance(head)}")
    else:
        print("My snake: waiting to respawn")
        print(f"Respawn in: {client_state.respawn_in} ticks")

    if client_state.last_error:
        print(f"Last error: {client_state.last_error}")


async def receive_game_state(websocket) -> None:
    async for message in websocket:
        state = json.loads(message)
        message_type = state.get("type")

        if message_type == "player_id":
            client_state.player_id = state["id"]
            print(f"Received player ID: {client_state.player_id}")
            continue

        if message_type == "error":
            client_state.last_error = state.get("message", "unknown_error")
            print(f"Server error: {client_state.last_error}")
            continue

        if message_type != "game_state":
            print(f"Unknown message type: {message_type}")
            continue

        client_state.game_tick = state.get("game_tick", 0)
        client_state.player_snake = state.get("player_snake")
        client_state.leaderboard = state.get("leaderboard", [])
        client_state.respawn_in = state.get("respawn_in", 0)
        client_state.visible_snakes = len(state.get("snakes", []))
        client_state.visible_food = len(state.get("food", []))
        print_game_state()


async def send_input(websocket) -> None:
    direction = random.uniform(0, 2 * math.pi)
    boost_enabled = False

    while True:
        if not client_state.player_id:
            await asyncio.sleep(0.2)
            continue

        if client_state.player_snake is None:
            if client_state.respawn_in <= 0:
                await websocket.send(json.dumps({"type": "respawn"}))
            await asyncio.sleep(0.5)
            continue

        head = client_state.player_snake["body"][0]
        x = float(head["x"])
        y = float(head["y"])

        if x < EDGE_WARNING_DISTANCE:
            direction = 0.0
        elif x > MAP_WIDTH - EDGE_WARNING_DISTANCE:
            direction = math.pi
        elif y < EDGE_WARNING_DISTANCE:
            direction = math.pi / 2
        elif y > MAP_HEIGHT - EDGE_WARNING_DISTANCE:
            direction = math.pi * 1.5
        elif random.random() < 0.35:
            direction = (direction + random.uniform(-0.8, 0.8)) % (2 * math.pi)

        should_boost = client_state.player_snake["length"] > 8 and random.random() < 0.25
        if should_boost != boost_enabled:
            boost_enabled = should_boost
            await websocket.send(json.dumps({"type": "boost", "enabled": boost_enabled}))

        await websocket.send(json.dumps({"type": "move", "angle": direction}))
        await asyncio.sleep(random.uniform(0.25, 0.6))


async def send_ping(websocket) -> None:
    while True:
        await websocket.send(json.dumps({"type": "ping"}))
        await asyncio.sleep(5)


async def main() -> None:
    print(f"Connecting to {SERVER_URL}...")
    async with websockets.connect(SERVER_URL) as websocket:
        print("Connected to server.")
        await asyncio.gather(
            receive_game_state(websocket),
            send_input(websocket),
            send_ping(websocket),
        )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Client stopped.")
    except ConnectionRefusedError:
        print("Connection refused. Is the server running?")
