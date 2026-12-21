"""Reads one partner line aloud, and stops it when the user sends the next message.

Problem: the text a model wrote must reach a speech engine and a sound player
without ever being part of a shell command or of any argument list (a line such
as "; rm -rf" must be only words to be spoken).
How: the hook starts this module as a separate process with start_speaking. Only
fixed values are in the argument list (the Python program, the module name and
the data folder). The text goes in on the process's standard input. The speaker
turns it into a sound file with the offline Piper voice and plays it with an
audio player that is started from an argument list that holds only fixed paths.

The speaker starts its own session, so it and its player form one process group
and stop_speaking can end both with a single signal. Its process id is kept in a
file while it runs. Nothing the speaker does is shown to the user (it is detached);
errors go to the debug log only.
"""
import logging
import os
import shutil
import signal
import subprocess
import sys
import wave
from pathlib import Path

from scenework import config, debuglog, storage
from scenework.errors import BookError

logger = logging.getLogger(__name__)


# --- Finding the player ----------------------------------------------------

def find_players():
    """The full paths of the audio players from config.AUDIO_PLAYERS that are on the PATH, in that order."""
    found = [path for path in (shutil.which(name) for name in config.AUDIO_PLAYERS) if path is not None]
    logger.debug("audio players found: %s", found)
    return found


# --- Starting the speaker (called by the hook) -----------------------------

def start_speaking(data_dir, text):
    """Stop any speech that is playing, then start the speaker for this text and return at once.

    The text is written to the speaker's standard input and is never in the
    argument list. The speaker is not waited for.
    """
    stop_speaking(data_dir)
    command = [sys.executable, "-m", config.SPEAKER_MODULE, str(data_dir)]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True, shell=False,
                               cwd=config.PROJECT_ROOT)
    try:
        # The pid file is written here, right after the start, and not by the speaker itself: the
        # speaker needs some time to start, and a message sent in that time must still find it.
        _write_pid_file(data_dir, process.pid)
        process.stdin.write(text.encode("utf-8"))
    finally:
        process.stdin.close()
    logger.debug("speaker started with pid %d for %d characters", process.pid, len(text))


# --- The pid file ----------------------------------------------------------

def _write_pid_file(data_dir, pid):
    """Record the speaker's process id so that stop_speaking can find it.

    The file is replaced in one step, so a reader never sees it empty or half written.
    """
    storage.write_text_atomic(storage.speaker_pid_path(data_dir), str(pid))


# --- Stopping the speaker (called by the hook) -----------------------------

def _read_pid(data_dir):
    """The process id in the speaker's pid file, or None when there is no file or it holds no usable id."""
    path = storage.speaker_pid_path(data_dir)
    try:
        text = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not text.isdigit() or int(text) < config.MIN_SPEAKER_PID:
        logger.debug("speaker pid file holds %r, which is not a usable process id", text)
        return None
    return int(text)


def _is_speaker_process(pid):
    """True if the process with this id was started as the speaker.

    A pid in an old pid file may belong to an unrelated process by now, so
    the process's command line is checked before it is signalled.
    """
    try:
        raw = Path(config.PROC_CMDLINE_PATH_FORMAT.format(pid=pid)).read_bytes()
    except OSError:
        logger.debug("process %d is not running", pid)
        return False
    words = raw.decode("utf-8", errors="replace").split("\0")
    return config.SPEAKER_MODULE in words


def _remove_pid_file(data_dir):
    """Delete the speaker's pid file if it exists."""
    storage.speaker_pid_path(data_dir).unlink(missing_ok=True)


def stop_speaking(data_dir):
    """End the speech that is playing, if any. Returns True if a signal was sent.

    The speaker and its player share one process group, so one signal to the
    group ends both. A missing pid file, a process that is gone and a process
    that is not the speaker all end with the pid file removed and nothing signalled.

    A speaker that is signalled ends at once and does not run its clean-up, so the
    sound file of the stopped line stays in the voices folder (inside the data
    folder, which git ignores) until the next line replaces it. This is harmless.
    """
    pid = _read_pid(data_dir)
    if pid is None:
        _remove_pid_file(data_dir)
        return False
    try:
        if not _is_speaker_process(pid):
            logger.debug("pid %d is not a speaker; stale pid file removed", pid)
            return False
        os.killpg(pid, signal.SIGTERM)
        logger.debug("speech stopped: signalled process group %d", pid)
        return True
    except ProcessLookupError:
        logger.debug("speaker %d ended before it could be signalled", pid)
        return False
    finally:
        _remove_pid_file(data_dir)


# --- The speaker process ---------------------------------------------------

def _remove_own_pid_file(data_dir):
    """Delete the pid file only if it still holds this process's id.

    A newer speaker may have replaced the file; it must keep its own.
    """
    if _read_pid(data_dir) == os.getpid():
        _remove_pid_file(data_dir)


def _synthesize(data_dir, text, wav_path):
    """Turn the text into a sound file with the Piper voice (offline, on the CPU).

    Piper is imported here and not at the top so that the hooks, which import
    this module, do not pay for loading it.
    """
    from piper_tts import PiperVoice
    model_path = storage.voice_model_path(data_dir)
    if not model_path.is_file():
        raise BookError(f"The voice model is missing: {model_path}.")
    voice = PiperVoice.load(model_path)
    with wave.open(str(wav_path), "wb") as wav_file:
        voice.synthesize_wav(text, wav_file)
    logger.debug("synthesised %d characters into %s", len(text), wav_path)


def _run_player(player, wav_path):
    """Play the sound file with one player and wait until it ends. Returns (exit code, the end of its error output).

    The argument list holds only fixed paths. The player's error output is kept, up to its last
    config.PLAYER_STDERR_LOG_CHARS characters, because a player that fails at once says why only there.
    """
    result = subprocess.run([player, str(wav_path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, shell=False, check=False)
    tail = result.stderr.decode("utf-8", errors="replace")[-config.PLAYER_STDERR_LOG_CHARS:].strip()
    return result.returncode, tail


def _play(players, wav_path):
    """Play the sound file with the first player that works.

    Problem: a player can be installed and still fail (for example, it cannot connect to the sound server).
    How: the players are tried in order. An exit code of 0 ends the loop. A positive exit code is logged with
    the player's error output and the next player is tried. A negative exit code means a signal ended the
    player, which is how stop_speaking cuts the speech off, so nothing more is played. If every player fails,
    a BookError is raised.
    """
    for player in players:
        code, error_text = _run_player(player, wav_path)
        logger.debug("player %s ended with code %d", player, code)
        if code == 0:
            return
        if code < 0:
            logger.debug("player %s was ended by signal %d; the speech was stopped", player, -code)
            return
        logger.debug("player %s failed with code %d: %s", player, code, error_text)
    raise BookError("No audio player could play the sound; see the lines above in the log for each one.")


def speak(data_dir, text):
    """Say the text aloud and return the exit code. Errors are logged and not raised."""
    wav_path = storage.speech_wav_path(data_dir)
    try:
        if not text.strip():
            raise ValueError("there is no text to speak")
        players = find_players()
        if not players:
            raise BookError(config.VOICE_NO_PLAYER_MESSAGE)
        _synthesize(data_dir, text, wav_path)
        _play(players, wav_path)
        return config.SPEAKER_EXIT_OK
    except Exception:
        logger.exception("the speaker failed")
        return config.SPEAKER_EXIT_FAILED
    finally:
        wav_path.unlink(missing_ok=True)
        _remove_own_pid_file(data_dir)


def main(argv=None, stdin=None):
    """Entry point of the speaker process: argv is [data folder]; the text to speak is read from stdin.

    The text is read as bytes and decoded as UTF-8, the same way the hook encoded it, whatever the
    locale of the process is. stdin is a binary stream.
    """
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: python -m scenework.speaker <data folder>", file=sys.stderr)
        return config.SPEAKER_EXIT_FAILED
    data_dir = Path(argv[0])
    debuglog.setup(data_dir)
    try:
        text = (stdin or sys.stdin.buffer).read().decode("utf-8")
    except UnicodeDecodeError:
        logger.exception("the text to speak is not valid UTF-8")
        return config.SPEAKER_EXIT_FAILED
    logger.debug("speaker process %d got %d characters", os.getpid(), len(text))
    return speak(data_dir, text)


if __name__ == "__main__":
    # Run as "python -m", this module is named "__main__", whose log records the debug log does
    # not collect. The module is imported under its real name so that its errors are logged.
    from scenework import speaker as _speaker
    sys.exit(_speaker.main())
