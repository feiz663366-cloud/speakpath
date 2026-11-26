import base64
import json
from collections import OrderedDict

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
    """把英文文本合成 MP3，返回 base64。

    音源优先级：
    1. **Edge TTS（默认）** —— 微软 Edge 的在线神经语音，免费、无需 Key，
       音质接近真人；用 **英式口音**（en-GB-*），因为雅思口语考官就是英音。
       浏览器自带的 speechSynthesis 是逐词拼接的机械音，用户一听就知道是假的，
       用它读题会直接毁掉「模拟考场」的可信度，所以只在网络全挂时才降级。
    2. 腾讯云 TTS（配了密钥时的备选）。
    """
    if not text or not text.strip():
        raise ValueError("缺少要朗读的文本")
    if len(text) > 1200:
        raise ValueError("单次语音播报文本过长，请缩短后重试。")

    cached = _cache_get(text, level)
    if cached:
        return cached

    try:
        audio = _edge_synthesize(text, level)
    except Exception as edge_error:  # noqa: BLE001
        # Edge 走不通（断网、被墙、微软接口抖动）才去试腾讯云，两家都挂就明确报错，
        # 不返回静音音频——用户听到「有声音但没内容」比直接失败更难排查。
        if settings.tencent_secret_id and settings.tencent_secret_key:
            audio = _tencent_synthesize(text, level)
        else:
            raise RuntimeError(
                f"语音合成失败：{edge_error}. "
                "请检查服务器能否访问外网；或在 .env 配置腾讯云 TTS 作为备选。"
            ) from edge_error

    _cache_put(text, level, audio)
    return audio


# Edge TTS 合成一次要 1–3 秒，而题目文本会反复朗读（重听、回放、同一道题多次练习）。
# 缓存后重听是 0 延迟，也省掉重复的外网请求。
_TTS_CACHE: "OrderedDict[tuple[str, str], str]" = OrderedDict()
_TTS_CACHE_MAX = 128


def _cache_get(text: str, level: str) -> str | None:
    key = (text, level)
    if key in _TTS_CACHE:
        _TTS_CACHE.move_to_end(key)
        return _TTS_CACHE[key]
    return None


def _cache_put(text: str, level: str, audio: str) -> None:
    _TTS_CACHE[(text, level)] = audio
    _TTS_CACHE.move_to_end((text, level))
    while len(_TTS_CACHE) > _TTS_CACHE_MAX:
        _TTS_CACHE.popitem(last=False)


# 雅思口语考官是英式口音，所以默认英音而不是美音。
# 同一套题里男女声随机切换会让人以为换了考官，因此固定一个音色。
EDGE_TTS_VOICE = "en-GB-RyanNeural"
# 语速按难度档调：初级听得清比听得好听重要
EDGE_TTS_RATE = {
    "beginner": "-14%",
    "elementary": "-8%",
    "intermediate": "+0%",
    "advanced": "+6%",
}


def _edge_synthesize(text: str, level: str) -> str:
    import asyncio

    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError("缺少 edge-tts，请执行 pip install -r requirements.txt") from exc

    rate = EDGE_TTS_RATE.get(level, "-10%")

    async def _run() -> bytes:
        communicate = edge_tts.Communicate(text, EDGE_TTS_VOICE, rate=rate)
        buffer = bytearray()
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                buffer.extend(chunk["data"])
        return bytes(buffer)

    # edge-tts 自身没有超时控制，外网抖动时可能挂很久，这里硬性截断
    audio = asyncio.run(asyncio.wait_for(_run(), timeout=25))
    if not audio:
        raise RuntimeError("Edge TTS 没有返回音频")
    return base64.b64encode(audio).decode("ascii")


def _tencent_synthesize(text: str, level: str) -> str:
    """腾讯云 TTS（备选）。需要 .env 配置 TENCENT_SECRET_ID / KEY。"""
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
