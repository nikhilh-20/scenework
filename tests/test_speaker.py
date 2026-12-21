import io
import os
import signal
import subprocess
import sys
import time

import pytest

from scenework import config, speaker, storage
from scenework.errors import BookError

DANGEROUS_TEXT = "Hello; rm -rf / $(whoami) `id` | cat > x"


class FakeStdin:
    def __init__(self):
        self.written, self.closed = b"", False

    def write(self, data):
        self.written += data

    def close(self):
        self.closed = True


class FakePopen:
    """Records how the speaker process was started, instead of starting it."""
    calls = []

    def __init__(self, command, **kwargs):
        self.command, self.kwargs, self.stdin, self.pid = command, kwargs, FakeStdin(), 4242
        FakePopen.calls.append(self)


@pytest.fixture
def popen(monkeypatch):
    FakePopen.calls = []
    monkeypatch.setattr(speaker.subprocess, "Popen", FakePopen)
    return FakePopen


@pytest.fixture
def voices(data_dir):
    storage.voices_dir(data_dir).mkdir(parents=True)
    return storage.voices_dir(data_dir)


# --- finding the players ---------------------------------------------------------------------------------

def test_every_player_on_the_path_is_found_in_the_config_order(monkeypatch):
    present = {"paplay": "/usr/bin/paplay", "aplay": "/usr/bin/aplay"}
    monkeypatch.setattr(speaker.shutil, "which", lambda name: present.get(name))
    assert speaker.find_players() == ["/usr/bin/paplay", "/usr/bin/aplay"]


def test_the_players_are_asked_for_in_the_order_of_the_config(monkeypatch):
    asked = []
    monkeypatch.setattr(speaker.shutil, "which", lambda name: asked.append(name))
    assert speaker.find_players() == []
    assert tuple(asked) == config.AUDIO_PLAYERS


def test_the_config_order_puts_pw_play_last():
    assert config.AUDIO_PLAYERS == ("paplay", "aplay", "pw-play")


def test_all_players_present_are_all_returned_in_order(monkeypatch):
    monkeypatch.setattr(speaker.shutil, "which", lambda name: "/bin/" + name)
    assert speaker.find_players() == ["/bin/" + name for name in config.AUDIO_PLAYERS]


# --- starting the speaker --------------------------------------------------------------------------------

def test_the_speaker_gets_an_argument_list_without_a_shell_and_the_text_only_on_stdin(data_dir, popen):
    speaker.start_speaking(data_dir, DANGEROUS_TEXT)
    [call] = popen.calls
    assert call.command == [sys.executable, "-m", "scenework.speaker", str(data_dir)]
    assert isinstance(call.command, list) and call.kwargs["shell"] is False
    assert call.kwargs["start_new_session"] is True
    assert call.kwargs["stdin"] == subprocess.PIPE
    assert call.kwargs["stdout"] == subprocess.DEVNULL and call.kwargs["stderr"] == subprocess.DEVNULL
    assert call.stdin.written == DANGEROUS_TEXT.encode("utf-8") and call.stdin.closed
    assert not any("rm -rf" in word or "whoami" in word for word in call.command)


def test_non_ascii_text_is_sent_as_utf8(data_dir, popen):
    speaker.start_speaking(data_dir, "Caf\u00e9, d'accord?")
    assert popen.calls[0].stdin.written == "Caf\u00e9, d'accord?".encode("utf-8")


def test_starting_first_stops_the_speech_that_is_playing(data_dir, popen, monkeypatch):
    order = []
    monkeypatch.setattr(speaker, "stop_speaking", lambda d: order.append("stop"))
    monkeypatch.setattr(speaker.subprocess, "Popen", lambda *a, **k: order.append("start") or FakePopen(*a, **k))
    speaker.start_speaking(data_dir, "hello")
    assert order == ["stop", "start"]


def test_stdin_is_closed_even_if_the_write_fails(data_dir, popen, monkeypatch):
    def broken(self, data):
        raise BrokenPipeError

    monkeypatch.setattr(FakeStdin, "write", broken)
    with pytest.raises(BrokenPipeError):
        speaker.start_speaking(data_dir, "hello")
    assert popen.calls[0].stdin.closed


# --- stopping the speaker --------------------------------------------------------------------------------

def write_pid(data_dir, text):
    storage.voices_dir(data_dir).mkdir(parents=True, exist_ok=True)
    storage.speaker_pid_path(data_dir).write_text(text)


def test_stopping_with_no_pid_file_does_nothing(data_dir, monkeypatch):
    killed = []
    monkeypatch.setattr(speaker.os, "killpg", lambda *a: killed.append(a))
    assert speaker.stop_speaking(data_dir) is False and killed == []


@pytest.mark.parametrize("content", ["", "abc", "-5", "0", "1", "12.5"])
def test_an_unusable_pid_file_is_removed_and_nothing_is_signalled(data_dir, monkeypatch, content):
    write_pid(data_dir, content)
    killed = []
    monkeypatch.setattr(speaker.os, "killpg", lambda *a: killed.append(a))
    assert speaker.stop_speaking(data_dir) is False
    assert killed == [] and not storage.speaker_pid_path(data_dir).exists()


def test_a_pid_that_is_not_running_is_removed_without_a_signal(data_dir, monkeypatch):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    write_pid(data_dir, str(dead.pid))
    killed = []
    monkeypatch.setattr(speaker.os, "killpg", lambda *a: killed.append(a))
    assert speaker.stop_speaking(data_dir) is False
    assert killed == [] and not storage.speaker_pid_path(data_dir).exists()


def test_a_process_that_is_not_the_speaker_is_not_signalled(data_dir):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        write_pid(data_dir, str(other.pid))
        assert speaker.stop_speaking(data_dir) is False
        assert other.poll() is None and not storage.speaker_pid_path(data_dir).exists()
    finally:
        other.kill()
        other.wait()


def test_the_speaker_process_group_is_signalled_with_sigterm(data_dir, monkeypatch):
    write_pid(data_dir, "4321")
    killed = []
    monkeypatch.setattr(speaker, "_is_speaker_process", lambda pid: True)
    monkeypatch.setattr(speaker.os, "killpg", lambda *a: killed.append(a))
    assert speaker.stop_speaking(data_dir) is True
    assert killed == [(4321, signal.SIGTERM)] and not storage.speaker_pid_path(data_dir).exists()


def test_a_speaker_that_ended_just_before_the_signal_is_handled(data_dir, monkeypatch):
    write_pid(data_dir, "4321")

    def gone(pid, sig):
        raise ProcessLookupError

    monkeypatch.setattr(speaker, "_is_speaker_process", lambda pid: True)
    monkeypatch.setattr(speaker.os, "killpg", gone)
    assert speaker.stop_speaking(data_dir) is False
    assert not storage.speaker_pid_path(data_dir).exists()


def test_a_real_speaker_process_and_its_child_are_ended(data_dir, tmp_path):
    """A process whose command line names the speaker module, with a child in its group, is really stopped."""
    child_pid_file = tmp_path / "child.pid"
    script = ("import subprocess,sys,time; "
              "c = subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
              f"open({str(child_pid_file)!r},'w').write(str(c.pid)); time.sleep(60)")
    process = subprocess.Popen([sys.executable, "-c", script, "scenework.speaker"], start_new_session=True)
    try:
        for _ in range(100):
            if child_pid_file.exists() and child_pid_file.read_text():
                break
            time.sleep(0.05)
        child_pid = int(child_pid_file.read_text())
        write_pid(data_dir, str(process.pid))
        assert speaker.stop_speaking(data_dir) is True
        assert process.wait(timeout=5) == -signal.SIGTERM
        for _ in range(100):                  # the child is not this test's child, so it is checked by pid
            if not process_is_running(child_pid):
                break
            time.sleep(0.05)
        assert not process_is_running(child_pid)
        assert not storage.speaker_pid_path(data_dir).exists()
    finally:
        # Whatever happened above, nothing of the group is left running.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def process_is_running(pid):
    """True if the process exists and is not a zombie waiting to be collected."""
    try:
        state = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):      # the process ended before or while the file was read
        return False
    return state != "Z"


def test_a_stop_right_after_a_start_finds_and_signals_the_new_speaker(data_dir, monkeypatch):
    """The pid file is written by the starter, so it exists before the speaker has run any code."""
    killed = []
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "scenework.speaker"],
                               start_new_session=True)
    try:
        monkeypatch.setattr(speaker.subprocess, "Popen", lambda command, **kwargs: FakeStarted(process.pid))
        speaker.start_speaking(data_dir, "Hello")
        assert storage.speaker_pid_path(data_dir).read_text() == str(process.pid)
        monkeypatch.setattr(speaker.os, "killpg", lambda pid, sig: killed.append((pid, sig)))
        assert speaker.stop_speaking(data_dir) is True
        assert killed == [(process.pid, signal.SIGTERM)] and not storage.speaker_pid_path(data_dir).exists()
    finally:
        process.kill()
        process.wait()


class FakeStarted:
    """A started process as Popen returns it, with the pid of a real stand-in process."""
    def __init__(self, pid):
        self.pid, self.stdin = pid, FakeStdin()


def test_the_pid_file_is_written_in_one_step(data_dir, monkeypatch):
    """A reader that looks while the file is written never sees it empty: the write goes through a temporary file."""
    seen = []
    real_replace = os.replace

    def replace(source, target):
        seen.append((str(source).endswith(".tmp"), os.path.basename(target)))
        return real_replace(source, target)

    monkeypatch.setattr(os, "replace", replace)
    speaker._write_pid_file(data_dir, 4321)
    assert seen == [(True, config.SPEAKER_PID_FILE_NAME)]
    assert storage.speaker_pid_path(data_dir).read_text() == "4321"


def test_the_pid_is_written_even_when_the_text_write_fails(data_dir, popen, monkeypatch):
    monkeypatch.setattr(FakeStdin, "write", lambda self, data: (_ for _ in ()).throw(BrokenPipeError()))
    with pytest.raises(BrokenPipeError):
        speaker.start_speaking(data_dir, "Hello")
    assert storage.speaker_pid_path(data_dir).read_text() == "4242"


def test_is_speaker_process_reads_the_command_line(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROC_CMDLINE_PATH_FORMAT", str(tmp_path / "cmdline{pid}"), raising=True)
    (tmp_path / "cmdline7").write_bytes(b"/py\0-m\0scenework.speaker\0/data\0")
    (tmp_path / "cmdline8").write_bytes(b"/py\0-m\0something.else\0scenework.speaker.extra\0")
    assert speaker._is_speaker_process(7) is True
    assert speaker._is_speaker_process(8) is False
    assert speaker._is_speaker_process(9) is False       # no such file: the process is gone


# --- the speaker process ---------------------------------------------------------------------------------

@pytest.fixture
def stubs(monkeypatch):
    """Replace synthesis and playback; the lists record what they were given."""
    done = {"synth": [], "play": []}
    monkeypatch.setattr(speaker, "find_players", lambda: ["/usr/bin/paplay", "/usr/bin/aplay"])

    def synth(data_dir, text, wav_path):
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        wav_path.write_bytes(b"RIFF")
        done["synth"].append((text, wav_path))

    monkeypatch.setattr(speaker, "_synthesize", synth)
    monkeypatch.setattr(speaker, "_play", lambda players, wav: done["play"].append((players, wav)))
    return done


def test_the_speaker_synthesises_plays_and_cleans_up(data_dir, stubs):
    write_pid(data_dir, str(os.getpid()))
    assert speaker.speak(data_dir, "Hello there.") == config.SPEAKER_EXIT_OK
    wav = storage.speech_wav_path(data_dir)
    assert stubs["synth"] == [("Hello there.", wav)] and stubs["play"] == [(["/usr/bin/paplay", "/usr/bin/aplay"], wav)]
    assert not wav.exists() and not storage.speaker_pid_path(data_dir).exists()


def test_a_synthesis_error_is_logged_and_the_pid_file_is_still_removed(data_dir, stubs, monkeypatch):
    from scenework import debuglog
    debuglog.setup(data_dir)
    write_pid(data_dir, str(os.getpid()))

    def broken(*args):
        raise RuntimeError("secret engine detail")

    monkeypatch.setattr(speaker, "_synthesize", broken)
    assert speaker.speak(data_dir, "Hello") == config.SPEAKER_EXIT_FAILED
    assert stubs["play"] == [] and not storage.speaker_pid_path(data_dir).exists()
    assert "secret engine detail" in storage.log_path(data_dir).read_text()


def test_a_playback_error_removes_the_pid_file_and_the_sound_file(data_dir, stubs, monkeypatch):
    write_pid(data_dir, str(os.getpid()))
    def broken(players, wav):
        raise OSError("no sound card")

    monkeypatch.setattr(speaker, "_play", broken)
    assert speaker.speak(data_dir, "Hello") == config.SPEAKER_EXIT_FAILED
    assert not storage.speaker_pid_path(data_dir).exists() and not storage.speech_wav_path(data_dir).exists()


def test_no_player_is_a_logged_failure(data_dir, stubs, monkeypatch):
    write_pid(data_dir, str(os.getpid()))
    monkeypatch.setattr(speaker, "find_players", lambda: [])
    assert speaker.speak(data_dir, "Hello") == config.SPEAKER_EXIT_FAILED
    assert stubs["synth"] == [] and not storage.speaker_pid_path(data_dir).exists()


@pytest.mark.parametrize("text", ["", "  \n "])
def test_empty_text_is_not_spoken(data_dir, stubs, text):
    assert speaker.speak(data_dir, text) == config.SPEAKER_EXIT_FAILED
    assert stubs["synth"] == [] and stubs["play"] == []


def test_a_speaker_keeps_a_newer_speakers_pid_file(data_dir, stubs, monkeypatch):
    def replaced(players, wav):
        storage.speaker_pid_path(data_dir).write_text("99999")      # a newer speaker took over

    monkeypatch.setattr(speaker, "_play", replaced)
    speaker.speak(data_dir, "Hello")
    assert storage.speaker_pid_path(data_dir).read_text() == "99999"


def fake_players(monkeypatch, results):
    """Replace subprocess.run: each call returns the next (exit code, stderr bytes). Returns the list of calls."""
    calls = []
    queue = list(results)

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        code, error = queue.pop(0)
        return subprocess.CompletedProcess(command, code, stdout=None, stderr=error)

    monkeypatch.setattr(speaker.subprocess, "run", fake_run)
    return calls


def test_a_player_is_started_from_an_argument_list_with_only_fixed_paths(tmp_path, monkeypatch):
    calls = fake_players(monkeypatch, [(0, b"")])
    speaker._play(["/usr/bin/paplay"], tmp_path / "speech.wav")
    [(command, kwargs)] = calls
    assert command == ["/usr/bin/paplay", str(tmp_path / "speech.wav")]
    assert kwargs["shell"] is False and kwargs["stderr"] == subprocess.PIPE and kwargs["stdout"] == subprocess.DEVNULL


def test_when_the_first_player_fails_the_second_is_run(tmp_path, monkeypatch):
    calls = fake_players(monkeypatch, [(1, b"cannot connect"), (0, b"")])
    speaker._play(["/usr/bin/paplay", "/usr/bin/aplay"], tmp_path / "s.wav")
    assert [command[0] for command, _ in calls] == ["/usr/bin/paplay", "/usr/bin/aplay"]
    assert all(command[1:] == [str(tmp_path / "s.wav")] for command, _ in calls)


def test_when_the_first_player_works_the_second_is_not_run(tmp_path, monkeypatch):
    calls = fake_players(monkeypatch, [(0, b""), (0, b"")])
    speaker._play(["/usr/bin/paplay", "/usr/bin/aplay"], tmp_path / "s.wav")
    assert len(calls) == 1


@pytest.mark.parametrize("code", [-signal.SIGTERM, -signal.SIGKILL, -1])
def test_a_player_ended_by_a_signal_does_not_fall_back(tmp_path, monkeypatch, code):
    calls = fake_players(monkeypatch, [(code, b""), (0, b"")])
    speaker._play(["/usr/bin/paplay", "/usr/bin/aplay"], tmp_path / "s.wav")
    assert len(calls) == 1


def test_when_every_player_fails_an_error_is_raised_for_the_speaker_to_log(tmp_path, monkeypatch):
    calls = fake_players(monkeypatch, [(1, b"one"), (2, b"two"), (3, b"three")])
    with pytest.raises(BookError, match="No audio player could play"):
        speaker._play(["/a", "/b", "/c"], tmp_path / "s.wav")
    assert len(calls) == 3


def test_the_error_output_and_exit_code_of_a_failed_player_are_logged(data_dir, tmp_path, monkeypatch):
    from scenework import debuglog
    debuglog.setup(data_dir)
    fake_players(monkeypatch, [(1, b"Connection refused by the sound server"), (0, b"")])
    speaker._play(["/usr/bin/paplay", "/usr/bin/aplay"], tmp_path / "s.wav")
    log = storage.log_path(data_dir).read_text()
    assert "/usr/bin/paplay failed with code 1" in log and "Connection refused by the sound server" in log


def test_only_the_end_of_a_long_error_output_is_logged(tmp_path, monkeypatch):
    fake_players(monkeypatch, [(1, b"x" * (config.PLAYER_STDERR_LOG_CHARS * 6) + b"THE END")])
    calls = []
    real = speaker._run_player
    monkeypatch.setattr(speaker, "_run_player", lambda p, w: calls.append(real(p, w)) or calls[-1])
    with pytest.raises(BookError):
        speaker._play(["/a"], tmp_path / "s.wav")
    [(code, tail)] = calls
    assert len(tail) == config.PLAYER_STDERR_LOG_CHARS and tail.endswith("THE END")


def test_error_output_that_is_not_utf8_is_logged_without_failing(tmp_path, monkeypatch):
    fake_players(monkeypatch, [(1, b"\xff\xfe broken"), (0, b"")])
    speaker._play(["/a", "/b"], tmp_path / "s.wav")


def test_a_failure_of_every_player_is_a_logged_failure_of_the_speaker_and_nothing_escapes(data_dir, monkeypatch):
    from scenework import debuglog
    debuglog.setup(data_dir)
    monkeypatch.setattr(speaker, "find_players", lambda: ["/a", "/b"])
    monkeypatch.setattr(speaker, "_synthesize", lambda d, t, w: w.parent.mkdir(parents=True, exist_ok=True) or w.write_bytes(b"x"))
    fake_players(monkeypatch, [(1, b"first broke"), (1, b"second broke")])
    assert speaker.speak(data_dir, "Hello") == config.SPEAKER_EXIT_FAILED
    log = storage.log_path(data_dir).read_text()
    assert "first broke" in log and "second broke" in log and "No audio player could play" in log
    assert not storage.speech_wav_path(data_dir).exists()


def test_a_missing_voice_model_is_an_error_before_piper_is_used(data_dir):
    with pytest.raises(BookError, match="voice model is missing"):
        speaker._synthesize(data_dir, "Hello", storage.speech_wav_path(data_dir))


def test_the_voice_is_loaded_and_the_text_is_synthesised_into_the_wav(data_dir, monkeypatch):
    import piper_tts
    seen = {}

    class FakeVoice:
        @classmethod
        def load(cls, path):
            seen["model"] = path
            return cls()

        def synthesize_wav(self, text, wav_file):
            seen["text"] = text
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b"\0\0" * 100)

    monkeypatch.setattr(piper_tts, "PiperVoice", FakeVoice)
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.voice_model_path(data_dir).write_bytes(b"model")
    wav = storage.speech_wav_path(data_dir)
    speaker._synthesize(data_dir, "Hello", wav)
    assert seen == {"model": storage.voice_model_path(data_dir), "text": "Hello"} and wav.stat().st_size > 44


# --- the entry point -------------------------------------------------------------------------------------

def test_main_reads_the_text_from_stdin_as_utf8_bytes(data_dir, stubs):
    assert speaker.main([str(data_dir)], io.BytesIO("Caf\u00e9, d'accord?".encode("utf-8"))) == config.SPEAKER_EXIT_OK
    assert stubs["synth"][0][0] == "Caf\u00e9, d'accord?"


def test_main_rejects_text_that_is_not_utf8_and_logs_it(data_dir, stubs):
    assert speaker.main([str(data_dir)], io.BytesIO(b"\xff\xfe bad")) == config.SPEAKER_EXIT_FAILED
    assert stubs["synth"] == [] and "not valid UTF-8" in storage.log_path(data_dir).read_text()


@pytest.mark.parametrize("argv", [[], ["a", "b"]])
def test_main_needs_exactly_the_data_folder(argv, capsys):
    assert speaker.main(argv, io.BytesIO(b"x")) == config.SPEAKER_EXIT_FAILED
    assert "usage" in capsys.readouterr().err


def test_run_as_a_module_logs_its_failure_to_the_debug_log(tmp_path):
    """A real process: with no voice model it fails, exits 1, prints nothing and logs under the right name."""
    data_dir = tmp_path / "data"
    result = subprocess.run([sys.executable, "-m", "scenework.speaker", str(data_dir)], input=DANGEROUS_TEXT,
                            text=True, capture_output=True, cwd=config.PROJECT_ROOT, timeout=60)
    assert result.returncode == config.SPEAKER_EXIT_FAILED and result.stdout == ""
    log = storage.log_path(data_dir).read_text()
    assert "the speaker failed" in log and "scenework.speaker" in log
    assert not storage.speaker_pid_path(data_dir).exists()
