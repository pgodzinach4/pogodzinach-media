"""Polish TTS (mc_speech, sherpa-onnx<2) with light energetic post-processing."""
import os, subprocess, wave, numpy as np, sherpa_onnx

MD = os.environ.get("TTS_MODEL", "/home/claude/tts/vits-piper-pl_PL-mc_speech-medium")
_tts = None

def _engine():
    global _tts
    if _tts is None:
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                    model=f"{MD}/pl_PL-mc_speech-medium.onnx", tokens=f"{MD}/tokens.txt",
                    data_dir=f"{MD}/espeak-ng-data", noise_scale=0.75, noise_scale_w=0.9,
                    length_scale=0.9),
                num_threads=2))
        _tts = sherpa_onnx.OfflineTts(cfg)
    return _tts

def say(text, out):
    """Synthesize text to a 44.1 kHz stereo wav at `out`; return duration in s."""
    a = _engine().generate(text, sid=0, speed=1.0)
    raw = out + ".raw.wav"
    s = np.clip(np.array(a.samples) * 32767, -32768, 32767).astype(np.int16)
    with wave.open(raw, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(a.sample_rate); w.writeframes(s.tobytes())
    sr = a.sample_rate
    af = (f"asetrate={int(sr*1.03)},aresample=44100,"
          "silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:stop_threshold=-45dB:stop_duration=0.25,"
          "equalizer=f=3000:t=q:w=1:g=3,equalizer=f=200:t=q:w=1:g=-2,"
          "acompressor=threshold=-18dB:ratio=3:attack=5:release=80,volume=1.6")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw, "-af", af, "-ac", "2", "-ar", "44100", out], check=True)
    os.remove(raw)
    with wave.open(out) as w:
        return w.getnframes() / w.getframerate()
