# Live Avatar Platform RTC Python SDK

[English](README.md)

这是 Live Avatar **Platform RTC** 模式的后端 Agent SDK。ASR、LLM 和 TTS
全部由开发者应用负责；SDK 将这些管线接入平台 LiveKit 房间：用户音频以 PCM
帧进入后端，开发者生成的 TTS PCM 音频驱动数字人说话。本包不提供平台 TTS
或文本输入兼容 API。

SDK 支持精确的 response 生命周期跟踪和流式 system prompt，
同时提供音频发送和一次性 prompt API。

## 安装

```bash
pip install liveavatar-platform-rtc==1.1.5
```

需要 Python 3.10 或更高版本。

## 开发安装

```bash
pip install -e ".[dev]"
```

## 最小示例

```python
import asyncio
import os
from liveavatar_rtc import AudioFrame, PlatformRTCClient

client = PlatformRTCClient(
    api_key=os.environ["LIVEAVATAR_API_KEY"],
    avatar_id=os.environ["LIVEAVATAR_AVATAR_ID"],
    input_sample_rate=16000,
    output_sample_rate=24000,
)

async with client as session:
    print(session.frontend_connection)  # 分发给前端
    pipeline_input: asyncio.Queue[AudioFrame] = asyncio.Queue()

    @session.on("user_audio_frame")
    async def on_user_audio(frame: AudioFrame) -> None:
        # 输入开发者的 ASR/Omni，再发布开发者自己的 TTS 音频。
        await pipeline_input.put(frame)

    await session.wait_for_user(timeout=30)
    await session.wait_for_scene_ready(timeout=30)
    await asyncio.Event().wait()
```

[`examples/basic_agent.py`](examples/basic_agent.py) 提供了语法可运行、无需外部
AI 服务的管线骨架。它会连接房间并消费用户音频，但在接入真实的开发者 ASR、
LLM 和 TTS 前会刻意不生成数字人语音；程序启动时也会打印此警告。

完整 Platform RTC 协议模型见 [`PROTOCOL.zh.md`](PROTOCOL.zh.md)。
会话中切视频见 [切视频](#切视频)。

## 开播嘴唇驱动模型

创建 `PlatformRTCClient` 时，设置可选字符串参数 `renderer_profile`，为本次会话指定渲染模型。

| 参数值 | 渲染模型 |
| --- | --- |
| `normal` | 普通人物模型，不会自动选择 4K。 |
| `pet` | 动物模型。 |
| `4k` | 4K 模型。 |
| `cartoon` | 卡通模型。 |

省略 `renderer_profile` 或将其设为 `None` 时，平台按 Avatar 的默认规则选模。

```python
client = PlatformRTCClient(api_key=api_key, avatar_id=avatar_id, renderer_profile="cartoon")
```

所选模型用于本次会话。

## 连接与就绪阶段

1. `await client.connect()`（或进入异步上下文）创建平台会话，并让后端 Agent
   连接 LiveKit。
2. 将 `session.frontend_connection` 发给前端。其中只有用户的 `user_token` 和
   `sfu_url`；不得发送 API Key 或 Agent Token。
3. `await session.wait_for_user()` 等待前端用户加入同一房间。
4. `await session.wait_for_scene_ready()` 等待 `scene.ready` 事件（由平台通过 renderer 发送）；
   此后再开始数字人音频输出。

可观察状态包括 `is_agent_connected`、`is_user_joined`、
`is_user_audio_subscribed`、`is_scene_ready`、`is_closing` 和 `is_closed`。
等待超时抛出 `SessionWaitTimeoutError`，等待期间关闭则抛出
`SessionClosedError`。

## 开发者自有音频管线

SDK 通过 `user_audio_frame` 发送单声道 PCM16，并重采样到
`input_sample_rate`（默认 16 kHz），可直接交给开发者的 ASR 或 Omni 模型。
LLM 与 TTS 也完全运行在开发者后端。

使用 `await session.publish_audio(frame)` 发布单帧，或使用
`await session.publish_audio_stream(frames)` 流式发布异步迭代器。输出必须为
单声道 PCM16，且采样率与协商值一致。推荐值和客户端默认值是 24 kHz；会话
启动响应可以覆盖 `output_sample_rate`，SDK 会按服务端最终值校验。实时播放
缓冲和 Opus 编码由 LiveKit 负责，应用无需自行编码 Opus。

```python
async def tts_frames():
    async for pcm in my_streaming_tts():
        yield AudioFrame.from_pcm(pcm, sample_rate=24000)

await session.publish_audio_stream(tts_frames())
```

外部音频不走 `publish_audio`。那条轨是人声，会驱动嘴唇。

```python
client = PlatformRTCClient(..., external_audio_config={"sampleRate": 48000, "channels": 2})
session = await client.connect()
await session.publish_external_audio(pcm)
await session.interrupt(interrupt_scope="BGM_ONLY")
await session.interrupt(interrupt_scope="VOICE_AND_ACCOMPANIMENT")
```

`PlatformRTCClient` 新增可选参数 `external_audio_config`。不传则跟随本次语音格式。非 0 的 `sampleRate` 只能是 16000、24000、44100 或 48000，`channels` 为 1 或 2。开播时以 `externalAudioConfig` 发送。

`publish_external_audio(pcm)` 发送伴奏。`pcm` 为 16 位小端 PCM，只播放，不驱动口型。不要用 `publish_audio` 发送这段音频。采样率和声道必须与 `external_audio_config` 一致；未设置该参数时，必须与本次会话的 TTS 音频格式一致。

`send_external_playback(request_id, response_id, frames)` 在平台 TTS 会话中把开发者 PCM 当人声轮播放。控制事件是 `response.audio.start` 和 `response.audio.finish`，`data.purpose` 为 `external`。PCM 仍是 LiveKit 裸音频，不加 WebSocket 帧头。SDK 不重采样。

PCM 会经过 base64 放进数据通道消息，因此 PCM 本身不要超过 48000 字节，编码后的消息才能保持在 65536 字节以内。超过这个限制的帧会被关闭。后续每个包都要在已发送音频播放完之前送到。例如一包含 200 毫秒音频时，不要等满 200 毫秒再发下一包。第一包可以比后面的包更长，用来先准备一段可播放的音频，但仍然不能超过上面的大小限制。

`interrupt` 新增字符串参数 `interrupt_scope`。

| 取值 | 效果 |
|---|---|
| 不传、空字符串或 `VOICE_ONLY` | 停止语音播放，并取消本地语音流、清除待播放语音、触发 `interrupted` |
| `BGM_ONLY` | 只清除尚未播放的外部音频。本地语音流继续 |
| `VOICE_AND_ACCOMPANIMENT` | 停止语音播放并清除尚未播放的外部音频。本地语音流也会取消 |

该参数的值写入事件 `control.interrupt` 的 `data.interruptScope`。底板视频中的音频不会被清除。

## 事件与协议钩子

已有的 `session.on("error")` 回调可能收到本地 `Exception`，也可能收到平台 `DataChannelEvent`。平台反馈从 `event.data.get("code")`、`event.data.get("message")` 和 `event.request_id`（协议字段为 `requestId`）读取，缺失值保留 None；本地异常单独处理。

`SWITCH_VIDEO_PARTIAL_SUCCESS` 表示部分目标已受理，`SWITCH_VIDEO_RESULT_UNKNOWN` 表示受理结果未知。按 `code` 判断，通过 `request_id` 关联原请求，不解析 `message`，不自动整单重试。受理不代表已发生播放切换；通过 `SCENE_RESOURCE_TRANSITION` 观察实际资源切换。REST 切视频状态码为 `0`（全部受理）、`41005`（部分受理）及既有失败码；`41004` 也可能表示结果未知。

```python
from liveavatar_rtc import DataChannelEvent

@session.on("error")
async def on_error(event: Exception | DataChannelEvent) -> None:
    if isinstance(event, Exception):
        print("本地 SDK 异常：", event)
        return
    code = event.data.get("code")
    if code == "SWITCH_VIDEO_PARTIAL_SUCCESS":
        print("部分目标已受理：", event.request_id)
    elif code == "SWITCH_VIDEO_RESULT_UNKNOWN":
        print("受理结果未知：", event.request_id)
    else:
        print("平台错误：", code, event.request_id, event.data.get("message"))
    # 部分受理或结果未知时，不自动整单重试。
```

使用 `@session.on(event_name)` 注册处理器。常用事件包括
`USER_AUDIO_FRAME`、`USER_JOINED`、`USER_LEFT`、`SCENE_READY`、
`SCENE_RESOURCE_TRANSITION`、`SESSION_STATE`、`SESSION_CLOSING`、`DISCONNECTED`、`ERROR` 和
`CUSTOM_EVENT`。未知 Data Channel 事件会作为 `CUSTOM_EVENT` 转发，并保留
原始元数据。

平台会在 renderer 即将切换视频资源时发送 `SCENE_RESOURCE_TRANSITION`，包括自然结束、
HARD 中途强切、GRACEFUL 实际切换及同资源循环。
这是单向通知；handler 返回值不会确认、取消或延迟 renderer 的视频切换。

```python
from liveavatar_rtc import DataChannelEvent, SCENE_RESOURCE_TRANSITION

@session.on(SCENE_RESOURCE_TRANSITION)
async def on_resource_transition(event: DataChannelEvent) -> None:
    previous_id = event.data["previousResourceId"]
    next_id = event.data["nextResourceId"]
    next_duration_ms = event.data.get("nextDurationMs")
    print("nextDurationMs:", next_duration_ms if next_duration_ms is not None else "unknown")
    message = event.data.get("message")
```

`previousResourceId` 和 `nextResourceId` 是必填的稳定业务资源 ID，不是 URL、
文件路径或展示名称。`message` 是可选的可读说明文本，仅适合日志或排查，不要用它做
业务分支判断。`session_id`、`request_id`、`timestamp`、participant identity
和 topic 都是 `DataChannelEvent` 上的 envelope 元数据，不在 `data` 内。事件没有
`streamId` 字段，因为当前 RTC session 已经限定了 stream 范围。

可选字段 `nextDurationMs` 为下一完整素材的总时长，不是剩余播放时长。单位为毫秒，取值为正有符号 int64 整数（`1`–`9223372036854775807`）。未知时不带该 key，`event.data.get("nextDurationMs")` 返回 `None`。SDK 会从 `data` 中去掉非法时长，其他字段合法时仍会分发该事件。

开发者 ASR/VAD 与应用自定义观测管线可调用：

```python
await session.send_voice_start(request_id)
await session.send_asr_partial(request_id, text, seq)
await session.send_voice_finish(request_id)
await session.send_asr_final(request_id, text)
await session.send_custom_event("vendor.event", {"value": 1})
```

RTC SDK 不提供 `response.chunk` / `response.done` helper。数字人语音由开发者
发布到 LiveKit 的音频 Track 驱动，不由平台文本 TTS 驱动。如应用需要字幕或
诊断信息，请发送你自己的前后端明确理解的自定义事件。

使用 `await session.close()` 或退出客户端上下文关闭连接；上下文管理器还会停止
远端平台会话。

## 切视频

没有 `switch_video()`。session 打开后，建议先 `wait_for_scene_ready()`，再发送
`scene.switchVideo`。**事件名在前**，`request_id` 是关键字参数。不要按 Channel
SDK 的 `(request_id, event, data)` 去调。

```python
await session.send_custom_event(
    "scene.switchVideo",
    {
        "onceVideos": ["fist_bump"],  # resourceId 或 alias
        "loopVideos": ["01KTJNMD7NZJF4KMGCCFSTJN4X"],
        "mode": "HARD",  # HARD 硬切，GRACEFUL 软切（默认）
    },
)
```

| 字段 | 含义 |
|---|---|
| `onceVideos` | 按顺序各播一次，然后进入循环内容 |
| `loopVideos` | `onceVideos` 之后循环。编排分组非空时忽略 |
| `videoChoreographyGroups` | 分组抽片，每组随机一条 |
| `mode` | `GRACEFUL`（软切，默认）、`HARD`（硬切）。无法识别时按 `GRACEFUL` |

alias：3–32 位，字母开头，小写字母数字下划线，不能以下划线结尾。字段名必须是 camelCase。alias 需要 1.0.2 或更高。画面切换看 `SCENE_RESOURCE_TRANSITION`。`examples/basic_agent.py` 里这段调用是注释。

## 适用范围

本包仅面向 Platform RTC 后端 Agent，通过 LiveKit 音频 Track 传输 PCM，
通过 LiveKit Data Channel 传输结构化控制事件。其公开接口仅包含 v2 Platform
RTC Agent API，不包含旧版兼容别名。

## 更新记录

[CHANGELOG.zh-CN.md](./CHANGELOG.zh-CN.md)
