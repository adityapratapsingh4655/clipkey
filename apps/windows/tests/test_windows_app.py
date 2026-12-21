import subprocess
from pathlib import Path
import tempfile

import pytest

from clipkey.auth_store import StoredSession, clear_session, load_session, save_session
from clipkey.clipboard_sender import set_clipboard_files, set_clipboard_text
from clipkey.keyboard_hook import WordBufferTracker
from clipkey.local_vault import CachedClip, LocalVault
from clipkey.media_processor import get_ffmpeg_path, trim_video_to_mp4, validate_trim_window


def test_validate_trim_window_enforces_10s_max():
    assert validate_trim_window(0.0, 10.0) == 10.0
    assert validate_trim_window(2.5, 7.5) == 5.0
    with pytest.raises(ValueError, match="10 seconds"):
        validate_trim_window(0.0, 10.5)
    with pytest.raises(ValueError, match="greater than"):
        validate_trim_window(5.0, 5.0)
    with pytest.raises(ValueError, match="negative"):
        validate_trim_window(-1.0, 3.0)


def test_word_buffer_tracker_auto_and_prefix():
    auto = WordBufferTracker(trigger_mode="auto")
    assert auto.handle_char("b") == "b"
    assert auto.handle_char("r") == "br"
    assert auto.handle_char("\b") == "b"
    assert auto.handle_char(" ") == ""

    pref = WordBufferTracker(trigger_mode="prefix", trigger_prefix=";")
    assert pref.handle_char("h") == ""
    pref.reset()
    assert pref.handle_char(";") == ""
    assert pref.handle_char("h") == "h"
    assert pref.handle_char("i") == "hi"


def test_dpapi_session_round_trip(tmp_path: Path):
    sess_file = tmp_path / "session.dat"
    sess = StoredSession(
        access_token="tok_access",
        refresh_token="tok_refresh",
        user_id="user-123",
        username="aditya_meme",
        remember_me=True,
    )
    save_session(sess, sess_file)
    loaded = load_session(sess_file)
    assert loaded is not None
    assert loaded.username == "aditya_meme"
    assert loaded.refresh_token == "tok_refresh"

    clear_session(sess_file)
    assert load_session(sess_file) is None


def test_local_vault_keyword_search(tmp_path: Path):
    vault = LocalVault(tmp_path / "vault.db")
    vault.replace_all(
        [
            CachedClip(
                id="1",
                title="Confused Cat",
                media_type="video",
                storage_path="u/1.mp4",
                thumbnail_path="u/1.jpg",
                text_content=None,
                mime_type="video/mp4",
                duration_ms=4200,
                has_audio=True,
                local_media_path=None,
                local_thumb_path=None,
                keywords=["bruh", "cat"],
            ),
            CachedClip(
                id="2",
                title="Shrug",
                media_type="text",
                storage_path=None,
                thumbnail_path=None,
                text_content="¯\\_(ツ)_/¯",
                mime_type="text/plain",
                duration_ms=None,
                has_audio=False,
                local_media_path=None,
                local_thumb_path=None,
                keywords=["shrug"],
            ),
        ]
    )
    res = vault.search_keyword("br")
    assert len(res) == 1
    assert res[0].title == "Confused Cat"
    assert res[0].has_audio is True


def test_ffmpeg_trim_preserves_audio(tmp_path: Path):
    ffmpeg = get_ffmpeg_path()
    src = tmp_path / "src_15s.mp4"
    # Generate a synthetic 15-second video with a 440Hz audio tone
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=15",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=15",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src),
        ],
        check=True,
        capture_output=True,
    )
    out_mp4 = tmp_path / "trimmed_6s.mp4"
    out_thumb = tmp_path / "thumb.jpg"
    probe = trim_video_to_mp4(src, 2.0, 8.0, out_mp4, out_thumb)
    assert out_mp4.exists()
    assert out_thumb.exists()
    assert 5.5 <= probe.duration_sec <= 6.5
    assert probe.has_audio is True


def test_windows_clipboard_text_and_hdrop(tmp_path: Path):
    import win32clipboard
    import win32con

    set_clipboard_text("clipkey_hello")
    win32clipboard.OpenClipboard()
    try:
        assert win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) == "clipkey_hello"
    finally:
        win32clipboard.CloseClipboard()

    sample_file = tmp_path / "sample.mp4"
    sample_file.write_bytes(b"ftypmp42")
    set_clipboard_files([sample_file])
    win32clipboard.OpenClipboard()
    try:
        dropped = win32clipboard.GetClipboardData(win32con.CF_HDROP)
        assert str(sample_file.resolve()) in dropped
    finally:
        win32clipboard.CloseClipboard()
