"""Multimodal support — images, audio, voice interaction.

Usage:
    from src.multimodal.types import MultimodalMessage, ImageContent, AudioContent, Voice
    from src.multimodal.image_handler import load_image
    from src.multimodal.audio_handler import text_to_speech, speech_to_text
    from src.multimodal.content_builder import build_user_message, build_openai_message

    # Image understanding
    msg = build_user_message("What's in this image?", images=["photo.jpg"])
    openai_msg = build_openai_message(msg)

    # Text-to-Speech
    audio = await text_to_speech("Hello world!", voice=Voice.NOVA)
    save_audio(audio, "output.mp3")

    # Speech-to-Text
    text = await speech_to_text("recording.wav")
"""

from src.multimodal.types import (
    MultimodalMessage,
    ImageContent,
    TextContent,
    AudioContent,
    ImageDetail,
    Voice,
    AudioFormat,
)
from src.multimodal.image_handler import load_image, load_image_bytes, validate_image_file
from src.multimodal.audio_handler import (
    text_to_speech,
    speech_to_text,
    transcribe_file,
    save_audio,
)
from src.multimodal.content_builder import (
    build_user_message,
    build_openai_message,
    build_anthropic_message,
    build_chat_messages,
    quick_vision_message,
)
