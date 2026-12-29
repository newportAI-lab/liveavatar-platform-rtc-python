"""Minimal Platform RTC agent with a developer-owned ASR/LLM/TTS pipeline.

This provider-free skeleton connects and consumes user audio, but intentionally
produces no avatar speech until you integrate real developer ASR/LLM/TTS.
"""

import asyncio
import os
from collections.abc import AsyncIterator

from liveavatar_rtc import AudioFrame, DISCONNECTED, PlatformRTCClient


async def developer_pipeline(
    input_audio: asyncio.Queue[AudioFrame],
) -> AsyncIterator[AudioFrame]:
    """Replace with ASR (16 kHz PCM) -> LLM -> TTS (24 kHz PCM)."""
    while True:
        await input_audio.get()
        # A real implementation yields mono PCM16 TTS frames, for example:
        # yield AudioFrame.from_pcm(tts_pcm, sample_rate=24000)
        if False:  # Keeps this no-provider example an async generator.
            yield AudioFrame.from_pcm(b"", sample_rate=24000)


# A response.state callback may receive unseen lower sequences.
# For the stream's own result, await stream.wait_terminal(timeout=30).
# Advance only when the result is FINISHED with reason COMPLETED.
async def main() -> None:
    # Optional per-session model (not enabled by default):
    # client = PlatformRTCClient(api_key=API_KEY, avatar_id=AVATAR_ID, renderer_profile="cartoon")
    # String values: normal forces ordinary human, pet selects animal, 4k selects 4K, cartoon selects cartoon.
    # Any other platform-supported model name can be passed unchanged; no SDK update needed.
    # None omits rendererProfile and follows existing platform rules.
    # Low-level equivalent: await api.start_session(AVATAR_ID, renderer_profile="cartoon")
    print(
        "WARNING: provider-free demo consumes user audio but produces no avatar "
        "speech; integrate developer ASR/LLM/TTS to enable responses."
    )
    client = PlatformRTCClient(
        api_key=os.environ["LIVEAVATAR_API_KEY"],
        avatar_id=os.environ["LIVEAVATAR_AVATAR_ID"],
        input_sample_rate=16000,
        output_sample_rate=24000,
        base_url=os.environ.get("LIVEAVATAR_BASE_URL"),
    )

    # Stage 1: connect the backend agent to the Platform RTC room.
    async with client as session:
        # Send only this user credential and SFU URL to your frontend. Never
        # expose the API key or the agent credential.
        print(f"frontend connection: {session.frontend_connection}")
        pipeline_input: asyncio.Queue[AudioFrame] = asyncio.Queue()
        disconnected = asyncio.Event()

        @session.on("user_audio_frame")
        async def on_user_audio(frame: AudioFrame) -> None:
            # Input is mono PCM16 resampled to 16 kHz for developer ASR/Omni.
            await pipeline_input.put(frame)

        @session.on("interrupted")
        async def on_interrupted(request_id: str | None) -> None:
            # Also cancel your current LLM/TTS generation for this turn.
            print(f"interrupted: {request_id}")

        @session.on(DISCONNECTED)
        async def on_disconnected(reason: str) -> None:
            print(f"disconnected: {reason}")
            disconnected.set()

        # Stage 2: wait for the frontend user to join the same room.
        await session.wait_for_user(timeout=30)
        # Stage 3: wait until the avatar scene can render streamed audio.
        await session.wait_for_scene_ready(timeout=30)

        # The SDK validates mono PCM16 and the negotiated output sample rate,
        # then LiveKit owns real-time buffering and Opus encoding.
        output_task = asyncio.create_task(
            session.publish_audio_stream(developer_pipeline(pipeline_input))
        )
        try:
            await disconnected.wait()
        finally:
            output_task.cancel()
            await asyncio.gather(output_task, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(main())

# Call examples. Nothing below runs.
#
# client = PlatformRTCClient(
#     api_key=os.environ["LIVEAVATAR_API_KEY"],
#     avatar_id=os.environ["LIVEAVATAR_AVATAR_ID"],
#     base_url=os.environ.get("LIVEAVATAR_BASE_URL"),
#     input_sample_rate=16000,
#     output_sample_rate=24000,
#     sandbox=False,
#     external_audio_config={"sampleRate": 48000, "channels": 2},
# )
# Omit external_audio_config to follow the session voice format.
# A non-zero sampleRate must be 16000, 24000, 44100, or 48000. channels is 1 or 2.
# async with client as session:
#     session.frontend_connection  # user token and SFU URL only
#     session.is_agent_connected
#     session.is_user_joined
#     session.is_user_audio_subscribed
#     session.is_scene_ready
#     session.is_closing
#     session.is_closed
#     @session.on("user_audio_frame")
#     async def on_user_audio(frame): ...
#     @session.on("interrupted")
#     async def on_interrupted(request_id): ...
#     @session.on("disconnected")
#     async def on_disconnected(reason): ...
#     await session.wait_for_user(timeout=30)
#     await session.wait_for_user_audio(timeout=30)
#     await session.wait_for_scene_ready(timeout=30)
#     await session.publish_audio(AudioFrame.from_pcm(voice_pcm, sample_rate=24000))
#     await session.publish_audio_stream(tts_frames())  # this drives lip sync
#     await session.send_voice_start(request_id)
#     await session.send_asr_partial(request_id, "partial", seq=1)
#     await session.send_voice_finish(request_id)
#     await session.send_asr_final(request_id, "final text")
#     # Correlated platform feedback via the existing public error handler:
#     from liveavatar_rtc import DataChannelEvent, SCENE_RESOURCE_TRANSITION
#     @session.on("error")
#     async def on_error(event: Exception | DataChannelEvent) -> None:
#         if isinstance(event, Exception):
#             print("Local SDK error:", event)
#             return
#         code = event.data.get("code")  # Missing code/message/request_id remain None.
#         if code == "SWITCH_VIDEO_PARTIAL_SUCCESS":
#             print("Some targets accepted:", event.request_id)
#         elif code == "SWITCH_VIDEO_RESULT_UNKNOWN":
#             print("Acceptance unknown:", event.request_id)
#         else:
#             print("Platform error:", code, event.request_id, event.data.get("message"))
#         # request_id is wire field requestId. Branch on code, never message.
#         # Do not automatically retry the whole request for partial/unknown results.
#     @session.on(SCENE_RESOURCE_TRANSITION)
#     async def on_resource_transition(event: DataChannelEvent) -> None:
#         # Total duration of the next complete resource, not remaining playback time.
#         # Positive signed int64 milliseconds (1 to 9223372036854775807).
#         # Unknown: no nextDurationMs key; .get() returns None.
#         next_duration_ms = event.data.get("nextDurationMs")
#         print("Resource transition:", event.data["previousResourceId"],
#               event.data["nextResourceId"], "nextDurationMs=",
#               next_duration_ms if next_duration_ms is not None else "unknown")
#         # Acceptance feedback is separate from this actual playback transition.
#         # The return value cannot acknowledge, cancel, or delay the switch.
#     # This send is independent of the callbacks above; no error-handler retries.
#     await session.send_custom_event("scene.switchVideo", {
#         "onceVideos": ["fist_bump"],  # resourceId or alias
#         "loopVideos": ["01KTJNMD7NZJF4KMGCCFSTJN4X"],
#         "mode": "HARD",  # HARD immediate, GRACEFUL wait (default)
#     }, request_id=request_id)  # Reuse this ID to correlate platform feedback.
#     pcm = b"\x00" * 38400  # 200 ms, 48000 Hz, stereo, 16-bit
#     The PCM rate and channel count must match external_audio_config when set.
#     If it is omitted, match the session TTS audio format.
#     RTC base64-encodes the frame, so keep the PCM at or below 48000 bytes.
#     Send the next packet before the previous audio finishes playing.
#     The first packet may be longer than later packets, but not over that limit.
#     await session.publish_external_audio(pcm)
#     await session.publish_external_audio(pcm, timestamp_us=0)
#     Platform TTS song. This is the voice turn, not accompaniment.
#     song_pcm is 24000 Hz, mono, 16-bit raw PCM. Do not add a WebSocket frame header.
#     The SDK does not resample.
#     song = AudioFrame.from_pcm(song_pcm, 24000)
#     async def song_frames():
#         yield song
#     await session.send_external_playback(request_id, response_id, song_frames())
#     Sends response.audio.start and response.audio.finish with data.purpose=external.
#     interrupt adds the string parameter interrupt_scope.
#     await session.interrupt()  # VOICE_ONLY: stop voice and cancel the local voice stream
#     await session.interrupt(interrupt_scope="VOICE_ONLY")
#     await session.interrupt(interrupt_scope="BGM_ONLY")  # external audio only; local voice keeps running
#     await session.interrupt(interrupt_scope="VOICE_AND_ACCOMPANIMENT")
#     The value is sent as data.interruptScope on control.interrupt.
#     await session.close()
# await client.disconnect()
