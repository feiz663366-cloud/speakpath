import base64
import json
from app.core.config import settings


def transcribe_english_audio(audio_bytes: bytes, audio_format: str = "mp3") -> str:
    """Transcribe a short English clip with Tencent Cloud SentenceRecognition.

    Tencent Cloud's SentenceRecognition endpoint supports clips up to 60 seconds
    and 3 MB. Credentials are server-side only. See docs in docs/VOICE_SETUP.md.
    """
    if not (settings.tencent_secret_id and settings.tencent_secret_key):
        raise RuntimeError("尚未配置腾讯云语音识别凭证。请查看 docs/VOICE_SETUP.md。")
    if len(audio_bytes) > 2_200_000:
        raise ValueError("录音文件过大，请缩短录音后重试。")
    try:
        from tencentcloud.common import credential
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.common.profile.http_profile import HttpProfile
        from tencentcloud.asr.v20190614 import asr_client, models
    except ImportError as exc:
        raise RuntimeError("缺少腾讯云 ASR SDK，请在 backend 目录执行 pip install -r requirements.txt。") from exc

    cred = credential.Credential(settings.tencent_secret_id, settings.tencent_secret_key)
    http_profile = HttpProfile()
    http_profile.endpoint = "asr.tencentcloudapi.com"
    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile
    client = asr_client.AsrClient(cred, settings.tencent_region, client_profile)

    request = models.SentenceRecognitionRequest()
    params = {
        "ProjectId": 0,
        "SubServiceType": 2,
        "EngSerViceType": "16k_en",
        "SourceType": 1,
        "VoiceFormat": audio_format.lower(),
        "Data": base64.b64encode(audio_bytes).decode("ascii"),
        "DataLen": len(audio_bytes),
        "UsrAudioKey": "yanlian-english-practice",
    }
    request.from_json_string(json.dumps(params))
    response = client.SentenceRecognition(request)
    result = getattr(response, "Result", "") or ""
    if not result.strip():
        raise RuntimeError("没有识别到清晰的英语语音，请靠近麦克风再试一次。")
    return result.strip()


def synthesize_english_audio(text: str, level: str = "beginner") -> str:
    """Return Tencent TTS MP3 audio as base64. Secret credentials stay server-side."""
    if not (settings.tencent_secret_id and settings.tencent_secret_key):
        raise RuntimeError("尚未配置腾讯云语音服务凭证。请查看 docs/VOICE_SETUP.md。")
    if len(text) > 450:
        raise ValueError("单次语音播报文本过长，请缩短后重试。")
    try:
        from tencentcloud.common import credential
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.common.profile.http_profile import HttpProfile
        from tencentcloud.tts.v20190823 import tts_client, models
    except ImportError as exc:
        raise RuntimeError("缺少腾讯云 TTS SDK，请在 backend 目录执行 pip install -r requirements.txt。") from exc

    cred = credential.Credential(settings.tencent_secret_id, settings.tencent_secret_key)
    http_profile = HttpProfile()
    http_profile.endpoint = "tts.tencentcloudapi.com"
    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile
    client = tts_client.TtsClient(cred, settings.tencent_region, client_profile)

    speed = {"beginner": -1, "elementary": -0.5, "intermediate": 0, "advanced": 0.3}.get(level, -1)
    request = models.TextToVoiceRequest()
    params = {
        "Text": text,
        "SessionId": __import__("uuid").uuid4().hex,
        "Volume": 0,
        "Speed": speed,
        "ProjectId": 0,
        "ModelType": 1,
        "VoiceType": settings.tencent_tts_voice_type,
        "PrimaryLanguage": 2,
        "SampleRate": 24000,
        "Codec": "mp3",
        "EnableSubtitle": False,
    }
    request.from_json_string(json.dumps(params))
    response = client.TextToVoice(request)
    audio = getattr(response, "Audio", "") or ""
    if not audio:
        raise RuntimeError("语音合成没有返回音频，请稍后重试。")
    return audio
