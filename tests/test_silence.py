from pathlib import Path

from kyenote.silence import analyse, is_silent, silence_pcm, sine_pcm, trim_silence, write_wav


def test_all_silent_wav_is_flagged(tmp_path: Path):
    pcm = silence_pcm(1.5)
    path = tmp_path / "silent.wav"
    write_wav(path, pcm)
    assert path.stat().st_size > 44
    result = analyse(pcm, enabled=True)
    assert result.silent is True
    assert is_silent(pcm) is True


def test_speech_with_pads_is_kept_and_trimmed():
    pcm = silence_pcm(0.8) + sine_pcm(0.6, amplitude=0.3) + silence_pcm(0.8)
    assert is_silent(pcm) is False
    result = trim_silence(pcm)
    assert result.silent is False
    # Leading/trailing silence mostly removed, a short pad remains.
    assert result.trimmed_ms > 1000
    assert result.speech_ms >= 600
    assert result.speech_ms < 1200
    # Disabled path never flags or trims.
    raw = analyse(pcm, enabled=False)
    assert raw.silent is False
    assert raw.pcm == pcm


def test_click_is_not_speech():
    # A 10 ms spike is not a take worth sending.
    pcm = silence_pcm(0.5) + sine_pcm(0.01, amplitude=0.9) + silence_pcm(0.5)
    result = trim_silence(pcm)
    assert result.silent is True
