# Snake Game

这个目录现在包含一套更完整的联机贪吃蛇原型：

- `server/game_logic.py`
  负责世界状态、碰撞、AOI、死亡掉落、排行榜和延迟重生。
- `server/server.py`
  提供 WebSocket 服务，处理输入校验、状态广播和客户端生命周期。
- `client_simulator/client.py`
  是一个命令行调试客户端，不是图形前端，但已经能观察核心协议状态。

## 当前协议

服务端地址：

```text
ws://localhost:8766
```

客户端可发送的消息：

```json
{"type": "move", "angle": 1.57}
{"type": "boost", "enabled": true}
{"type": "ping"}
{"type": "respawn"}
```

服务端会返回：

- `player_id`
- `game_state`
- `error`

`game_state` 里当前包含这些重点字段：

- `game_tick`
- `snakes`
- `food`
- `player_snake`
- `leaderboard`
- `respawn_in`

## 模拟客户端现在能看到什么

`client_simulator/client.py` 现在会输出：

- 当前 tick
- 自己蛇头坐标、长度、分数、是否加速
- 可见蛇数量和食物数量
- 排行榜
- 重生倒计时
- 距离地图边界的最近距离和边界预警
- 服务端错误消息

它还会自动：

- 发送 `move`
- 随机切换 `boost`
- 定时发送 `ping`
- 死亡后在可重生时发送 `respawn`
- 靠近地图边界时主动转向，避免一直撞墙

## 运行

先安装依赖：

```bash
pip install websockets
```

启动服务端：

```bash
cd snake_game/server
python server.py
```

启动模拟客户端：

```bash
cd snake_game/client_simulator
python client.py
```

你可以同时启动多个模拟客户端，服务端会给每个客户端分配独立蛇实例。

## 说明

这个目录里目前仍然没有真正的图形化联机客户端。

如果你下一步要继续增强，最值得做的是：

1. 新建一个真正的联机图形前端，把 `leaderboard`、`respawn_in` 和地图边界渲染出来。
2. 给服务端加 bot、房间、持久化排行榜和断线重连。
