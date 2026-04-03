import asyncio
import contextlib
import json
import math
import random
import uuid

import websockets
from websockets.exceptions import ConnectionClosed

from game_logic import GameWorld


GAME_TICK_RATE = 20
GAME_LOOP_INTERVAL = 1 / GAME_TICK_RATE
SERVER_HOST = "localhost"
SERVER_PORT = 8766


game_world = GameWorld()
connected_clients: dict[uuid.UUID, websockets.ServerConnection] = {}
world_lock = asyncio.Lock()


async def unregister_client(client_id: uuid.UUID) -> None:
    websocket = connected_clients.pop(client_id, None)
    if websocket is not None:
        try:
            await websocket.close()
        except ConnectionClosed:
            pass

    async with world_lock:
        game_world.remove_snake(client_id)
        game_world.pending_respawns.pop(client_id, None)


def build_error(message: str) -> str:
    return json.dumps({"type": "error", "message": message})


def parse_angle(value, fallback: float) -> float:
    try:
        angle = float(value)
    except (TypeError, ValueError):
        return fallback
    return angle % (2 * math.pi)


def random_spawn_angle() -> float:
    return random.uniform(0, 2 * math.pi)


async def send_state(client_id: uuid.UUID, websocket: websockets.ServerConnection) -> bool:
    async with world_lock:
        if client_id not in game_world.snakes and client_id not in game_world.pending_respawns:
            return False
        player_snake = game_world.snakes.get(client_id)
        aoi_data = game_world.get_aoi_entities(client_id) if player_snake else {"snakes": [], "food": []}
        state = {
            "type": "game_state",
            "game_tick": game_world.game_tick,
            "snakes": aoi_data["snakes"],
            "food": aoi_data["food"],
            "player_snake": player_snake.to_dict() if player_snake else None,
            "leaderboard": game_world.get_leaderboard(),
            "respawn_in": max(0, game_world.pending_respawns.get(client_id, game_world.game_tick) - game_world.game_tick),
        }

    try:
        await websocket.send(json.dumps(state))
        return True
    except ConnectionClosed:
        return False


async def game_loop() -> None:
    while True:
        async with world_lock:
            game_world.update()

        disconnected_clients = []
        for client_id, websocket in list(connected_clients.items()):
            sent = await send_state(client_id, websocket)
            if not sent:
                disconnected_clients.append(client_id)

        for client_id in disconnected_clients:
            await unregister_client(client_id)

        await asyncio.sleep(GAME_LOOP_INTERVAL)


async def handle_client(websocket) -> None:
    client_id = uuid.uuid4()
    connected_clients[client_id] = websocket

    async with world_lock:
        game_world.add_snake(client_id, initial_direction_angle=math.tau * 0.25)

    try:
        await websocket.send(json.dumps({"type": "player_id", "id": str(client_id)}))

        async for message in websocket:
            try:
                data = json.loads(message)
            except json.JSONDecodeError:
                await websocket.send(build_error("invalid_json"))
                continue

            if not isinstance(data, dict):
                await websocket.send(build_error("invalid_payload"))
                continue

            message_type = data.get("type")
            async with world_lock:
                current_snake = game_world.snakes.get(client_id)
                if message_type == "ping":
                    pass
                elif message_type == "move":
                    if not current_snake or not current_snake.is_alive:
                        await websocket.send(build_error("snake_unavailable"))
                        continue
                    current_snake.set_direction(parse_angle(data.get("angle"), current_snake.direction_angle))
                elif message_type == "boost":
                    if not current_snake or not current_snake.is_alive:
                        await websocket.send(build_error("snake_unavailable"))
                        continue
                    current_snake.set_boost(bool(data.get("enabled", False)))
                elif message_type == "respawn":
                    if client_id not in game_world.snakes and client_id not in game_world.pending_respawns:
                        game_world.add_snake(client_id, initial_direction_angle=random_spawn_angle())
                else:
                    await websocket.send(build_error("unknown_message_type"))

    except ConnectionClosed:
        pass
    finally:
        await unregister_client(client_id)


async def main() -> None:
    loop_task = asyncio.create_task(game_loop())
    try:
        async with websockets.serve(
            handle_client,
            SERVER_HOST,
            SERVER_PORT,
            ping_interval=20,
            ping_timeout=20,
            max_size=2**20,
        ):
            print(f"Game server listening on ws://{SERVER_HOST}:{SERVER_PORT}")
            await asyncio.Future()
    finally:
        loop_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop_task


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Game server stopped.")
